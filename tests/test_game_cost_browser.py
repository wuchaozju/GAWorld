"""Game setup estimates in Chromium, with local assets and no provider calls."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from gaworld.apps import jury_api, timeslip_api

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def game_page():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(f"Chromium unavailable: {str(exc).splitlines()[0]}")
        page = browser.new_page()
        page.set_default_timeout(8_000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        agents = [{"id": i, "name": f"居民{i}"} for i in range(1, 7)]
        packets = {
            "/api/worlds": {"mode": "single", "current": None},
            "/api/city/catalogue": {"cities": [{"slug": "test"}]},
            "/api/games/agents": {"agents": agents},
            "/api/games/jury/runs": {"runs": [{"job_id": "trial", "case_title": "模拟案"}]},
            "/api/games/jury/jobs/trial": {
                "status": "done",
                "result": {"rounds_log": [{"round": 0, "speeches": [{"text": "我还有疑问。"}]}]},
            },
            "/api/games/timeslip/agents": {"agents": agents},
            "/api/games/timeslip/runs": {"runs": []},
        }
        for game, api in (("jury", jury_api), ("timeslip", timeslip_api)):
            path = f"/api/games/{game}/catalogue"
            packets[path], status = api.handle_get(path)
            assert status == 200

        def serve(route):
            path = urlsplit(route.request.url).path
            if path in packets:
                return route.fulfill(json=packets[path])
            asset = (ROOT / path.lstrip("/")).resolve()
            if asset.is_relative_to(ROOT / "site") and asset.is_file():
                return route.fulfill(path=asset)
            return route.abort()

        page.route("**/*", serve)
        try:
            yield page
        finally:
            browser.close()
        assert not errors


def test_jury_estimate_includes_each_individual_vote(game_page):
    page = game_page
    page.goto("http://gaworld.test/site/dashboard/jury.html")
    page.locator("#jHistory button").wait_for()
    cost = page.locator("#jCost")
    assert "12–20" in cost.inner_text()
    for i in range(3):
        page.locator("#jAgents input").nth(i).click()
    assert "调用模型 12 次" in cost.inner_text()
    page.locator("#jRounds").fill("2")
    assert "调用模型 9 次" in cost.inner_text()
    page.locator("#jPickRandom").click()
    assert "调用模型 15 次" in cost.inner_text()
    page.route("**/jury/run", lambda r: r.fulfill(status=422, json={"error": "测试已拦截"}))
    with page.expect_request("**/jury/run") as request:
        page.locator("#jRunBtn").click()
    payload = request.value.post_data_json
    assert payload["rounds"] == 2 and len(payload["agent_ids"]) == 5
    page.locator("#jHistory button").click()
    page.get_by_text("我还有疑问。").wait_for()
    assert page.locator("#jRounds").input_value() == "2"
    page.evaluate("setLocale('en')")
    assert "15 model calls" in cost.inner_text()
    page.locator("#jPickNone").click()
    assert "9–15 model calls" in cost.inner_text()


def test_timeslip_estimate_is_per_scene_for_the_whole_cast(game_page):
    page = game_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("http://gaworld.test/site/dashboard/timeslip.html")
    page.locator("#tHistory li").wait_for()
    assert page.locator(".disaster-side").evaluate("el => getComputedStyle(el).position") == "static"
    assert page.locator(".studio-top").evaluate("el => el.offsetHeight < 280")
    cost = page.locator("#tCost")
    for i in range(2):
        page.locator("#tAgents .t-pick").nth(i).click()
    assert "调用模型 5 次" in cost.inner_text()
    page.locator("#tStages").fill("2")
    assert "调用模型 3 次" in cost.inner_text()
    page.route("**/timeslip/run", lambda r: r.fulfill(status=422, json={"error": "测试已拦截"}))
    with page.expect_request("**/timeslip/run") as request:
        page.locator("#tRunBtn").click()
    payload = request.value.post_data_json
    assert payload["stages"] == 2 and len(payload["agent_ids"]) == 2
    for _ in range(2):
        page.locator("#tPickRandom").click()
        assert page.locator("#tCount").inner_text() == "6"
        assert "调用模型 3 次" in cost.inner_text()
    page.locator("#tStages").fill("8")
    assert "调用模型 9 次" in cost.inner_text()
    page.evaluate("setLocale('en')")
    assert "9 model calls" in cost.inner_text()
    page.locator("#tPickNone").click()
    assert page.locator("#tAgents .is-picked").count() == 0
    assert page.locator("#tRunBtn").is_disabled()


def test_timeslip_export_appears_only_for_a_result_and_cannot_start_twice(game_page):
    page = game_page
    page.route("**/timeslip/run", lambda route: route.fulfill(json={"job_id": "trip"}))
    result = {
        "dynasty": {"dynasty": "唐"},
        "stages": [{"index": 0, "text": "长安城门开启"}],
        "essay": "模拟场景",
    }
    page.route("**/timeslip/jobs/trip", lambda r: r.fulfill(json={"status": "done", "result": result}))
    page.goto("http://gaworld.test/site/dashboard/timeslip.html")
    page.locator("#tAgents .t-pick").first.wait_for()
    page.locator("#tPickRandom").click()
    export = page.locator("#gameExportBtn")
    assert export.is_hidden()
    start = page.locator("#tRunBtn")
    start.click()
    page.locator("#tPickRandom").click()
    assert start.is_disabled()
    export.wait_for()
    assert start.is_enabled()
    with page.expect_download() as download:
        export.click()
    markdown = download.value.path().read_text(encoding="utf-8-sig")
    assert "长安城门开启" in markdown and "模拟场景" in markdown
