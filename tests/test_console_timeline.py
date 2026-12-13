"""Replay the console timeline against in-memory traces, without starting a simulation."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _frame(index):
    return {"index": index, "day": 3, "time": f"{index + 8:02}:00", "agents": []}


@pytest.fixture
def timeline():
    pw = pytest.importorskip("playwright.sync_api")
    if not hasattr(pw.Page, "clock"):
        pytest.skip("Timeline tests use Playwright's virtual clock")
    meta = {"run_id": "run-1", "finished": False}
    payload = {
        "trace": {"meta": meta, "frames": [_frame(0), _frame(1)]},
        "latest": {"meta": meta, "frame": _frame(2)},
    }
    errors = []
    requests = []

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "timeline.test":
            return route.abort()
        # Navigating away should pause playback independently of the next view.
        if url.path == "/site/dashboard/docs.html":
            return route.fulfill(content_type="text/html", body="<main>Docs</main>")
        if url.path == "/api/trace/data":
            requests.append(url.path)
            return route.fulfill(json=payload, status=503 if "error" in payload else 200)
        if url.path.startswith("/api/"):
            data = {
                "/api/worlds": {"mode": "single"},
                "/api/run/status": {"running": True},
                "/api/agents": {"agents": []},
            }
            return route.fulfill(json=data.get(url.path, {}))
        path = {"/console": "/site/console/index.html", "/dashboard": "/site/dashboard/index.html"}.get(
            url.path, url.path
        )
        file = ROOT / path.lstrip("/")
        return route.fulfill(path=file) if file.is_file() else route.fulfill(status=404)

    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            page = browser.new_page()
            page.set_default_timeout(5000)
            page.add_init_script("localStorage.setItem('gaworld-lang', 'zh-CN')")
            page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
            page.route("**/*", serve)
            page.clock.install(time="2026-04-02T08:00:00Z")
            page.goto("http://timeline.test/console#dashboard")
            frame = page.frame(url="http://timeline.test/dashboard")
            frame.wait_for_function("state.pollTimer !== null")
            page.clock.pause_at("2026-04-02T08:01:00Z")
            pw.expect(frame.locator("#framePosition")).to_have_text("3 / 3")
            yield page, frame, payload, requests
            assert not errors
        finally:
            browser.close()


def test_playback_seek_follow_and_switch_view(timeline):
    page, frame, payload, requests = timeline
    position = frame.locator("#framePosition")
    play = frame.locator("#framePlay")
    follow = frame.locator("#followLatestInput")
    assert follow.is_checked() and frame.locator("#frameNext").is_disabled()
    assert "3 帧" in frame.locator("#traceStatus").text_content()
    play.click()
    assert play.get_attribute("aria-pressed") == "true"
    assert play.get_attribute("aria-label") == frame.evaluate("__('trace.pause')")
    assert not follow.is_checked() and position.text_content() == "1 / 3"
    page.clock.run_for(1000)
    assert position.text_content() == "2 / 3"
    assert "09:00" in frame.locator("#frameTitle").text_content()
    play.click()
    page.clock.run_for(1000)
    assert position.text_content() == "2 / 3"
    play.click()
    page.clock.run_for(1000)
    assert position.text_content() == "3 / 3"
    assert play.get_attribute("aria-pressed") == "false"
    assert play.get_attribute("title") == frame.evaluate("__('trace.play')")

    frame.locator("#framePrev").click()
    frame.locator("#frameNext").click()
    assert follow.is_checked()
    play.click()
    frame.locator("#timelineSlider").press("ArrowRight")
    assert position.text_content() == "2 / 3"
    assert play.get_attribute("aria-pressed") == "false"
    play.click()
    follow.check()
    assert position.text_content() == "3 / 3"
    assert play.get_attribute("aria-pressed") == "false"

    # A full trace is only fetched once per poll even when the run is active.
    payload["latest"]["frame"] = _frame(3)
    requests.clear()
    page.clock.run_for(2500)
    frame.wait_for_function("document.querySelector('#framePosition').textContent === '4 / 4'")
    assert len(requests) == 1
    play.click()
    page.locator('[data-tab="docs"]').click()
    frame.wait_for_function("document.querySelector('#framePlay').getAttribute('aria-pressed') === 'false'")
    page.clock.run_for(2000)
    assert position.text_content() == "1 / 4"
    page.locator('[data-tab="dashboard"]').click()
    page.clock.run_for(1000)
    assert position.text_content() == "1 / 4"


def test_flushing_missed_live_ticks_keeps_the_selected_frame(timeline):
    _, frame, payload, requests = timeline
    position = frame.locator("#framePosition")
    payload["latest"]["frame"] = _frame(5)
    requests.clear()
    frame.evaluate("Promise.all([loadTrace(), loadTrace()])")
    assert len(requests) == 1
    assert position.text_content() == "4 / 4"
    frame.locator("#followLatestInput").uncheck()
    payload["trace"]["frames"] = [_frame(i) for i in range(7)]
    payload["latest"]["frame"] = _frame(6)
    frame.evaluate("loadTrace()")
    assert position.text_content() == "6 / 7"
    frame.evaluate("setLocale('en')")
    assert "Day 3" in frame.locator("#frameTitle").text_content()
    assert "13:00" in frame.locator("#frameTitle").text_content()
    assert "7 frames" in frame.locator("#traceStatus").text_content()


def test_failed_reload_keeps_cursor_and_new_run_clears_old_frames(timeline):
    _, frame, payload, _ = timeline
    frame.locator("#framePrev").click()
    position = frame.locator("#framePosition")
    payload["error"] = "offline"
    reload_button = frame.locator("#reloadTraceBtn")
    reload_button.click()
    frame.locator("#messageLine.error", has_text="offline").wait_for()
    assert position.text_content() == "2 / 3"
    assert "09:00" in frame.locator("#latestFrameBox").text_content()
    assert "offline" in frame.locator("#traceStatus").text_content()

    # simulation_trace.json and latest_frame.json are written independently.
    # The old live frame must never be attributed to a newly initialized map.
    del payload["error"]
    payload["trace"] = {"meta": {"run_id": "run-2"}, "map": {"nodes": [{"id": "park"}]}, "frames": []}
    reload_button.click()
    frame.locator("#framePosition", has_text="0 / 0").wait_for()
    for control in ("framePrev", "framePlay", "frameNext", "timelineSlider"):
        assert frame.locator("#" + control).is_disabled()
    assert frame.locator("#timelineSlider").get_attribute("max") == "0"
    assert "09:00" not in frame.locator("#frameTitle").text_content()
    assert "09:00" not in frame.locator("#latestFrameBox").text_content()
    assert "offline" not in frame.locator("#traceStatus").text_content()
