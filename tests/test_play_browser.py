"""Play Together in Chromium, using local assets and an in-memory world."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

SITE = Path(__file__).resolve().parents[1] / "site"
PLAY = "http://play.test/site/dashboard/play.html"
ROWS = "#pResidents .play-row"


@pytest.fixture(scope="module")
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        try:
            chromium = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(f"Chromium unavailable: {str(exc).splitlines()[0]}")
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.fixture
def room(browser):
    page = browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(5_000)
    page.clock.install()
    page.add_init_script("""window.streams = [];
        window.EventSource = class extends EventTarget {
            constructor(url) {
                super();
                this.url = url;
                streams.push(this);
                queueMicrotask(() => {
                    this.readyState = 1;
                    this.dispatchEvent(new Event("open"));
                    this.onopen?.();
                });
            }
            send(table, row) {
                this.dispatchEvent(new MessageEvent(table, {data: JSON.stringify(row)}));
            }
            close() { this.readyState = 2; }
        };""")
    errors, writes = [], []
    page.on("pageerror", lambda exc: errors.append(exc.stack or str(exc)))
    world = {"id": "wabcdef01", "name": "清河", "visibility": "open"}
    current = dict(world, can_write=False, mine=False, owner="梁老师", running=True)
    worlds = {"mode": "accounts", "current": current, "worlds": [current]}
    state = {
        "world": world,
        "running": True,
        "lease_seconds": 120,
        "mine": None,
        "claims": [{"agent_id": 12, "player": "阿明", "mine": False}],
        "residents": [{"id": 7, "name": "林青"}, {"id": 12, "name": "陈雨"}, {"id": 33, "name": "方远"}],
    }

    def serve(route):
        request = route.request
        url = urlsplit(request.url)
        path = url.path
        if url.hostname != "play.test":
            return route.abort()
        if request.method == "POST":
            data = request.post_data_json
            writes.append((path, data))
            if request.headers.get("x-gaworld-world") != world["id"]:
                errors.append(f"Unscoped write to {path}")
            if path == "/api/play/claim":
                aid = state["mine"] = data["agent_id"]
                state["claims"] = [c for c in state["claims"] if not c["mine"]]
                state["claims"].append({"agent_id": aid, "player": "我", "mine": True})
                name = next(r["name"] for r in state["residents"] if r["id"] == aid)
                return route.fulfill(json={"agent_id": aid, "name": name, "until": 2_000_000_000})
            if path == "/api/play/release":
                previous, state["mine"] = state["mine"], None
                state["claims"] = [c for c in state["claims"] if not c["mine"]]
                return route.fulfill(json={"released": previous})
            if path in ("/api/play/act", "/api/play/say"):
                reply = {"agent_id": state["mine"], "applies": "next tick"}
                if path.endswith("/say"):
                    reply["target_id"] = data["target_id"]
                return route.fulfill(json=reply)
        if path == "/api/worlds":
            return route.fulfill(json=worlds)
        if path == "/api/play":
            current = worlds.get("current")
            if worlds["mode"] == "single":
                errors.append("Local preview requested the live roster")
                return route.fulfill(status=404, json={"error": "账号功能未开启"})
            if not current or (not current["can_write"] and current["visibility"] != "open"):
                return route.fulfill(status=403, json={"error": "请选择开放的世界"})
            return route.fulfill(json=state)
        asset = (SITE.parent / path.lstrip("/")).resolve()
        if asset.is_relative_to(SITE) and asset.is_file():
            return route.fulfill(path=asset)
        if path.startswith("/api/"):
            errors.append(f"Unexpected {request.method} {path}")
        return route.abort()

    page.route("**/*", serve)
    try:
        yield page, worlds, state, writes
        assert not errors
    finally:
        page.close()


def open_play(page, panel="#pBoard"):
    page.goto(PLAY)
    page.wait_for_function("window.getLocale?.() === 'zh-CN'")
    page.locator(panel).wait_for()


def test_single_user_rehearsal_stays_local_and_fits_dark_mobile(room):
    page, worlds, _, writes = room
    worlds.clear()
    worlds["mode"] = "single"
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    open_play(page)
    page.evaluate("setLocale('en')")
    assert page.locator("html").get_attribute("data-theme") == "dark"
    assert page.locator(ROWS).count() == 8
    assert page.locator("#pInvite").is_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#pSetup").click()
    guide = page.locator("#pGuide[open]")
    guide.wait_for()
    assert "--multi-user True" in guide.inner_text()
    assert guide.evaluate("el => el.scrollWidth <= el.clientWidth && el.offsetWidth <= innerWidth")
    page.keyboard.press("Escape")
    page.locator("#pRandom").click()
    page.locator("#pControls").wait_for()
    page.locator("#pAct").fill("Meet at the library")
    page.locator("#pActForm [type=submit]").click()
    page.locator("#pFeed").get_by_text("Meet at the library", exact=False).first.wait_for()
    page.locator("#pSayMode").click()
    page.locator("#pSayTo").select_option(index=1)
    page.locator("#pSay").fill("Shall we go?")
    page.locator("#pSayForm [type=submit]").click()
    page.locator("#pFeed").get_by_text("Shall we go?", exact=False).first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.clock.fast_forward(31_000)
    page.locator("#pRelease").click()
    page.locator("#pControls").wait_for(state="hidden")
    assert page.evaluate("streams.length") == 0
    assert not writes


@pytest.mark.parametrize("shared_default", [True, False])
def test_non_playable_world_offers_only_accessible_worlds(room, shared_default):
    page, worlds, _, writes = room
    readonly = dict(worlds["current"], id="w88888888", name="班级", visibility="class")
    own = dict(readonly, id="w99999999", name="自建", can_write=True, mine=True, visibility="private")
    worlds["worlds"].extend([readonly, own])
    worlds["current"] = None if shared_default else readonly
    open_play(page, "#pGate")
    assert page.locator("#pBoard").is_hidden()
    links = page.locator("#pWorlds a").evaluate_all("links => links.map(a => a.pathname)")
    assert set(links) == {"/play/wabcdef01", "/play/w99999999"}
    assert page.evaluate("streams.length") == 0
    assert not writes


def test_claim_when_stopped_then_send_only_after_run_starts(room):
    page, worlds, state, writes = room
    worlds["current"]["running"] = state["running"] = False
    open_play(page)
    assert page.locator(ROWS).count() == 3
    assert "阿明" in page.locator(f"{ROWS}.taken").inner_text()
    page.locator("#pInvite").click()
    assert page.locator("#pLink").input_value() == "http://play.test/play/wabcdef01"
    page.keyboard.press("Escape")
    page.locator("#pSearch").fill("无此居民")
    page.locator("#pClear").click()
    assert page.locator(ROWS).count() == 3
    page.locator("#pFree").check()
    assert page.locator(ROWS).count() == 2
    page.locator("#pSearch").fill("林青")
    assert page.locator(ROWS).count() == 1
    page.locator("#pFree").uncheck()
    page.locator(f"{ROWS}[data-id='7'] button").click()
    page.locator(f"{ROWS}.mine").wait_for()
    assert "林青" in page.locator("#pMine").inner_text()
    page.locator("#pAct").fill("去菜市场")
    submit = page.locator("#pActForm [type=submit]")
    assert submit.is_disabled()
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#pRelease").click()
    assert writes == [("/api/play/claim", {"agent_id": 7})]
    worlds["current"]["running"] = state["running"] = True
    page.clock.fast_forward(5_100)
    page.locator("#pActForm [type=submit]:enabled").wait_for()
    assert page.locator("#pAct").input_value() == "去菜市场"
    submit.click()
    page.wait_for_function("document.querySelector('#pAct').value === ''")
    assert writes[-1] == ("/api/play/act", {"text": "去菜市场"})
    page.locator("#pRelease").click()
    page.locator("#pControls").wait_for(state="hidden")
    assert writes[-1] == ("/api/play/release", {})


def test_live_speech_preserves_target_focus_and_draft_until_success(room):
    page, _, state, writes = room
    state["mine"] = 7
    state["claims"].append({"agent_id": 7, "player": "我", "mine": True})
    open_play(page)
    page.locator("#pSayMode").click()
    target = page.locator("#pSayTo")
    assert target.locator("option[value='7']").count() == 0
    target.select_option("33")
    speech = page.locator("#pSay")
    speech.fill("明天来吗？")
    state["claims"].pop(0)
    page.clock.fast_forward(5_100)
    page.locator(f"{ROWS}.taken").wait_for(state="detached")
    assert target.input_value() == "33"
    assert speech.evaluate("el => el === document.activeElement")
    page.route("**/api/play/say", lambda r: r.fulfill(status=409, json={"error": "节点离线"}), times=1)
    send = page.locator("#pSayForm [type=submit]")
    send.click()
    page.get_by_text("节点离线", exact=False).first.wait_for()
    assert speech.input_value() == "明天来吗？"
    send.click()
    page.wait_for_function("document.querySelector('#pSay').value === ''")
    assert writes == [("/api/play/say", {"text": "明天来吗？", "target_id": 33})]
    assert page.evaluate("streams.length") == 1
    feed = page.locator("#pFeed")
    assert not feed.locator(".event").count()
    page.evaluate("""() => {
        const when = {_day: 2, _time: '15:30'};
        streams[0].send('multiplayer.say', {...when, player:'我', agent_id:7, agent_name:'林青',
            target_id:33, target_name:'方远', text:'明天来吗？'});
        streams[0].send('agent.step', {...when, agent_id:7, location:'集市', activity:'买菜'});
        streams[0].send('agent.step', {...when, agent_id:33, location:'家', activity:'煮饭'});
    }""")
    assert "明天来吗？" in feed.inner_text() and "方远" in feed.inner_text()
    assert "买菜" in page.locator("#pNow").inner_text()


def test_disappearing_recipient_cannot_redirect_a_draft(room):
    page, _, state, writes = room
    open_play(page)
    page.locator(f"{ROWS}[data-id='7'] button").click()
    page.locator("#pSayMode").click()
    target = page.locator("#pSayTo")
    target.select_option("33")
    page.locator("#pSay").fill("在桥边等你")
    state["residents"].pop()
    page.clock.fast_forward(5_100)
    target.locator("option[value='33']").wait_for(state="detached")
    state["residents"].append({"id": 55, "name": "小新"})
    page.clock.fast_forward(5_100)
    target.locator("option[value='55']").wait_for(state="attached")
    assert target.input_value() == ""
    assert page.locator("#pSayForm [type=submit]").is_disabled()
    assert page.locator("#pSay").input_value() == "在桥边等你"
    assert writes == [("/api/play/claim", {"agent_id": 7})]


def test_lease_renews_in_same_world_and_stops_after_world_change(room):
    page, _, state, writes = room
    open_play(page)
    page.locator(f"{ROWS}[data-id='7'] button").click()
    page.locator("#pAct").fill("等人")
    with page.expect_response("**/api/play/claim"):
        page.clock.fast_forward(31_000)
    assert writes == [("/api/play/claim", {"agent_id": 7})] * 2
    assert page.locator("#pAct").input_value() == "等人"
    # Another browser tab switched the shared world cookie.
    state["world"] = dict(state["world"], id="w44444444")
    page.clock.fast_forward(31_000)
    page.locator("#pGate").wait_for()
    assert page.locator("#pBoard").is_hidden()
    assert page.evaluate("streams.length === 1 && streams[0].readyState === 2")
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
    assert len(writes) == 2


def test_private_world_can_play_without_invite_and_recovers_from_interruption(room):
    page, worlds, state, writes = room
    worlds["current"].update(can_write=True, visibility="private")
    state["world"]["visibility"] = "private"
    state["mine"] = 7
    state["claims"].append({"agent_id": 7, "player": "我", "mine": True})
    open_play(page)
    assert page.locator("#pInvite").is_hidden()
    page.locator("#pAct").fill("去图书馆")
    page.route("**/api/play", lambda r: r.fulfill(status=503, json={"error": "offline"}), times=1)
    page.evaluate("streams[0].onerror()")
    page.clock.fast_forward(5_100)
    page.locator("#pConnection").wait_for()
    send = page.locator("#pActForm [type=submit]")
    assert send.is_disabled()
    page.clock.fast_forward(5_100)
    page.locator("#pConnection").wait_for(state="hidden")
    assert send.is_enabled()
    assert page.locator("#pAct").input_value() == "去图书馆"
    assert page.evaluate("streams.length === 2 && streams[0].readyState === 2")
    assert not writes


def test_empty_filter_and_random_choice_respect_the_visible_roster(room):
    page, _, _, writes = room
    open_play(page)
    page.locator("#pSearch").fill("不存在")
    assert page.locator("#pRandom").is_disabled()
    page.locator("#pClear").click()
    assert page.locator(ROWS).count() == 3
    page.locator("#pSearch").fill("#33")
    page.locator("#pRandom").click()
    page.locator("#pControls").wait_for()
    assert writes == [("/api/play/claim", {"agent_id": 33})]
