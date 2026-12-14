"""Exercise the run controls in Chromium with a sparse, entirely in-memory roster."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://run-setup.test"


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        try:
            chromium = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.fixture
def dashboard(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 960}, reduced_motion="reduce")
    page.set_default_timeout(5000)
    errors, writes = [], []
    status = {"running": False, "log_tail": "run setup test log"}
    config = {
        "agent_ids": [7],
        "sim_span": {"unit": "day", "count": 3},
        "seconds_per_day": 10,
        "llm": {"providers": ["local", "remote"], "routing": {"default": "local"}},
    }
    agents = [{"id": i, "name": f"居民{i}", "configured": i == 7} for i in (2, 7, 31)]

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "run-setup.test":
            return route.abort()
        if url.path.startswith("/api/"):
            if route.request.method == "POST":
                body = route.request.post_data_json
                writes.append((url.path, body))
                if url.path == "/api/config":
                    config.update(agent_ids=body["agent_ids"], sim_span=body["sim_span"])
                    config["llm"]["routing"] = body["llm"]["routing"]
                elif url.path == "/api/run/schedule":
                    status["scheduled_at"] = body["at"]
                elif url.path == "/api/run/schedule/cancel":
                    status.pop("scheduled_at", None)
                elif url.path == "/api/run/start":
                    status["running"] = True
                return route.fulfill(json=status)
            data = {
                "/api/worlds": {"mode": "single"},
                "/api/config": config,
                "/api/agents": {"agents": agents, "scope": {"city": "", "world": ""}},
                "/api/run/status": status,
            }
            return route.fulfill(json=data.get(url.path, {}))
        path = "/site/dashboard/index.html" if url.path == "/dashboard" else url.path
        file = ROOT / path.lstrip("/")
        if path.startswith("/site/") and file.is_file():
            return route.fulfill(path=file)
        return route.fulfill(status=404)

    try:
        page.route("**/*", serve)
        page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
        page.add_init_script("localStorage.setItem('gaworld-lang', 'zh-CN')")
        page.goto(BASE + "/dashboard")
        page.wait_for_function("state.pollTimer !== null")
        yield page, status, writes
        assert not errors
    finally:
        page.close()


def send_organization_members(page, **changes):
    payload = {"ids": [2, 7, 2], "scope": {"city": "", "world": ""}, "name": "河畔互助会", **changes}
    page.evaluate(
        """payload => sessionStorage.setItem("gaworld.organizationRoster",
            JSON.stringify({ createdAt: Date.now(), ...payload }))""",
        payload,
    )


def test_organization_members_merge_only_into_this_tabs_draft(dashboard):
    page, _, writes = dashboard
    page.route("**/site/dashboard/organizations.html", lambda route: route.fulfill(body="Organizations"))
    send_organization_members(page)
    page.goto(BASE + "/site/console/index.html#dashboard")
    frame = page.frame_locator('iframe[title="dashboard"]')
    notice = frame.locator("#organizationRosterNotice")
    notice.filter(has_text="河畔互助会").wait_for()
    ids = frame.locator("#agentIdsInput")
    assert ids.input_value() == "7,2"
    assert page.evaluate('sessionStorage.getItem("gaworld.organizationRoster")') is None
    frame.locator("#discardSetup").click()
    assert ids.input_value() == "7"
    assert notice.is_hidden()
    frame.locator("#simDaysInput").fill("14")
    frame.locator("#rosterMode").select_option("first")
    ids.fill("2")
    page.locator('[data-tab="organizations"]').click()
    page.locator('iframe[title="organizations"]').wait_for()
    send_organization_members(page, ids=[31, 7], name="图书社")
    page.locator('[data-tab="dashboard"]').click()
    notice.filter(has_text="图书社").wait_for()
    assert frame.locator("#rosterMode").input_value() == "ids"
    assert ids.input_value() == "2,7,31"
    assert frame.locator("#simDaysInput").input_value() == "14"
    assert not writes


@pytest.mark.parametrize(
    ("changes", "warning"),
    [
        ({"scope": {"city": "", "world": "other"}}, "世界或城市不一致"),
        ({"scope": {"city": "other", "world": ""}}, "世界或城市不一致"),
        ({"createdAt": 1}, "名单已失效"),
        ({"ids": [2, 99]}, "名册已变化"),
        ({"ids": [2, 0]}, "名单已失效"),
    ],
)
def test_invalid_organization_handoff_is_consumed_without_partial_changes(dashboard, changes, warning):
    page, _, writes = dashboard
    send_organization_members(page, **changes)
    page.reload()
    page.wait_for_function("state.pollTimer !== null")
    page.locator("#organizationRosterNotice.issue", has_text=warning).wait_for()
    assert page.locator("#agentIdsInput").input_value() == "7"
    assert page.evaluate('sessionStorage.getItem("gaworld.organizationRoster")') is None
    assert not writes


def test_organization_members_cannot_change_a_running_roster(dashboard):
    page, status, writes = dashboard
    status["running"] = True
    send_organization_members(page)
    page.reload()
    page.locator("#organizationRosterNotice.issue", has_text="无法修改运行配置").wait_for()
    assert page.locator("#agentIdsInput").input_value() == "7"
    assert not writes


def test_locale_change_during_initial_status_does_not_consume_handoff_as_busy(dashboard):
    page, _, writes = dashboard
    page.add_init_script("""{
        const get = window.fetch.bind(window); window.initialStatusReads = 0;
        window.fetch = (...args) => {
            if (String(args[0]).includes('/api/run/status') && ++window.initialStatusReads === 1) {
                document.dispatchEvent(new Event('locale-changed'));
            }
            return get(...args);
        };
    }""")
    send_organization_members(page, ids=[2, 99])
    page.reload()
    page.locator("#organizationRosterNotice.issue", has_text="名册已变化").wait_for()
    assert page.evaluate("window.initialStatusReads") == 1
    assert page.locator("#agentIdsInput").input_value() == "7"
    assert not writes


def test_cached_dashboard_preserves_all_mode_invalid_edits_and_changed_world(dashboard):
    page, _, writes = dashboard
    page.route("**/site/dashboard/organizations.html", lambda route: route.fulfill(body="Organizations"))
    page.goto(BASE + "/site/console/index.html#dashboard")
    frame = page.frame_locator('iframe[title="dashboard"]')
    mode = frame.locator("#rosterMode")
    ids = frame.locator("#agentIdsInput")

    def transfer(text):
        page.locator('[data-tab="organizations"]').click()
        page.locator('iframe[title="organizations"]').wait_for()
        send_organization_members(page)
        page.locator('[data-tab="dashboard"]').click()
        frame.locator("#organizationRosterNotice", has_text=text).wait_for()

    mode.select_option("all")
    transfer("已全部")
    assert mode.input_value() == "all"
    mode.select_option("ids")
    ids.fill("7,")
    transfer("请先修正")
    assert ids.input_value() == "7,"
    ids.fill("7")
    page.route(
        "**/api/agents",
        lambda r: r.fulfill(json={"agents": [{"id": 2}, {"id": 7}], "scope": {"city": "", "world": "own"}}),
    )
    transfer("世界或城市不一致")
    assert ids.input_value() == "7"
    assert not writes


def test_saved_single_id_survives_save_schedule_and_start(dashboard):
    page, _, writes = dashboard
    assert page.locator("#rosterMode").input_value() == "ids"
    assert page.locator("#agentIdsInput").input_value() == "7"
    # A numeric string would tell the API to run everyone from 1 through 7.
    page.locator("#simDaysInput").fill("4")
    with page.expect_response(BASE + "/api/config"):
        page.locator("#saveConfigBtn").click()
    page.locator("#discardSetup").wait_for(state="hidden")
    assert page.locator("#agentIdsInput").input_value() == "7"
    page.locator("#runOptions > summary").click()
    page.locator("#scheduleAtInput").fill("2099-01-15T09:30")
    page.locator("#scheduleRunBtn").click()
    page.locator("#cancelScheduleBtn").click()
    page.locator("#scheduleRunBtn").wait_for()
    with page.expect_response(BASE + "/api/run/start"):
        page.locator("#runBtn").click()
    assert [path for path, _ in writes] == [
        "/api/config",
        "/api/run/schedule",
        "/api/run/schedule/cancel",
        "/api/run/start",
    ]
    assert writes[0][1]["agent_ids"] == [7]
    for _, body in (writes[1], writes[3]):
        assert body["config"]["agent_ids"] == [7]
        assert body["config"]["sim_span"] == {"unit": "day", "count": 4}
        assert body["reset"] is False


def test_model_assignments_follow_actual_ids_through_save_schedule_and_start(dashboard):
    page, _, writes = dashboard
    page.locator("#rosterMode").select_option("all")
    page.locator("#residentModels summary").click()
    local = page.locator('select[data-resident-id="2"]')
    remote = page.locator('select[data-resident-id="31"]')
    local.select_option("local")
    remote.select_option("remote")
    assert page.locator("#residentModelCount").inner_text() == "已指定 2 人"
    page.locator("#saveConfigBtn").click()
    page.locator("#discardSetup").wait_for(state="hidden")
    assert writes[-1][1]["llm"]["routing"]["agents"] == {"2": "local", "31": "remote"}
    page.reload()
    page.wait_for_function("state.pollTimer !== null")
    page.locator("#residentModels summary").click()
    assert remote.input_value() == "remote"
    page.locator("#clearResidentModels").click()
    assert local.input_value() == remote.input_value() == ""
    page.locator("#discardSetup").click()
    assert remote.input_value() == "remote"
    page.locator("#agentIdsInput").fill("31,7")
    assert local.count() == 0
    page.locator("#defaultProviderSelect").select_option("remote")
    page.locator("#advancedSetup summary").click()
    page.locator("#scheduleProviderSelect").select_option("local")
    page.locator("#runOptions > summary").click()
    page.locator("#scheduleAtInput").fill("2099-01-15T09:30")
    page.locator("#scheduleRunBtn").click()
    page.locator("#cancelScheduleBtn").click()
    page.locator("#scheduleRunBtn").wait_for()
    with page.expect_response(BASE + "/api/run/start"):
        page.locator("#runBtn").click()
    for _, body in (writes[1], writes[3]):
        assert body["config"]["llm"]["routing"] == {
            "default": "remote",
            "tasks": {"schedule": "local"},
            "agents": {"31": "remote"},
        }
    page.wait_for_function("state.running")
    assert remote.is_disabled()


def test_search_beyond_first_batch_and_repair_missing_backend(dashboard):
    page, _, _ = dashboard
    people = [{"id": aid, "name": f"居民{aid}"} for aid in range(1, 65)]
    config = {
        "agent_ids": [person["id"] for person in people],
        "sim_span": {"unit": "day", "count": 1},
        "seconds_per_day": 10,
        "llm": {"providers": ["local"], "routing": {"default": "local", "agents": {"64": "gone"}}},
    }
    page.route("**/api/config", lambda route: route.fulfill(json=config))
    page.route("**/api/agents", lambda route: route.fulfill(json={"agents": people}))
    page.reload()
    page.wait_for_function("state.pollTimer !== null")
    page.locator("#residentModels summary").click()
    assert page.locator("#runBtn").is_disabled()
    assert "64" in page.locator("#setupIssue").inner_text()
    missing = page.locator('select[data-resident-id="64"]')
    assert missing.count() == 0
    page.locator("#residentModelSearch").fill("居民64")
    assert missing.input_value() == "gone"
    missing.select_option("local")
    assert page.locator("#runBtn").is_enabled()
    page.locator("#residentModelSearch").fill("")
    page.locator("#moreResidentModels").click()
    assert missing.input_value() == "local"


def test_invalid_roster_and_discard_restore_saved_settings(dashboard):
    page, _, writes = dashboard
    field = page.locator("#agentIdsInput")
    for value in ("7,abc", "0", "7,999", ""):
        field.fill(value)
        page.locator("#setupIssue").wait_for()
        assert page.locator("#runBtn").is_disabled()
        assert page.locator("#saveConfigBtn").is_disabled()
        assert page.locator("#scheduleRunBtn").is_disabled()
        assert page.locator("#resetRunBtn").is_disabled()
    page.locator("#rosterMode").select_option("first")
    field.fill("4")
    assert page.locator("#setupIssue").is_visible()
    assert page.locator("#runBtn").is_disabled()
    page.locator("#stepUnitSelect").select_option("month")
    page.locator("#discardSetup").click()
    assert page.locator("#rosterMode").input_value() == "ids"
    assert field.input_value() == "7"
    assert page.locator("#stepUnitSelect").input_value() == "day"
    assert page.locator("#simDaysInput").input_value() == "3"
    assert not page.locator("#fastForwardInput").is_checked()
    assert page.locator("#setupIssue").is_hidden()
    assert page.locator("#runBtn").is_enabled()
    assert not writes


@pytest.mark.parametrize(
    ("mode", "ids", "unit"),
    [("first", [2, 7], "month"), ("all", [2, 7, 31], "year")],
)
def test_roster_modes_and_coarse_steps_submit_the_displayed_selection(dashboard, mode, ids, unit):
    page, _, writes = dashboard
    page.locator("#rosterMode").select_option(mode)
    if mode == "first":
        page.locator("#agentIdsInput").fill("2")
    else:
        assert page.locator("#agentIdsInput").is_disabled()
    assert f"{len(ids)} / 3" in page.locator("#rosterSize").inner_text()
    chips = page.locator("#simRosterList [data-agent-id]")
    assert chips.evaluate_all("els => els.map(el => Number(el.dataset.agentId))") == ids
    page.locator("#stepUnitSelect").select_option(unit)
    assert page.locator("#fastForwardInput").is_checked()
    page.locator("#simDaysInput").fill("2")
    with page.expect_response(BASE + "/api/run/start"):
        page.locator("#runBtn").click()
    config = writes[-1][1]["config"]
    assert config["agent_ids"] == ids
    assert config["sim_span"] == {"unit": unit, "count": 2}
    assert config["long_run"]["enabled"] is True
    assert config["long_run"]["unit"] == unit


def test_cancel_reset_and_inspect_busy_runs(dashboard):
    page, status, writes = dashboard
    dialogs = []

    def cancel(dialog):
        dialogs.append(dialog.type)
        dialog.dismiss()

    page.on("dialog", cancel)
    page.locator("#runOptions > summary").click()
    page.locator("#resetRunBtn").click()
    assert dialogs == ["confirm"]
    assert page.locator("#runLogBox").is_hidden()
    page.locator("#showRunLog").click()
    page.locator("#runLogBox", has_text="run setup test log").wait_for()
    for key, value, expected in [
        ("starting", True, "正在启动"),
        ("queued", 2, "第 2 位"),
        ("foreign_pid", 1234, "外部仿真"),
    ]:
        status[key] = value
        page.locator("#reloadStatusBtn").click()
        page.locator("#runStatusBadge", has_text=expected).wait_for()
        assert page.locator("#runBtn").is_disabled()
        assert page.locator("#resetRunBtn").is_disabled()
        stop = page.locator("#stopBtn")
        if key == "starting":
            assert stop.is_disabled()
        elif key == "queued":
            assert "取消排队" in stop.inner_text()
        else:
            stop.click()
            assert dialogs == ["confirm", "confirm"]
        del status[key]
    assert not writes


def test_preview_loads_the_entire_roster_and_clears_the_old_trace(dashboard):
    page, _, writes = dashboard
    city = {"name": "新城", "slug": "new", "display_name": "新城", "population": 2}
    agents = [{"id": 7, "name": "甲"}, {"id": 8, "name": "乙"}]
    config = {"agent_ids": [7], "cities": [city]}
    pending = []
    old_frame = {"index": 1, "day": 1, "time": "08:00", "agents": [{"agent_id": 7, "name": "旧居民"}]}
    trace = {"trace": {"meta": {"run_id": "original"}, "frames": [old_frame]}}

    def save(route):
        if route.request.method == "POST":
            body = route.request.post_data_json
            writes.append((route.request.url, body))
            config.update(body)
        route.fulfill(json=config)

    page.route("**/api/config", save)
    page.route("**/api/trace/data", lambda r: r.fulfill(json=trace))

    def serve_roster(route):
        if "offset=1" in route.request.url:
            route.fulfill(json={"agents": agents[1:], "city": city, "offset": 1, "matched": 2})
        else:
            pending.append(route)
            page.evaluate("window.waitingForRoster = true")

    page.route("**/api/city/agents?*", serve_roster)
    page.route("**/api/city/agent?*", lambda r: r.fulfill(json={"city": city, "agent": agents[0]}))
    page.reload()
    page.wait_for_function("state.pollTimer !== null")
    page.locator("#sceneResident").wait_for()
    page.locator("#citySelect").select_option("new")
    page.wait_for_function("window.waitingForRoster")
    for control in ("runBtn", "agentSelect", "refreshAgentBtn"):
        assert page.locator("#" + control).is_disabled()
    assert page.locator("#previewCityNote").is_visible()
    assert page.locator("#focusProfile").is_hidden()
    with page.expect_request("**/api/city/agents?*offset=1"):
        pending.pop().fulfill(json={"agents": agents[:1], "city": city, "matched": 2})
    page.locator("#caUseCityBtn").wait_for()
    page.locator("#rosterMode").select_option("all")
    assert page.locator("#simRosterList .roster-name").all_text_contents() == ["甲", "乙"]
    assert page.locator("#selectedAgentAvatar").is_hidden()
    assert page.locator("#selectedAgentAvatar").get_attribute("src") is None
    trace.clear()
    page.route("**/api/agents", lambda r: r.fulfill(json={"agents": agents, "scope": {"city": "new"}}))
    page.locator("#saveConfigBtn").click()
    page.locator("#previewCityNote").wait_for(state="hidden")
    page.locator("#framePosition", has_text="0 / 0").wait_for()
    assert page.locator("#sceneResident").is_hidden()
    assert writes[-1][1]["agent_ids"] == [7, 8]


def test_failed_city_preview_restores_current_roster_and_trace_can_retry(dashboard):
    page, _, writes = dashboard
    config = {
        "agent_ids": [7],
        "cities": [{"name": "新城", "slug": "new", "display_name": "新城", "population": 1}],
    }
    page.route("**/api/config", lambda route: route.fulfill(json=config))
    page.route("**/api/city/agents?*", lambda route: route.fulfill(status=503, json={"error": "offline"}))
    page.route("**/api/trace/data", lambda route: route.fulfill(status=503, json={"error": "offline"}))
    page.reload()
    page.wait_for_function("state.pollTimer !== null")
    assert "轨迹读取失败" in page.locator("#scenePlaceholderTitle").inner_text()
    page.locator("#citySelect").select_option("new")
    page.locator("#messageLine.error", has_text="offline").wait_for()
    assert page.locator("#citySelect").input_value() == ""
    assert page.locator("#agentSelect").input_value() == "7"
    assert page.locator("#previewCityNote").is_hidden()
    assert page.locator("#runBtn").is_enabled()
    page.route("**/api/trace/data", lambda route: route.fulfill(json={}))
    page.locator("#reloadTraceBtn").click()
    page.locator("#scenePlaceholderTitle", has_text=page.evaluate("__('trace.empty')")).wait_for()
    assert not writes


def test_personal_world_and_unavailable_run_status(dashboard):
    page, status, writes = dashboard
    status["foreign_pid"] = 488
    page.route(
        "**/api/agents",
        lambda r: r.fulfill(json={"agents": [{"id": 7, "name": "甲"}], "scope": {"world": "own"}}),
    )
    page.reload()
    page.wait_for_function("state.pollTimer !== null")
    assert page.locator("#fixedCityNote").is_visible()
    assert page.locator("#citySelect").is_disabled()
    assert page.locator("#stopBtn").is_enabled()
    page.route("**/api/run/status*", lambda r: r.fulfill(status=503, json={"error": "offline"}))
    page.locator("#showRunLog").click()
    page.locator("#reloadStatusBtn").click()
    page.locator("#runStatusBadge", has_text="无法读取").wait_for()
    assert page.locator("#stopBtn").is_disabled()
    assert not writes


def test_scene_selection_tracks_the_frame_without_changing_the_run(dashboard):
    page, _, writes = dashboard
    people = [
        {"agent_id": 7, "name": "甲", "location": "学校", "activity": "上课"},
        {"agent_id": 31, "name": "乙", "location": "商场", "activity": "购物"},
    ]
    frames = [
        {"index": 0, "day": 1, "time": "08:00", "agents": people},
        {"index": 1, "day": 1, "time": "09:00", "agents": [people[0], dict(people[1], activity="整理货架")]},
    ]
    page.route("**/api/trace/data", lambda r: r.fulfill(json={"trace": {"frames": frames}}))
    page.locator("#reloadTraceBtn").click()
    page.locator("#sceneAgent").select_option("31")
    assert page.locator("#sceneDetail").inner_text() == "商场 · 整理货架"
    page.locator("#framePrev").click()
    assert page.locator("#sceneDetail").inner_text() == "商场 · 购物"
    page.locator("#focusProfile").click()
    assert page.locator("#agentSelect").input_value() == "31"
    assert page.locator("#agentIdsInput").input_value() == "7"
    assert not writes


@pytest.mark.parametrize(
    "width,locale,theme", [(320, "en", "dark"), (390, "zh-CN", "light"), (845, "en", "light")]
)
def test_run_setup_at_narrow_widths(dashboard, width, locale, theme):
    page, _, writes = dashboard
    page.set_viewport_size({"width": width, "height": 820})
    page.evaluate("locale => window.setLocale(locale)", locale)
    page.emulate_media(color_scheme=theme)
    page.locator("#residentModels summary").click()
    page.locator('select[data-resident-id="7"]').select_option("remote")
    page.locator("#advancedSetup summary").click()
    page.locator("#runOptions summary").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for control in ("citySelect", "runBtn", "scheduleRunBtn", "framePlay", "frameNext", "timelineSlider"):
        box = page.locator("#" + control).bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= width
    page.locator("#timeStepInput").fill("bad")
    assert page.locator("#setupIssue").is_visible()
    page.locator("#fastForwardInput").check()
    page.locator("#timeStepInput").clear()
    page.locator("#timeStepInput").press_sequentially("2h")
    assert page.locator("#timeStepInput").input_value() == "2h"
    assert page.locator("#runBtn").is_enabled()
    assert not writes
