"""Phone navigation, resident-scoped history and offline recovery through the normal HTTP entry points."""

import json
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


def test_personal_notebook_pairs_two_phones_and_resolves_offline_edits(phone, tmp_path):
    backend = TwinBackend(root=str(tmp_path), bindings_path=str(tmp_path / "bindings.json"), city_places=[])
    code = binding.issue_code(7, path=backend.bindings_path)

    def connect(page, base, secret):
        page.goto(base + "/site/mobile/#personal")
        page.locator("#introStart").click()
        page.locator("#codeInput").fill(secret)
        page.locator("#codeSubmit").click()
        page.wait_for_function("document.querySelector('#personalStatus').textContent.includes('已连接')")

    with serving(twin_server.make_handler(backend)) as base:
        connect(phone, base, code)
        phone.locator('[name="steps"]').fill("0")
        phone.locator('[name="sleep"]').fill("7.5")
        phone.get_by_role("button", name="保存每日记录").click()
        phone.wait_for_function("document.querySelector('#personalStatus').textContent.startsWith('已连接')")
        phone.locator("#pairDetails summary").click()
        phone.locator("#pairDevice").click()
        phone.wait_for_function("document.querySelector('#pairResult').textContent.startsWith('pair-')")
        pair = phone.locator("#pairResult").inner_text().split("（")[0]
        second = phone.context.browser.new_context(viewport={"width": 360, "height": 780}).new_page()
        try:
            connect(second, base, pair)
            assert second.locator('[name="steps"]').input_value() == "0"
            assert second.locator('[name="sleep"]').input_value() == "7.5"
            phone.context.set_offline(True)
            phone.locator('[name="mood"]').fill("开心")
            phone.get_by_role("button", name="保存每日记录").click()
            phone.wait_for_function(
                "document.querySelector('#personalStatus').textContent.includes('本机待同步 1 条')"
            )
            phone.reload()
            assert phone.locator('[name="mood"]').input_value() == "开心"
            second.locator('[name="mood"]').fill("平静")
            second.get_by_role("button", name="保存每日记录").click()
            second.wait_for_function(
                "document.querySelector('#personalStatus').textContent.startsWith('已连接')"
            )
            phone.context.set_offline(False)
            phone.get_by_role("button", name="保留本机版本").wait_for()
            assert "平静" in phone.locator("#conflictList").inner_text()
            phone.get_by_role("button", name="保留本机版本").click()
            phone.wait_for_function(
                "document.querySelector('#personalStatus').textContent.startsWith('已连接')"
            )
            second.locator("#personalRefresh").click()
            second.wait_for_function("document.querySelector('[name=mood]').value === '开心'")
            second.locator("#toReport").click()
            assert "心情：开心" in second.locator("#noteInput").input_value()
            assert (
                backend.snapshot(second.evaluate("localStorage.getItem('gaworld.twin.token')"))["report"]
                is None
            )
            phone.get_by_text("从 CSV 导入步数与睡眠", exact=True).click()
            phone.locator("#dayFile").set_input_files(
                {"name": "daily.csv", "mimeType": "text/csv", "buffer": b"date,steps,sleep\n2020-03-01,400,8"}
            )
            phone.locator("#importDays").click()
            phone.wait_for_function(
                "document.querySelector('#personalStatus').textContent.startsWith('已连接')"
            )
            second.locator('[data-nav="settings"]').click()
            second.get_by_role("link", name="个人数据与同步").click()
            second.locator("#personalRefresh").click()
            second.get_by_role("button", name="2020-03-01").click()
            assert second.locator('[name="steps"]').input_value() == "400"
            second.get_by_text("个人资料", exact=True).click()
            second.locator('[name="nickname"]').fill("小林")
            second.get_by_role("button", name="保存个人资料").click()
            second.wait_for_function(
                "document.querySelector('#personalStatus').textContent.startsWith('已连接')"
            )
            phone.locator("#personalRefresh").click()
            phone.get_by_text("个人资料", exact=True).click()
            phone.wait_for_function("document.querySelector('[name=nickname]').value === '小林'")
            if not phone.locator("#pairDetails").evaluate("node => node.open"):
                phone.locator("#pairDetails summary").click()
            phone.once("dialog", lambda dialog: dialog.accept())
            phone.locator("#pairedDevices button").click()
            phone.wait_for_function("document.querySelectorAll('#pairedDevices button').length === 0")
            second.locator("#personalRefresh").click()
            second.locator("#authGate").wait_for()
        finally:
            second.context.close()


def test_phone_runs_worker_and_receives_authoritative_receipt(phone, tmp_path, monkeypatch):
    from gaworld.apps import runs, world_paths
    from gaworld.human_behavior.envelope import normalized_events
    from gaworld.human_behavior.runtime import run
    from gaworld.human_behavior.storage import Store

    monkeypatch.setattr(world_paths, "run_root", lambda: str(tmp_path))
    monkeypatch.setenv("GAWORLD_ACCOUNTS_DB", str(tmp_path / "absent.sqlite"))
    monkeypatch.delenv("GAWORLD_DASHBOARD_TOKEN", raising=False)
    monkeypatch.setattr(runs, "RUN_STATE", {"process": None})
    monkeypatch.setattr(runs, "RUN_QUEUE", [])
    monkeypatch.setattr(runs, "foreign_simulator_pid", lambda: None)
    with serving(dashboard_server.DashboardHandler) as base:
        phone.goto(base + "/site/mobile/world.html#me")
        phone.get_by_text("参与世界计算", exact=True).click(timeout=3000)
        phone.locator("#computeMode").select_option("trusted")
        phone.locator("#computeStart").click()
        phone.wait_for_function(
            "Number(document.querySelector('#computeAccepted').textContent) > 0", timeout=45000
        )
        phone.locator("#computeStatus").get_by_text("本次仿真已完成", exact=False).wait_for(timeout=60000)
        download = phone.get_by_role("link", name="下载本次计算记录").get_attribute("href")
        assert phone.request.get(base + download).json()["counts"]["accepted"] > 0
        (path,) = (tmp_path / "human_behavior").glob("*/job.json")
        report = json.loads((path.parent / "result/mobile_compute.json").read_text())
        assert report["mode"] == "trusted" and report["counts"]["accepted"] > 0
        job = json.loads(path.read_text())
        run(tmp_path / "reference", config=job["config"], disruption=job["disruption"])
        with (
            Store(path.parent / "result/state.sqlite") as mobile,
            Store(tmp_path / "reference/state.sqlite") as reference,
        ):
            assert mobile.snapshot() == reference.snapshot()
            assert normalized_events(mobile.events()) == normalized_events(reference.events())


def test_two_phones_compare_resume_and_revoke(phone, tmp_path, monkeypatch):
    from gaworld.apps import runs, world_paths

    monkeypatch.setattr(world_paths, "run_root", lambda: str(tmp_path))
    monkeypatch.setenv("GAWORLD_ACCOUNTS_DB", str(tmp_path / "absent.sqlite"))
    monkeypatch.delenv("GAWORLD_DASHBOARD_TOKEN", raising=False)
    monkeypatch.setattr(runs, "RUN_STATE", {"process": None})
    monkeypatch.setattr(runs, "RUN_QUEUE", [])
    monkeypatch.setattr(runs, "foreign_simulator_pid", lambda: None)
    second = phone.context.browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
    try:
        with serving(dashboard_server.DashboardHandler) as base:
            second.goto(base + "/site/mobile/compute.html")
            second.get_by_text("用邀请码加入已有实验").click()
            phone.goto(base + "/site/mobile/compute.html")
            phone.locator("#computePopulation").fill("24")
            phone.locator("#computeDays").fill("3")
            phone.locator("#computeScope").fill("1-4")
            phone.locator("#computeStart").click()
            phone.get_by_text("管理参与设备").click()
            phone.locator("#inviteScope").fill("5-24")
            phone.locator("#computeInvite").click()
            phone.wait_for_function("document.querySelector('#invitation').textContent.includes('.')")
            second.locator("#computeCode").fill(phone.locator("#invitation").inner_text())
            second.get_by_role("button", name="加入实验").click()
            second.wait_for_function(
                "/与服务器一致 [1-9]/.test(document.querySelector('#computeCompared').textContent)"
            )
            second.context.set_offline(True)
            phone.locator("#computeToggle").click()
            phone.get_by_text("继续接收任务", exact=True).wait_for()
            phone.locator("#computeToggle").click()
            second.context.set_offline(False)
            second.reload()
            second.wait_for_function(
                "/与服务器一致 [1-9]/.test(document.querySelector('#computeCompared').textContent)"
            )
            phone.locator("#deviceList button:enabled").click()
            second.get_by_text("当前世界的设备授权已失效", exact=False).wait_for()
            assert not second.locator("#computeLive").is_visible()
    finally:
        second.context.close()
        runs.stop_all_simulations()
