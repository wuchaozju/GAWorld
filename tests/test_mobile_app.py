"""Phone navigation, resident-scoped history and offline recovery through the normal HTTP entry points."""

import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer

import pytest

from gaworld.apps import dashboard_server, twin_server
from gaworld.twin import binding
from gaworld.twin.backend import TwinBackend


@contextmanager
def serving(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def phone():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
            )
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            yield page
            assert not errors
        finally:
            browser.close()


def test_world_mobile_navigation(phone):
    with serving(dashboard_server.DashboardHandler) as base:
        person = {"id": 1, "name": "林青", "job": "教师", "profile_text": "在南街小学教书。"}
        phone.route(
            "**/api/city/catalogue",
            lambda r: r.fulfill(
                json={
                    "selected": "south",
                    "cities": [{"name": "南城", "slug": "south", "count": 1}],
                }
            ),
        )
        phone.route("**/api/city/agents?*", lambda r: r.fulfill(json={"matched": 1, "agents": [person]}))
        phone.route(
            "**/api/city/agent?*", lambda r: r.fulfill(json={"city": {"name": "南城"}, "agent": person})
        )
        phone.goto(base + "/site/mobile/")
        phone.get_by_role("link", name="浏览城市").click()
        phone.locator("#residentQuery").fill("教师")
        with phone.expect_request(lambda req: "/api/city/agents?" in req.url and "q=%E6%95%99" in req.url):
            phone.get_by_role("button", name="搜索居民").click()
        phone.locator("#roster a").click()
        phone.get_by_text("在南街小学教书。").wait_for()
        assert "city=south" in phone.url
        phone.locator("#rosterBack").click()
        assert phone.locator("#residentQuery").input_value() == "教师"
        phone.locator('[data-nav="lab"]').click()
        phone.get_by_role("button", name="互动").click()
        assert phone.locator("#toolsList a:visible").count() == 2
        phone.route(
            "**/api/research/studies",
            lambda r: r.fulfill(
                json={
                    "studies": [{"id": "one", "stage": "evaluated", "title": "社区实验"}],
                }
            ),
        )
        phone.route(
            "**/api/research/studies/one",
            lambda r: r.fulfill(
                json={
                    "id": "one",
                    "title": "社区实验",
                    "stage": "evaluated",
                    "reading": {"lead": "统计已完成。"},
                }
            ),
        )
        phone.locator('[data-nav="me"]').click()
        phone.get_by_role("link", name="我的研究").click()
        phone.get_by_role("link", name="社区实验").click()
        phone.get_by_text("统计已完成。").wait_for()
        assert phone.locator("#studyCard a").get_attribute("href").endswith("?study_id=one")
        assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
        phone.evaluate("navigator.serviceWorker.ready")
        phone.wait_for_function("!!navigator.serviceWorker.controller")
        phone.unroute("**/api/research/studies/one")
        phone.context.set_offline(True)
        phone.reload()
        phone.locator("#worldError").wait_for()
        assert not phone.get_by_text("统计已完成。").is_visible()
        phone.locator('[data-nav="lab"]').click()
        phone.get_by_role("heading", name="实验工具").wait_for()


def test_twin_offline_report_reconnects_to_bound_resident(phone, tmp_path):
    roster = tmp_path / "roster.csv"
    roster.write_text("id,name,job\n1,林青,教师\n2,陈雨,医生\n", encoding="utf-8")
    backend = TwinBackend(
        root=str(tmp_path / "logs"),
        bindings_path=str(tmp_path / "bindings.json"),
        roster_path=str(roster),
        diary_dir=str(tmp_path),
        state_dir=str(tmp_path),
        memory_dir=str(tmp_path),
        city_places=[],
    )
    code = binding.issue_code(agent_id=None, path=backend.bindings_path)
    with serving(twin_server.make_handler(backend)) as base:
        phone.goto(base + "/m")
        phone.locator("#introStart").click()
        phone.locator("#codeInput").fill(code)
        phone.locator("#codeSubmit").click()
        phone.locator("#agentList button").first.click()
        phone.wait_for_function("document.querySelector('#agentLabel').textContent === '林青'")
        phone.evaluate("navigator.serviceWorker.ready")
        phone.wait_for_function("!!navigator.serviceWorker.controller")
        phone.context.set_offline(True)
        phone.reload()
        phone.locator('[data-nav="record"]').click()
        phone.locator("#noteInput").fill("离线笔记")
        phone.locator("#reportButton").click()
        phone.locator("#placeCancel").click()
        phone.wait_for_function("document.querySelector('#queueState').textContent.includes('待上传')")
        phone.locator('[data-nav="settings"]').click()
        phone.locator("#switchAgent").click()
        phone.get_by_text("请先联网同步待上传的记录，再更换居民。").wait_for()
        phone.context.set_offline(False)
        phone.locator('[data-nav="history"]').click()
        phone.get_by_text("未记录位置 · 离线笔记").wait_for()
        assert phone.locator(".history-row").count() == 1
        phone.locator('[data-nav="settings"]').click()
        phone.locator("#switchAgent").click()
        phone.locator("#agentList button").nth(1).click()
        phone.wait_for_function("document.querySelector('#agentLabel').textContent === '陈雨'")
        phone.locator('[data-nav="history"]').click()
        assert phone.locator(".history-row").count() == 0
