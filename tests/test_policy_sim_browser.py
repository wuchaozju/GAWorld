"""Policy workbench through Chromium and the real API, with simulated provider replies."""

from __future__ import annotations

import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from gaworld.apps import dashboard_server, policy_sim_api
from gaworld.research import policy_sim

PEOPLE = [
    {"id": i, "age": i + 20, "name": f"测试居民{i}", "job": "职员", "gender": "女", "hukou": "本地"}
    for i in range(1, 5)
]


def answer(prompt, task, provider):
    if task == "optimise":
        return json.dumps(
            {"revised_policy": "改为线上申请", "assessment": "<em>仅为模拟</em>", "risks": ["信息不对称"]}
        )
    if "不完整" in prompt and "测试居民4" in prompt:
        return "{}"
    wellbeing = -1 if "线上申请" in prompt else int("不完整" in prompt)
    return json.dumps(
        {
            "support": 2 if wellbeing < 0 else 0,
            "wellbeing": wellbeing,
            "finance": 1,
            "compliance": 80,
            "concern": "交通成本" if "测试居民1" in prompt else "时间",
        }
    )


@pytest.fixture(scope="module")
def server():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch()
        with ThreadingHTTPServer(("127.0.0.1", 0), dashboard_server.DashboardHandler) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                yield browser, f"http://127.0.0.1:{http.server_port}"
            finally:
                http.shutdown()
                thread.join()
                browser.close()


@pytest.fixture
def policy_page(server, tmp_path, monkeypatch):
    browser, base = server
    monkeypatch.setattr(policy_sim, "policy_root", lambda: tmp_path / "policy")
    monkeypatch.setattr(policy_sim_api, "_LLM_OVERRIDE", answer)
    monkeypatch.setattr("gaworld.interview.roster.recruitment_population", lambda city: PEOPLE)
    monkeypatch.setattr("gaworld.persona.card.load_persona", lambda city, person_id: PEOPLE[person_id - 1])
    errors = []
    page = browser.new_page(viewport={"width": 1360, "height": 950}, reduced_motion="reduce")
    page.set_default_timeout(6000)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.route("**/api/city/catalogue", lambda route: route.fulfill(json={"cities": [{"slug": "demo"}]}))
    page.route(
        "**/api/research/context", lambda route: route.fulfill(json={"providers": [{"name": "offline"}]})
    )
    page.goto(base + "/site/dashboard/research.html?tab=policy")
    page.wait_for_function("document.getElementById('psProvider').options.length > 1 && getLocale()")
    yield page
    page.close()
    assert not errors


def test_run_compare_export_and_reuse(policy_page, tmp_path):
    page = policy_page
    assert page.inner_text("#psCallCount") == "25"
    page.click('[data-ps-example="rent"]')
    assert "租房" in page.input_value("#psPolicy")
    assert page.inner_text("#psCallCount") == "37"
    page.fill("#psCandidate", "不完整的候选答案")
    page.select_option("#psCity", "demo")
    page.select_option("#psProvider", "offline")
    page.fill("#psSeed", "0")
    page.fill("#psSample", "4")
    page.click("#psRules summary")
    for field in page.locator("[data-ps-weight]").all():
        field.fill("0")
    assert not page.locator("#psForm").evaluate("form => form.checkValidity()")
    page.click("#psResetRules")
    page.fill('[data-ps-weight="support"]', "55")
    page.fill('[data-ps-weight="wellbeing"]', "10")
    page.fill("#psLimit", "0")
    assert page.inner_text("#psCallCount") == "13"
    with page.expect_request("**/api/research/policy/run") as post:
        page.click("#psRun")
    request = post.value.post_data_json
    assert request["weights"]["support"] == 55
    assert request["max_hurt_rate"] == request["seed"] == 0
    assert request["goal"] and request["provider"] == "offline"
    page.wait_for_selector("#psResult .ps-notice")
    assert "run=pol-" in page.url
    assert "排除 1 人" in page.inner_text("#psResult .ps-notice")
    assert "B · 候选政策" in page.inner_text("#psResult .ps-notice")
    assert "超过上限" in page.inner_text("#psResult .is-out")
    assert page.locator("#psResult em").count() == 0
    assert "<em>仅为模拟</em>" in page.inner_text("#psResult")
    page.locator("#psResult summary").filter(has_text="分组对比").click()
    assert "本地" in page.inner_text("#psResult details[open]")
    page.locator("#psResult summary").filter(has_text="居民反应").click()
    page.fill("#psResult input[type=search]", "交通成本")
    assert page.locator("#psResult details details:visible").count() == 1
    page.fill("#psResult input[type=search]", "")
    page.select_option("#psResult select", "missing")
    assert "测试居民4" in page.inner_text("#psResult details details:visible")
    with page.expect_download() as download:
        page.click("#psExport")
    assert "共同样本" in download.value.path().read_text(encoding="utf-8")
    page.reload()
    page.wait_for_selector("#psResult .ps-notice")
    page.click("#psReuse")
    assert page.input_value("#psPolicy") == request["policy"]
    assert page.input_value("#psGoal") == request["goal"]
    assert page.input_value("#psLimit") == page.input_value("#psSeed") == "0"
    assert page.input_value("#psSample") == "4"
    assert page.input_value("#psCity") == "demo"
    assert page.input_value("#psProvider") == "offline"
    assert page.input_value('[data-ps-weight="support"]') == "55"
    page.fill("#psPolicy", "还在编辑的草稿")
    page.click("#psRuns button")
    page.click("#psBack")
    assert page.input_value("#psPolicy") == "还在编辑的草稿"
    page.click("#psRuns button")
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#psIterate")
    assert page.input_value("#psPolicy") == "改为线上申请"
    assert page.input_value("#psCandidate") == ""
    assert "run=" not in page.url
    assert len(list((tmp_path / "policy").glob("*.json"))) == 1


def test_small_dark_screen_single_version_and_tab_links(policy_page):
    page = policy_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.evaluate("document.documentElement.dataset.theme='dark'")
    page.click('[data-policy-mode="economic"]')
    assert "policy_mode=economic" in page.url
    page.reload()
    page.wait_for_selector("#epForm")
    page.click('[data-policy-mode="responses"]')
    page.evaluate("document.documentElement.dataset.theme='dark'")
    page.evaluate("window.setLocale('en',false)")
    page.click('[data-ps-example="bus"]')
    assert "buses" in page.input_value("#psCandidate")
    page.fill("#psCandidate", "")
    page.uncheck("#psVerify")
    page.fill("#psSample", "3")
    assert page.inner_text("#psCallCount") == "4"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#psRun")
    page.wait_for_selector("#psResult .ps-notice")
    assert "No ranking" in page.inner_text("#psResult .ps-notice")
    assert "not retested" in page.inner_text("#psResult")
    page.locator("#psResult summary").filter(has_text="All valid responses").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click('[data-policy-mode="housing"]')
    assert "run=" not in page.url
    page.click('[data-policy-mode="responses"]')
    assert "run=pol-" in page.url
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#psDelete")
    page.wait_for_selector("#psForm:not([hidden])", state="attached")
    page.wait_for_selector("#psRuns .rw-hint")
    assert "run=" not in page.url


def test_refresh_follows_the_same_job_without_a_second_post(policy_page, monkeypatch):
    page = policy_page
    entered, release = threading.Event(), threading.Event()
    posts = []

    def slow_answer(prompt, task, provider):
        entered.set()
        assert release.wait(timeout=12)
        return answer(prompt, task, provider)

    def capture(request):
        if request.method == "POST" and request.url.endswith("/policy/run"):
            posts.append(request.url)

    page.on("request", capture)
    monkeypatch.setattr(policy_sim_api, "_LLM_OVERRIDE", slow_answer)
    page.fill("#psPolicy", "草稿不应出现在分享链接中")
    page.fill("#psSample", "3")
    try:
        page.click("#psRun")
        page.wait_for_url("**&policy_job=policy-*")
        assert entered.is_set() and page.is_disabled("#psRun")
        assert "psPolicy" not in page.url
        job_url = page.url
        with page.expect_request("**/api/research/policy/jobs/*"):
            page.reload()
        assert page.url == job_url and page.locator(".ps-draft").is_hidden()
    finally:
        release.set()
    page.wait_for_selector("#psResult .ps-notice")
    assert len(posts) == 1
    assert "policy_job" not in page.url and "run=pol-" in page.url
