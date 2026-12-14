"""Check the forecast form and saved results offline, without starting a simulation."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from gaworld.apps import forecast_api
from gaworld.forecast import events, verdict

ROOT = Path(__file__).resolve().parents[1]
URL = "http://gaworld.test/site/dashboard/research.html?tab=forecast"


@pytest.fixture(scope="module")
def chromium():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def forecast(chromium, monkeypatch):
    runs, posts, errors = [], [], []
    cities = [{"slug": "demo", "name": "示例市", "count": 30}]
    monkeypatch.setattr("gaworld.interview.roster.city_catalogue", lambda: cities)
    monkeypatch.setattr("gaworld.research.base_config.providers", lambda: [{"name": "offline"}])
    monkeypatch.setattr("gaworld.forecast.run.list_runs", lambda: runs)

    def serve(route):
        path = urlsplit(route.request.url).path
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path == forecast_api.PREFIX:
            return route.fulfill(json=forecast_api.overview())
        if path == forecast_api.PREFIX + "/run":
            posts.append(route.request.post_data_json)
            return route.fulfill(status=400, json={"error": "离线测试"})
        if path == forecast_api.PREFIX + "/fc_saved":
            return route.fulfill(json=runs[0])
        if path.startswith("/api/"):
            return route.fulfill(json={})
        asset = (ROOT / path.lstrip("/")).resolve()
        if asset.is_relative_to(ROOT) and asset.is_file():
            return route.fulfill(path=asset)
        return route.abort()

    page = chromium.new_page(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    page.set_default_timeout(5000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", serve)
    yield page, runs, posts
    page.close()
    assert not errors


def test_first_visit_and_custom_event_keywords(forecast):
    page, _, posts = forecast
    page.goto(URL)
    page.wait_for_selector("#fcStart:enabled")
    assert page.locator("#fcStart").evaluate("el => el.getBoundingClientRect().bottom <= innerHeight")
    assert page.locator("#fcResults[hidden]").count() == 1
    page.select_option("#fcEvent", "earthquake")
    assert "不估计发生频率" in page.inner_text("#fcEventNote")
    page.select_option("#fcEvent", "custom")
    page.fill("#fcCustomName", "交通中断")
    page.fill("#fcCustomDescription", "暴雪导致多条公交线路停运。")
    page.select_option("#fcCustomOrigin", "exogenous")
    keywords = page.locator("#fcCustomKeywords")
    assert keywords.is_hidden()
    page.select_option("#fcCustomOrigin", "endogenous")
    assert keywords.is_visible()
    page.click("#fcStart")
    assert keywords.evaluate("el => el === document.activeElement")
    assert not posts
    keywords.fill("公交停运，线路中断、公交停驶")
    with page.expect_response("**/api/research/forecast/run"):
        page.click("#fcStart")
    assert len(posts) == 1
    assert posts[0]["custom_event"]["keywords"] == ["公交停运", "线路中断", "公交停驶"]
    page.wait_for_selector("#fcStart:enabled")
    assert "离线测试" in page.inner_text("#fcProgress")


def test_completed_job_excludes_unfinished_runs_and_missing_answers(forecast):
    page, runs, _ = forecast
    page.goto(URL)
    page.wait_for_selector("#fcStart:enabled")
    page.select_option("#fcHorizon", "3m")
    page.click(".fc-options summary")
    page.select_option("#fcSample", "6")
    assert "240" in page.inner_text("#fcEstimate")
    runs.append(
        {
            "id": "fc_saved",
            "city": "demo",
            "city_name": "示例市",
            "event": events.event_by_id("cold_wave").to_dict(),
            "horizon": "3m",
            "horizon_label": "三个月后",
            "seeds": 3,
            "residents": 6,
            "mechanism": {"hits": 0, "ok_worlds": 1, "quiet_worlds": 3, "frequency": 0},
            "verdict": verdict.band(0, ok_worlds=1, seeds=3),
            "resident": {"n": 0, "rate": None, "invalid": 6},
        }
    )
    page.route("**/forecast/run", lambda route: route.fulfill(status=202, json={"job_id": "offline"}))
    page.route(
        "**/forecast/jobs/offline",
        lambda route: route.fulfill(json={"status": "done", "result": {"run_id": "fc_saved"}}),
    )
    page.click("#fcStart")
    page.wait_for_selector("#fcResults")
    assert "fc=fc_saved" in page.url
    assert page.is_enabled("#fcStart")
    assert "2 组未完成" in page.inner_text("#fcTracks")
    assert "无法判断出现频率" in page.inner_text("#fcTracks")
    assert "0%" not in page.inner_text("#fcTracks")
    assert "6 份回答缺失" in page.inner_text("#fcTracks")
    assert "没有足够的数据" in page.inner_text("#fcImpact")


@pytest.mark.parametrize(
    ("variant", "event_id"),
    [("dashboard", "cold_wave"), ("dashboard", "earthquake"), ("terminal", "cold_wave")],
)
def test_mobile_saved_result_stays_attached_to_its_event(forecast, variant, event_id):
    page, runs, posts = forecast
    event = events.event_by_id(event_id)
    hits = 2 if event.endogenous else 0
    runs.append(
        {
            "id": "fc_saved",
            "city": "demo",
            "city_name": "示例市",
            "event": event.to_dict(),
            "horizon": "3m",
            "horizon_label": "三个月后",
            "seeds": 3,
            "residents": 6,
            "mechanism": {"hits": hits, "ok_worlds": 3, "quiet_worlds": 3, "frequency": hits / 3},
            "verdict": verdict.band(hits / 3),
            "resident": {"n": 6, "rate": 0.75},
            "impact": {"effects": [{"metric": "stress", "metric_label": "压力", "mean": 0.1, "n": 6}]},
        }
    )
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(URL.replace("dashboard", variant) + "&fc=fc_saved")
    page.wait_for_selector("#fcVerdict")
    page.evaluate("document.documentElement.dataset.theme = 'dark'")
    assert page.input_value("#fcEvent") == event_id
    assert page.locator("#fcChanged").is_hidden()
    assert "示例市" in page.inner_text("#fcVerdict")
    assert event.name in page.inner_text("#fcVerdict")
    if not event.endogenous:
        assert runs[0]["verdict"]["label"] not in page.inner_text("#fcResults")
    page.select_option("#fcEvent", "heat_wave")
    assert page.locator("#fcChanged").is_visible()
    assert event.name in page.inner_text("#fcVerdict")
    assert "高温热浪" not in page.inner_text("#fcVerdict")
    page.click("#fcMethod > summary")
    assert page.locator("#fcBands li").count() == (len(verdict.BANDS) if event.endogenous else 0)
    page.click("#fcImpact details > summary")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.evaluate("setLocale('en', false)")
    assert page.input_value("#fcEvent") == "heat_wave"
    assert page.locator("#fcChanged").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not posts
