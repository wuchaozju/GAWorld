"""Play the teaching cases in Chromium with a temporary store and a scripted facilitator."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from gaworld.apps import serious_game_api as api
from gaworld.research import serious_game as sg

ROOT = Path(__file__).resolve().parents[1]
URL = "http://gaworld.test/site/dashboard/research.html?tab=game"


@pytest.fixture(scope="module")
def chromium():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def page(chromium, tmp_path, monkeypatch):
    api.reset()
    monkeypatch.setattr(sg, "games_root", lambda: tmp_path)
    monkeypatch.setattr(api.ownership, "spawn", lambda run, *args, name: run(*args))
    monkeypatch.setattr("gaworld.interview.roster.recruitment_population", lambda city: [])
    replies = {"resolve": '{"narration":"三方已表态"}', "debrief": '{"summary":"回看三方如何回应"}'}
    monkeypatch.setattr(api, "_LLM_OVERRIDE", lambda prompt, task, provider: replies[task])
    page = chromium.new_page(reduced_motion="reduce", viewport={"width": 390, "height": 844})
    page.set_default_timeout(6000)
    errors = []

    def serve(route):
        request = route.request
        url = urlsplit(request.url)
        if url.hostname != "gaworld.test":
            return route.abort()
        if url.path.startswith(api.PREFIX):
            if request.method == "POST":
                data, status = api.handle_post(url.path, request.post_data_json)
            else:
                data, status = api.handle_get(url.path, parse_qs(url.query))
            return route.fulfill(json=data, status=status)
        if url.path.startswith("/api/"):
            return route.fulfill(json={"mode": "single"} if url.path == "/api/worlds" else {})
        asset = (ROOT / url.path.lstrip("/")).resolve()
        if asset.is_relative_to(ROOT / "site") and asset.is_file():
            return route.fulfill(path=asset)
        return route.abort()

    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.route("**/*", serve)
    yield page
    page.close()
    api.reset()
    assert not errors


def start_case(page, case, players=3):
    page.goto(URL)
    page.locator(f'[data-sg-template="{case}"]').click()
    page.locator('[data-seat-all="human"]').click()
    assert page.locator(".sg-seat-name:visible").count() == players
    if case not in {"lift", "library"}:
        assert not page.locator("#sgEditor").count()
        assert "无需调用模型" in page.locator("#sgEstimate").inner_text()
    assert page.locator("#sgStart").is_disabled()
    page.locator("#sgPreview").click()
    page.locator("#sgStart:enabled").wait_for()
    page.locator(".sg-seat-name").first.fill("林同学")
    assert page.locator("#sgStart").is_disabled()
    page.locator("#sgPreview").click()
    page.locator("#sgMatchResult").get_by_text("林同学").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#sgStart").click()
    page.locator(".sg-copy").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return page.locator(".sg-seat-table a").evaluate_all("links => links.map(a => a.href)")


def choose(page, link, option):
    page.goto(link)
    page.locator(f'[name=sgChoice][value="{option}"]').check()
    assert not page.locator("#sgAction, #sgTarget, #sgIntent").count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    with page.expect_response("**/act") as response:
        page.locator("#sgSubmit").click()
    assert response.value.ok
    return response.value.json()


def test_classic_veto_and_fair_split_work_from_two_phones(page, monkeypatch):
    monkeypatch.setattr(api, "_LLM_OVERRIDE", lambda *a: pytest.fail("all-human games require no model"))
    first, second = start_case(page, "ultimatum", 2)
    assert not page.locator("#sgInterventionDetails").count()
    page.goto(second)
    page.locator(".sg-waiting").first.wait_for()
    assert not page.locator("#sgSubmit").count()
    page.evaluate("window.setLocale('en')")
    page.locator(".sg-waiting").first.wait_for()
    assert not page.locator("#sgSubmit").count()
    page.evaluate("window.setLocale('zh-CN')")
    page.goto(first)
    page.locator("#sgSubmit").wait_for()
    assert page.locator("[name=sgChoice]").count() == 11
    assert not page.locator("[name=sgChoice]:checked").count()
    waiting = choose(page, first, "给乙 5 点")
    assert waiting["current_round"]["active_roles"] == ["p2"]
    assert "5 点" in waiting["current_round"]["event"]
    page.locator(".sg-waiting").first.wait_for()
    final = choose(page, second, "接受")
    assert final["indicators"] == {"p1": 5, "p2": 5}
    page.locator(".sg-debrief").wait_for()
    assert final["debrief"]["questions"][0] in page.locator(".sg-debrief").inner_text()
    assert page.locator(".sg-payoffs").count() >= 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize(
    ("template", "choices", "points"),
    [
        ("prisoners_dilemma", ["合作", "背叛"], [0, 5]),
        ("stag_hunt", ["猎鹿", "采果"], [0, 2]),
        ("public_goods", ["投入 2 点", "投入 4 点", "投入 0 点", "投入 10 点"], [16, 14, 18, 8]),
        ("dictator", ["给乙 5 点"], [5, 5]),
        ("trust", ["转出 6 点", "返还 40%"], [11.2, 10.8]),
    ],
)
def test_classic_cards_open_playable_games_with_round_receipts(page, template, choices, points):
    links = start_case(page, template, len(points))
    assert len(links) == len(points)
    if template in ("prisoners_dilemma", "stag_hunt"):
        page.goto(links[0])
        page.locator(".sg-matrix").first.wait_for()
        assert page.locator(".sg-matrix td").count() >= 4
    for i, option in enumerate(choices):
        data = choose(page, links[i], option)
    assert data["classic_id"] == template
    assert list(data["rounds"][-1]["classic_result"]["payoffs"].values()) == points
    page.locator(".sg-payoffs").first.wait_for(state="attached")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def submit(page, text, index):
    page.locator("#sgAction").fill(text)
    with page.expect_response("**/act") as response:
        page.locator("#sgSubmit").click()
    assert response.value.ok
    assert response.value.request.post_data_json["round_index"] == index
    return response.value.json()


def test_lift_private_cards_disclosure_signatures_and_debrief(page):
    ground, upper, manager = start_case(page, "lift")
    page.goto(ground)
    page.locator("#sgIntent").select_option("propose")
    assert "放弃现金补偿" in page.locator(".sg-brief").text_content()
    assert "34 万元" not in page.locator("#sgSession").text_content()
    assert page.locator("[name=sgFact]").count() == 1
    page.locator('[name=sgFact][value="window"]').check()
    terms = "楼上十户按楼层出资，物业负责复测。"
    page.locator("#sgTerms").fill(terms)
    page.locator("#sgTarget").select_option("upper")
    move = submit(page, "请高层代表确认。", 0)["me"]["my_action"]
    assert move["decision"]["target_role_id"] == "upper"
    with page.expect_response("**/games/sessions/*?seat=*") as response:
        page.goto(upper)
    private = str(response.value.json())
    assert "34 万元" in private
    assert all(s not in private for s in (terms, "放弃现金补偿", "配合入户测噪", "3000 元机动费"))
    assert not page.locator(".sg-copy, #sgExport, #sgForce").count()
    submit(page, "听听大家的想法。", 0)
    page.goto(manager)
    submit(page, "先确认报价。", 0)
    for link, intent in [(ground, "accept"), (upper, "reject"), (manager, "accept")]:
        page.goto(link)
        page.locator("#sgIntent").select_option(intent)
        assert "配合入户测噪" in page.locator(".sg-fact").inner_text()
        page.locator("#sgResponse").select_option(index=1)
        assert page.locator("#sgReview").inner_text() == terms
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        data = submit(page, "已核对条款。", 1)
    proposal = next(iter(data["proposals"].values()))
    assert proposal["rejected_by"] == ["upper"]
    assert set(proposal["accepted_by"]) == {"ground", "manager"}
    assert data["rounds"][1]["actions"]["upper"]["decision"]["proposal_version"] == 1
    for link in (ground, manager, upper):
        page.goto(link)
        page.locator("#sgIntent").select_option("accept")
        page.locator("#sgResponse").select_option(index=1)
        final = submit(page, "现在同意这个版本。", 2)
    assert final["outcome"]["kind"] == "agreement"
    page.locator(".sg-debrief").get_by_text("回看三方如何回应").wait_for()
    assert "放弃现金补偿" not in page.locator("#sgSession").text_content()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_library_keeps_draft_during_poll_only_for_its_round(page):
    director, staff, _ = start_case(page, "library")
    sid = parse_qs(urlsplit(director).query)["session"][0]
    page.goto(director)
    choice = page.locator('[name=sgChoice][value="12 晚全馆"]')
    choice.check()
    page.locator("#sgAction").fill("本轮预算刚好够。")
    api.act(sid, {"seat": parse_qs(urlsplit(staff).query)["seat"][0], "action": "可以安排。"})
    page.locator(".sg-mark").filter(has_text="✓").wait_for(state="attached")
    assert choice.is_checked() and page.locator("#sgAction").input_value() == "本轮预算刚好够。"
    api.force_resolve(sid)
    page.locator('[name=sgChoice][value="全部现场领取"]').wait_for()
    assert page.locator("#sgAction").input_value() == ""
    assert not page.locator("[name=sgChoice]:checked, #sgIntent").count()


def test_host_retries_interrupted_ruling_without_skipping_another_round(page, monkeypatch):
    start_case(page, "library")

    def unavailable(prompt, task, provider):
        raise TimeoutError("private provider message")

    with monkeypatch.context() as failure:
        failure.setattr(api, "_LLM_OVERRIDE", unavailable)
        page.locator("#sgForce").click()
        page.locator("#sgRetry").wait_for()
        assert "private provider message" not in page.locator("#sgSession").inner_text()
    page.locator("#sgRetry").click()
    page.locator(".sg-current").get_by_text("座位留给谁", exact=False).wait_for()
    assert page.locator(".sg-round").count() == 1


def test_case_edits_preserve_the_seats_and_never_launch_unsaved_settings(page):
    page.goto(URL)
    page.locator('[data-sg-template="lift"]').click()
    page.locator('[data-seat-all="human"]').click()
    page.locator(".sg-seat-name").first.fill("小齐")
    page.locator("#sgStepMode").check()
    page.locator("#sgPreview").click()
    page.locator("#sgStart:enabled").wait_for()
    page.locator("#sgEditor > summary").click()
    page.locator("#sgTitle").fill("第一组电梯协商")
    page.locator("#sgGoal0").fill("核实隔声改造报价")
    assert page.locator("#sgStart").is_disabled()
    assert page.locator("#sgPreview").is_disabled()
    page.locator("#sgSaveSpec").click()
    page.locator("#sgGame h3").filter(has_text="第一组电梯协商").wait_for()
    assert page.locator(".sg-seat-name:visible").count() == 3
    assert page.locator(".sg-seat-name").first.input_value() == "小齐"
    assert page.locator("#sgStepMode").is_checked()
    assert page.locator("#sgStart").is_disabled()
    page.locator("#sgPreview").click()
    page.locator("#sgStart:enabled").click()
    page.locator(".sg-private summary").first.click()
    assert "核实隔声改造报价" in page.locator(".sg-private").first.inner_text()


def test_reconnect_preserves_pending_move_and_role_specific_event(page):
    ground, upper, _ = start_case(page, "lift")
    sid = parse_qs(urlsplit(ground).query)["session"][0]
    page.locator("#sgPause").click()
    page.locator("#sgResume").wait_for()
    page.locator("#sgInterventionDetails > summary").click()
    page.locator("#sgEventText").fill("请单独核对一楼报价")
    page.locator("#sgEventScope").select_option("role:ground")
    page.locator("#sgIntervene").click()
    page.locator(".sg-fact").filter(has_text="请单独核对一楼报价").wait_for()
    page.locator("#sgResume").click()
    page.locator("#sgForce").wait_for()
    page.goto(upper)
    page.locator("#sgAction").wait_for()
    assert "单独核对" not in page.locator("#sgSession").text_content()
    page.goto(ground)
    page.locator("#sgIntent").select_option("propose")
    assert "单独核对" in page.locator(".sg-fact").inner_text()
    page.locator("[name=sgFact]").check()
    page.locator("#sgTerms").fill("请保留我的条款草稿")
    page.locator("#sgAction").fill("请保留我的发言草稿")
    page.route("**/games/sessions/*?seat=*", lambda route: route.fulfill(status=503, json={}), times=1)
    page.locator("#sgConnection").wait_for()
    api.act(sid, {"seat": parse_qs(urlsplit(upper).query)["seat"][0], "action": "需要确认测噪时间"})
    page.locator("#sgConnection").wait_for(state="hidden")
    page.locator(".sg-mark").filter(has_text="✓").wait_for(state="attached")
    assert page.locator("#sgTerms").input_value() == "请保留我的条款草稿"
    assert page.locator("#sgAction").input_value() == "请保留我的发言草稿"
    assert page.locator("[name=sgFact]").is_checked()
