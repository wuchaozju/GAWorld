"""Exercise the distributed-world owner dialog with a local, in-memory hub."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://cluster.test"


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
def console(browser):
    page = browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(5000)
    page.clock.install()
    writes, errors = [], []
    world = {"id": "w12345678", "name": "Town", "can_write": True, "mine": True, "visibility": "private"}
    cluster = {
        "world": world,
        "running": True,
        "hub": {"agent_ids": [1], "sim_day": 2, "sim_time": "10:00", "waiting_for": ["n1"]},
        "sync_timeout_seconds": 60,
        "unserved_agent_ids": [5, 9],
        "nodes": [
            {
                "id": "n1",
                "name": "Lab",
                "agent_ids": [2, 3, 4],
                "running_agent_ids": [2, 3, 4],
                "state": "running",
                "online": True,
                "participating": True,
                "sim_day": 2,
                "sim_time": "09:00",
            },
            {
                "id": "n2",
                "name": "Room 2",
                "agent_ids": [5],
                "running_agent_ids": [5],
                "state": "retrying",
                "online": True,
                "participating": False,
                "error": "download timed out",
            },
        ],
    }

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "cluster.test":
            return route.abort()
        if req.method == "POST":
            data = req.post_data_json
            writes.append((url.path, data))
            if url.path == "/api/cluster/nodes":
                created = {
                    "id": "n3",
                    "name": data["name"],
                    "allocation": data.get("allocation", "manual"),
                    "agent_ids": [] if data.get("allocation") == "auto" else [6],
                    "running_agent_ids": [],
                    "next_agent_ids": [] if data.get("allocation") == "auto" else [6],
                    "online": False,
                }
                cluster["nodes"].append(created)
                return route.fulfill(json={"node": created, "token": "w12345678.n3.test"})
            if url.path == "/api/cluster/nodes/n1/agents":
                if data["agent_ids"] == "5":
                    return route.fulfill(status=400, json={"error": "Resident 5 belongs to Room 2"})
                node = cluster["nodes"][0]
                auto = data.get("allocation") == "auto"
                node.update(
                    allocation="auto" if auto else "manual",
                    agent_ids=[] if auto else [2, 3],
                    next_agent_ids=[3, 4] if auto else [2, 3],
                )
                return route.fulfill(json={"node": node})
            return route.fulfill(status=404, json={})
        if url.path.startswith("/api/"):
            payloads = {
                "/api/worlds": {"mode": "accounts", "current": world, "worlds": [world]},
                "/api/cluster": cluster,
            }
            return route.fulfill(json=payloads.get(url.path, {}))
        if url.path == "/dashboard":
            return route.fulfill(content_type="text/html", body="Dashboard")
        file = ROOT / ("site/console/index.html" if url.path == "/console" else url.path.lstrip("/"))
        if file.is_file() and file.is_relative_to(ROOT / "site"):
            return route.fulfill(path=file)
        return route.fulfill(status=404)

    try:
        page.route("**/*", serve)
        page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
        page.goto(BASE + "/console#dashboard")
        page.wait_for_function("window.getLocale?.() === 'zh-CN'")
        yield page, cluster, writes
        assert not errors
    finally:
        page.close()


def test_live_allocation_edit_survives_polls_and_server_rejection(console):
    page, cluster, writes = console
    page.locator("#worldManageBtn").click()
    row = page.locator('[data-node-id="n1"]')
    row.get_by_role("button", name="调整分配").click()
    field = row.get_by_label("下轮分配的居民编号")
    assert field.input_value() == "2-4"
    assert page.locator("#worldSyncTimeout").input_value() == "60"
    assert "第 2 天 10:00 · 正在等待 Lab" in page.locator("#worldHubLine").inner_text()
    assert "5, 9" in page.locator("#worldClusterWarning").inner_text()
    assert "正在重试" in page.locator('[data-node-id="n2"]').inner_text()
    assert "download timed out" in page.locator('[data-node-id="n2"]').inner_text()
    field.fill("5")
    cluster["nodes"][0]["sim_time"] = "10:00"
    page.clock.fast_forward(5100)
    row.get_by_text("运行中 · 第 2 天 10:00").wait_for()
    assert field.input_value() == "5" and field.evaluate("el => el === document.activeElement")
    field.press("Enter")
    row.get_by_role("alert").filter(has_text="Resident 5 belongs to Room 2").wait_for()
    assert field.input_value() == "5"
    field.fill("2-3")
    row.get_by_role("button", name="保存分配").click()
    row.get_by_text("本轮居民 2-4 · 下轮分配 2-3").wait_for()
    assert row.get_by_text("已保存，下轮生效。").is_visible()
    assert writes == [
        ("/api/cluster/nodes/n1/agents", {"agent_ids": "5"}),
        ("/api/cluster/nodes/n1/agents", {"agent_ids": "2-3"}),
    ]


def test_mobile_legacy_status_and_cancel_in_english(console):
    page, cluster, writes = console
    page.set_viewport_size({"width": 360, "height": 780})
    page.evaluate("() => { GAWorldTheme.set('dark'); return setLocale('en'); }")
    cluster.pop("unserved_agent_ids")
    cluster.update(running=False, hub={"agent_ids": []}, sync_timeout_seconds=0)
    cluster["nodes"] = [{"id": "n1", "name": "LongName" * 8, "agent_ids": [2, 3], "online": False}]
    page.locator("#worldManageBtn").click()
    row = page.locator('[data-node-id="n1"]')
    row.get_by_role("button", name="Edit allocation").click()
    row.get_by_label("Resident IDs for the next run").fill("4")
    assert "offline" in row.inner_text()
    assert page.locator("#worldSyncTimeout").input_value() == "0"
    assert "one participating resident" in page.locator("#worldClusterWarning").inner_text()
    assert page.locator("#worldDialog").evaluate("el => el.scrollWidth <= el.clientWidth")
    row.get_by_role("button", name="Cancel").click()
    row.get_by_role("button", name="Edit allocation").click()
    assert row.get_by_label("Resident IDs for the next run").input_value() == "2-3"
    assert not writes


def test_refresh_failure_recovers_and_a_removed_node_still_has_unserved_residents(console):
    page, cluster, writes = console
    page.route(BASE + "/api/cluster", lambda route: route.fulfill(status=503), times=1)
    page.locator("#worldManageBtn").click()
    stale = page.locator("#worldClusterStale")
    stale.wait_for()
    cluster["nodes"] = []
    page.clock.fast_forward(5100)
    stale.wait_for(state="hidden")
    warning = page.locator("#worldClusterWarning")
    assert "5, 9" in warning.inner_text()
    cluster.update(running=False, unserved_agent_ids=[])
    page.clock.fast_forward(5100)
    warning.wait_for(state="hidden")
    assert not writes


def test_new_auto_node_waits_for_next_run_and_previews_follow_connections(console):
    page, cluster, writes = console
    cluster["hub"].update(agent_ids=[1, 6, 7], next_agent_ids=[1, 6, 7])
    page.locator("#worldManageBtn").click()
    page.locator("#worldNodeName").fill("Lab 3")
    ids = page.locator("#worldNodeAgents")
    ids.fill("2-3")
    page.locator("#worldNodeAllocation").select_option("auto")
    assert ids.is_hidden() and ids.is_disabled()
    page.locator("#worldNodeAdd").click()
    row = page.locator('[data-node-id="n3"]')
    row.get_by_text("本轮未分配居民 · 连接后才能参与下轮均分").wait_for()
    assert writes == [("/api/cluster/nodes", {"name": "Lab 3", "allocation": "auto", "agent_ids": []})]
    assert "w12345678.n3.test" in page.locator("#worldNodeCommandText").inner_text()
    cluster["nodes"][2].update(online=True, next_agent_ids=[7])
    cluster["hub"]["next_agent_ids"] = [1, 6]
    page.clock.fast_forward(5100)
    row.get_by_text("本轮未分配居民 · 下轮预计负责居民 7").wait_for()
    assert "下轮预计负责居民 1, 6" in page.locator("#worldHubLine").inner_text()
    cluster.update(running=False, hub={"agent_ids": [1, 6], "next_agent_ids": [1, 6]})
    page.clock.fast_forward(5100)
    row.get_by_text("下轮预计负责居民 7", exact=True).wait_for()
    assert "本服务器下轮预计负责居民 1, 6" in page.locator("#worldHubLine").inner_text()


def test_change_allocation_method_both_ways_while_running(console):
    page, _cluster, writes = console
    page.locator("#worldManageBtn").click()
    row = page.locator('[data-node-id="n1"]')
    row.get_by_role("button", name="调整分配").click()
    mode = row.get_by_label("分配方式")
    mode.select_option("auto")
    page.clock.fast_forward(5100)
    assert mode.input_value() == "auto"
    row.get_by_role("button", name="保存分配").click()
    row.get_by_text("本轮居民 2-4 · 下轮预计负责居民 3-4").wait_for()
    assert row.locator(".node-allocation").inner_text() == "自动均分"
    row.get_by_role("button", name="调整分配").click()
    assert mode.input_value() == "auto" and row.locator("input").is_hidden()
    mode.select_option("manual")
    field = row.get_by_label("下轮分配的居民编号")
    assert field.input_value() == ""
    field.fill("2-3")
    row.get_by_role("button", name="保存分配").click()
    row.get_by_text("本轮居民 2-4 · 下轮分配 2-3").wait_for()
    assert writes == [
        ("/api/cluster/nodes/n1/agents", {"allocation": "auto", "agent_ids": []}),
        ("/api/cluster/nodes/n1/agents", {"agent_ids": "2-3"}),
    ]


def test_english_no_share_and_legacy_manual_creation(console):
    page, cluster, writes = console
    page.set_viewport_size({"width": 360, "height": 780})
    page.evaluate("() => { GAWorldTheme.set('dark'); return setLocale('en'); }")
    cluster["nodes"][0].update(allocation="auto", agent_ids=[], next_agent_ids=[])
    page.locator("#worldManageBtn").click()
    row = page.locator('[data-node-id="n1"]')
    row.get_by_text("No residents expected next run", exact=False).wait_for()
    assert "This run · residents 2-4" in row.inner_text()
    assert row.locator(".node-allocation").inner_text() == "Split evenly"
    assert page.locator("#worldDialog").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.locator("#worldNodeName").fill("Manual")
    page.locator("#worldNodeAgents").fill("6")
    page.locator("#worldNodeAdd").click()
    page.locator('[data-node-id="n3"]').wait_for()
    assert writes == [("/api/cluster/nodes", {"name": "Manual", "agent_ids": "6"})]
