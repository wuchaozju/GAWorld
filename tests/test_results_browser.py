"""Exercise the replay cursor and console route without a live run or map provider."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _trace():
    rain = {"id": "r", "name": "下雨", "type": "natural", "impact_tags": ["mobility"]}
    frames = []
    for i, stress in enumerate((0, None, 0.2005, 0.4003)):
        person = {"agent_id": 7, "name": "苏禾", "location": "车站", "state": {"stress": stress}}
        person["plan"] = "目标：赶车；打算：08:20 进站"
        person["action"] = "08:15 到站"
        frames.append(
            {
                "index": i,
                "day": 1,
                "time": f"0{6 + i}:00",
                "agents": [person],
                "env_events": [rain] if i != 2 else [],
                "policy": {"name": "临时公交"} if i == 1 else {},
            }
        )
    return {"meta": {"generated_at": "2026-01-01"}, "map": {"nodes": []}, "frames": frames}


@pytest.fixture
def replay():
    pw = pytest.importorskip("playwright.sync_api")
    runs = [
        {
            "id": "live",
            "kind": "live",
            "trace_url": "/record",
            "frame_count": 4,
            "generated_at": "2026-01-01",
        },
        {"id": "empty", "kind": "archive", "trace_url": "/empty", "frame_count": 0},
        {"id": "error", "kind": "archive", "trace_url": "/broken", "frame_count": 1},
    ]
    errors = []

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "replay.test":
            return route.abort()
        if url.path in {"/api/replay/runs", "/api/analytics/runs"}:
            return route.fulfill(json={"runs": runs})
        if url.path.startswith("/api/"):
            return route.fulfill(json={"mode": "single"})
        if url.path == "/record":
            return route.fulfill(json=_trace())
        if url.path == "/empty":
            return route.fulfill(json={"frames": []})
        if url.path == "/site/dashboard/docs.html":
            return route.fulfill(content_type="text/html", body="<main>Docs</main>")
        path = ROOT / ("site/console/index.html" if url.path == "/console" else url.path.lstrip("/"))
        return route.fulfill(path=path) if path.is_file() else route.fulfill(status=404)

    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 850})
            page.set_default_timeout(6000)
            page.route("**/*", serve)
            page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
            page.goto("http://replay.test/console#simviz?run=live")
            panel = page.frame_locator("iframe[title=analytics]")
            pw.expect(panel.locator("#framePosition")).to_have_text("1 / 4")
            yield page, panel.locator, pw.expect
            assert not errors
        finally:
            browser.close()


def test_compare_recurring_event_and_restore_cursor(replay):
    page, find, expect = replay
    expect(find("#placeFallback")).to_contain_text("车站")
    find("#placeFallback button").click()
    expect(find('[data-field="plan"] p')).to_have_text(["目标 赶车", "打算 08:20 进站"])
    expect(find('[data-field="action"] p')).to_have_text("08:15 到站")
    find("#pinFrame").click()
    find("#eventType").select_option("natural")
    find("#eventSearch").fill("mobility")
    expect(find("#eventList button")).to_have_count(2)
    find("#nextEvent").click()
    expect(find("#framePosition")).to_have_text("4 / 4")
    expect(find("#frameReading")).to_contain_text("苏禾")
    expect(find("#frameReading")).to_contain_text("压力高 0.400")
    expect(find(".results-state-grid thead th")).to_have_text(["指标", "固定帧", "当前", "变化"])
    expect(find(".results-state-grid td")).to_have_text(["0.000", "0.400", "+0.400"])
    expect(find(".results-state-grid em")).to_have_text("+0.400")
    expect(find("#nextEvent")).to_be_disabled()
    page.wait_for_function("location.hash.includes('pin=0') && location.hash.includes('frame=3')")
    page.reload()
    expect(find("#framePosition")).to_have_text("4 / 4")
    expect(find("#residentSelect")).to_have_value("7")
    expect(find("#pinFrame")).to_have_attribute("aria-pressed", "true")
    expect(find(".results-chart .plot-pin")).to_have_count(1)
    chart = find("[data-result-chart=stress]")
    chart.press("ArrowLeft")
    chart.press("ArrowLeft")
    expect(chart).to_be_focused()
    expect(find(".results-state-grid em")).to_have_text("—")
    expect(find("#frameReading")).to_contain_text("本帧缺少")
    expect(find("#eventList [data-current=true]")).to_have_count(2)
    find("#eventSearch").fill("bus")
    expect(find("#eventList button")).to_have_count(0)
    find("#clearEvents").click()
    expect(find("#eventList button")).to_have_count(3)


def test_chart_preview_leaves_cursor_until_click_and_filters_fit_mobile(replay):
    page, find, expect = replay
    expect(find("#frameReading")).to_contain_text("首帧")
    expect(find("#chartLegend")).to_contain_text("按模拟时间排列")
    chart = find("[data-result-chart=stress]")
    chart.hover()
    expect(find(".plot-tip")).to_be_visible()
    expect(find("#framePosition")).to_have_text("1 / 4")
    chart.click()
    expect(find(".plot-tip")).to_be_hidden()
    expect(find("#framePosition")).not_to_have_text("1 / 4")
    find("#timeJump").select_option("2")
    expect(find("#frameReading")).to_contain_text("无法计算变化")
    expect(find(".results-state-grid td small")).to_have_text(["0 人", "1 人"])
    find("#nextFrame").click()
    expect(find("#residentDetail")).to_contain_text("变化量用原始值相减")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(find("#runSearch")).to_be_hidden()
    find("#runFilters").click()
    find("#runSearch").fill("live")
    find("#runFilters").click()
    expect(find("#runFilters")).to_have_attribute("data-filtered", "true")
    expect(find("#runSearch")).to_have_value("live")
    for selector in ("html", ".results-resident-detail", ".results-chart"):
        assert find(selector).evaluate("el => el.scrollWidth <= el.clientWidth")


def test_reset_on_failure_or_empty_record_and_pause_hidden_console(replay):
    page, find, expect = replay
    find("#pinFrame").click()
    find("#playBtn").click()
    page.locator('[data-tab="docs"]').click()
    expect(find("#playBtn")).to_have_attribute("aria-pressed", "false")
    page.locator('[data-tab="analytics"]').click()
    expect(find("#pinFrame")).to_have_attribute("aria-pressed", "true")
    find("#anRunSelect").select_option("error")
    expect(find("#resultsMessage")).to_contain_text("404")
    page.wait_for_function("location.hash.includes('run=error') && !location.hash.includes('pin=')")
    expect(find("#resultsTransport")).to_be_hidden()
    expect(find("#anExport")).to_be_hidden()
    find("#anRunSelect").select_option("empty")
    expect(find("#framePosition")).to_have_text("0 / 0")
    expect(find("#latestRecording")).to_be_visible()
    find("#latestRecording").click()
    expect(find("#framePosition")).to_have_text("1 / 4")
    expect(find("#anExport")).to_be_visible()
    expect(find("#pinFrame")).to_have_attribute("aria-pressed", "false")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(find("#resultsTransport")).to_be_in_viewport()
    assert find("html").evaluate("el => el.scrollWidth <= el.clientWidth")
