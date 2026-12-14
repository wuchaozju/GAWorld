"""Run completion notices in the console shell and the standalone dashboard."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://recap.test"


def _finish(status, run_id, title="入职", outcome="completed"):
    code = {"completed": 0, "stopped": -15, "failed": 1}[outcome]
    summary = {
        "days": 2,
        "first_day": 3,
        "last_day": 4,
        "residents": 2,
        "coarse": False,
        "events_total": 2,
        "life_count": 1,
        "environment_count": 1,
        "events": [
            {
                "day": 3,
                "kind": "life",
                "title": title,
                "detail": "开始新工作",
                "people": ["甲"],
                "affected": 1,
            },
            {"day": 4, "kind": "environment", "title": "花市开幕", "detail": "广场举办花展"},
        ],
        "activities": [{"name": "看书", "count": 2}],
        "changes": [{"key": "mood", "before": 0.4, "after": 0.6}],
        "complete": True,
    }
    status.update(running=False, simulation_id=run_id, returncode=code)
    status["recaps"].append(
        {
            "id": run_id,
            "outcome": outcome,
            "returncode": code,
            "started_at": "2026-12-12 09:00:00",
            "ended_at": "2026-12-12 09:01:15",
            "elapsed_seconds": 75,
            "city": "riverside",
            "requested_residents": 2,
            "requested_days": 2,
            "summary": summary if outcome == "completed" else None,
        }
    )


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
def client(browser):
    page = browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(5000)
    status = {"running": False, "log_tail": "run recap log", "recaps": []}
    errors = []
    city = {"slug": "riverside", "name": "河畔", "display_name": "河畔", "population": 2}
    agents = [{"id": 1, "name": "甲"}, {"id": 2, "name": "乙"}]

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "recap.test" or route.request.method != "GET":
            return route.abort()
        if url.path.startswith("/api/"):
            data = {
                "/api/auth/me": {"mode": "single"},
                "/api/worlds": {"mode": "single"},
                "/api/config": {"city": city["slug"], "cities": [city], "agent_ids": [1, 2]},
                "/api/agents": {"scope": {"city": city["slug"], "world": ""}, "agents": agents},
                "/api/run/status": status,
            }
            return route.fulfill(json=data.get(url.path, {}))
        if url.path == "/site/dashboard/docs.html":
            return route.fulfill(content_type="text/html", body="<main>Docs</main>")
        aliases = {"/console": "/site/console/index.html", "/dashboard": "/site/dashboard/index.html"}
        path = aliases.get(url.path, url.path)
        file = ROOT / path.lstrip("/")
        if path.startswith("/site/") and file.is_file():
            return route.fulfill(path=file)
        return route.fulfill(status=404)

    try:
        page.route("**/*", serve)
        page.add_init_script("localStorage.setItem('gaworld-lang', 'zh-CN')")
        page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
        yield page, status
        assert not errors
    finally:
        page.close()


def _open(page, *, embedded=False):
    page.goto(BASE + ("/console#dashboard" if embedded else "/dashboard"))
    frame = page.frame(url=BASE + "/dashboard")
    frame.wait_for_function("state.pollTimer !== null")
    # Drive each poll explicitly, including while the dashboard frame is hidden.
    frame.evaluate("clearInterval(state.pollTimer)")
    return frame


def test_history_is_manual_and_short_runs_notify_once(client):
    page, status = client
    _finish(status, "old", "上次入学")
    frame = _open(page)
    dialog = page.locator("#runRecapDialog")
    frame.locator("#lastRunRecap").wait_for()
    assert not dialog.is_visible()
    frame.locator("#lastRunRecap").click()
    dialog.filter(has_text="上次入学").wait_for()
    page.locator("#closeRunRecap").click()
    dialog.wait_for(state="hidden")

    # A complete run can fit between two polls, even with the same timestamp.
    _finish(status, "short")
    frame.evaluate("refreshStatus()")
    dialog.filter(has_text="仿真完成").wait_for()
    text = dialog.inner_text()
    assert "上次入学" not in text
    for value in ("入职", "花市开幕", "看书"):
        assert value in text
    page.locator("#closeRunRecap").click()
    dialog.wait_for(state="hidden")
    frame.evaluate("refreshStatus()")
    assert not dialog.is_visible()
    frame.locator("#lastRunRecap").click()
    dialog.filter(has_text="入职").wait_for()


def test_run_finishing_while_reading_docs_opens_in_shell_and_links_to_log(client):
    page, status = client
    status.update(running=True, simulation_id="live")
    frame = _open(page, embedded=True)
    page.locator('[data-tab="docs"]').click()
    page.locator('iframe[title="dashboard"]').wait_for(state="hidden")
    _finish(status, "live")
    frame.evaluate("refreshStatus()")
    dialog = page.locator("#runRecapDialog")
    dialog.filter(has_text="仿真完成").wait_for()
    assert page.locator('iframe[title="docs"]').is_visible()
    page.locator("#recapLog").click()
    dialog.wait_for(state="hidden")
    page.locator('iframe[title="dashboard"]').wait_for()
    frame.locator("#runLogBox", has_text="run recap log").wait_for()
    frame.evaluate("refreshStatus()")
    assert not dialog.is_visible()


@pytest.mark.parametrize(("outcome", "heading"), [("stopped", "仿真已停止"), ("failed", "仿真失败")])
def test_unsuccessful_run_never_reuses_prior_summary(client, outcome, heading):
    page, status = client
    frame = _open(page)
    dialog = page.locator("#runRecapDialog")
    _finish(status, "good")
    frame.evaluate("refreshStatus()")
    dialog.filter(has_text="入职").wait_for()
    page.locator("#closeRunRecap").click()
    dialog.wait_for(state="hidden")
    status.update(running=True, simulation_id="next", returncode=None)
    frame.evaluate("refreshStatus()")
    assert not dialog.is_visible()
    _finish(status, "next", outcome=outcome)
    frame.evaluate("refreshStatus()")
    dialog.filter(has_text=heading).wait_for()
    for value in ("仿真完成", "入职", "花市开幕", "看书"):
        assert value not in dialog.inner_text()


@pytest.mark.parametrize(("width", "embedded"), [(320, False), (390, True)])
def test_mobile_recap_renders_event_text_literally(client, width, embedded):
    page, status = client
    page.set_viewport_size({"width": width, "height": 740})
    page.emulate_media(color_scheme="dark")
    frame = _open(page, embedded=embedded)
    title = "<b id='event-markup'>活动</b>"
    _finish(status, "mobile", title)
    status["recaps"][-1]["summary"]["events"][0]["detail"] = "example" * 40
    frame.evaluate("refreshStatus()")
    dialog = page.locator("#runRecapDialog")
    dialog.filter(has_text="仿真完成").wait_for()
    assert title in dialog.inner_text()
    assert not dialog.locator("#event-markup").count()
    assert dialog.evaluate("""el => {
        const box = el.getBoundingClientRect();
        return box.left >= 0 && box.right <= innerWidth && box.top >= 0 && box.bottom <= innerHeight
            && el.scrollWidth <= el.clientWidth;
    }""")
    page.locator("#closeRunRecap").click()
    dialog.wait_for(state="hidden")


def test_consecutive_recaps_are_queued_and_reload_never_repeats_them(client):
    page, status = client
    frame = _open(page)
    _finish(status, "first", "第一次入职")
    _finish(status, "second", "第二次搬家")
    frame.evaluate("refreshStatus()")
    dialog = page.locator("#runRecapDialog")
    dialog.filter(has_text="第一次入职").wait_for()
    assert dialog.locator("#recapLog").is_hidden()
    assert dialog.locator("#recapReplay").is_hidden()
    page.keyboard.press("Escape")
    dialog.filter(has_text="第二次搬家").wait_for()
    assert dialog.locator("#recapLog").is_visible()
    page.locator("#recapDone").click()
    page.reload()
    page.wait_for_function("state.pollTimer !== null")
    assert dialog.is_hidden()
    page.locator("#lastRunRecap").click()
    dialog.filter(has_text="第二次搬家").wait_for()


def test_shell_observes_a_scheduled_run_before_dashboard_is_mounted(client):
    page, status = client
    status.update(running=True, simulation_id="scheduled")
    with page.expect_response("**/api/run/status?recap_only=1"):
        page.goto(BASE + "/console#docs")
    assert not page.locator('iframe[title="dashboard"]').count()
    page.wait_for_function("sessionStorage.getItem('gaworld.recap.default.live') === 'scheduled'")
    _finish(status, "scheduled")
    dialog = page.locator("#runRecapDialog")
    dialog.filter(has_text="仿真完成").wait_for()
    page.locator("#recapLog").click()
    view = page.frame_locator('iframe[title="dashboard"]')
    view.locator("#runLogBox", has_text="run recap log").wait_for()
    assert dialog.is_hidden()


def test_partial_and_empty_event_reports_are_distinct(client):
    page, status = client
    frame = _open(page)
    _finish(status, "partial")
    run = status["recaps"][-1]
    run.update(outcome="stopped", returncode=-15)
    status.update(stopped=True, returncode=-15)
    run["summary"].update(
        complete=False,
        coarse=True,
        life_count=0,
        environment_count=0,
        events_total=0,
        events=[],
        activities=[],
        changes=[],
    )
    frame.evaluate("refreshStatus()")
    dialog = page.locator("#runRecapDialog")
    dialog.filter(has_text="仿真已停止").wait_for()
    assert "已停止仿真" in frame.locator("#runStatusBadge").inner_text()
    assert "最近一次保存的进度" in dialog.inner_text()
    assert "长时段快进" in dialog.inner_text()
    assert "未记录到" in dialog.inner_text()
    assert "常见活动" not in dialog.inner_text()
    assert dialog.locator("#recapReplay").is_hidden()
