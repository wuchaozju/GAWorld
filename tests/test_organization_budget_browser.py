"""Exercise the budget panel against a temporary world and the actual queue."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from gaworld.apps import organizations_api as api
from tests.test_organization_elections import advance
from tests.test_organization_governance import boot, queue, seed

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def budget_world(tmp_path, monkeypatch):
    svc = boot(tmp_path, budget={"enabled": True, "budget_cents": 800})
    monkeypatch.setattr(api.world_paths, "memory_base_dir", lambda: str(tmp_path / "memory"))
    monkeypatch.setattr(api.world_paths, "effective_config", lambda: svc.config)
    seed(svc)
    svc.process_day(1)
    try:
        yield svc
    finally:
        svc.close()


def test_budget_workflow_in_dashboard(budget_world, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    svc = budget_world
    errors = []

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "budget.test":
            return route.abort()
        if url.path.startswith("/api/organizations"):
            if req.method == "POST":
                payload, status = api.handle_post(url.path, req.post_data_json)
            else:
                payload, status = api.handle_get(url.path, parse_qs(url.query))
            return route.fulfill(json=payload, status=status)
        if url.path == "/api/agents":
            return route.fulfill(json={"agents": [{"id": n, "name": f"成员{n}"} for n in svc.agents]})
        if url.path.startswith("/api/"):
            return route.fulfill(json={"mode": "single"})
        path = ROOT / url.path.lstrip("/")
        return route.fulfill(path=path) if path.is_file() else route.fulfill(status=404)

    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
        page.set_default_timeout(5000)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.route("**/*", serve)
        page.goto("http://budget.test/site/dashboard/organizations.html")
        page.locator("[data-org-id=care]").click()
        panel = page.locator("#orgBudget")
        find = panel.locator
        person = find("[name=agent_id]")
        project = find("[name=project_id]")
        button = find("button[type=submit]")
        refresh = page.locator("#orgRefresh")
        expect = pw.expect

        def submit():
            with page.expect_response(
                lambda r: r.request.method == "POST" and r.url.endswith("/commands")
            ) as reply:
                button.click()
            assert reply.value.status == 202
            expect(find(".budget-feedback")).to_contain_text("申请已排队")
            return reply.value.json()["payload"]

        def settle(day, next_stage):
            advance(svc, day)
            refresh.click()
            expect(find("h3")).to_contain_text(next_stage)

        expect(panel).to_contain_text("总预算 ¥8.00")
        expect(panel).to_contain_text("Day 2")
        monkeypatch.setattr(api, "_can_write", lambda: False)
        refresh.click()
        expect(find("form")).to_have_count(0)
        expect(panel).to_contain_text("只读")
        monkeypatch.setattr(api, "_can_write", lambda: True)
        config = svc.config["organizations"]["budget"]
        monkeypatch.setitem(config, "enabled", False)
        refresh.click()
        expect(panel).to_contain_text("未开放预算操作")
        expect(find("form")).to_have_count(0)
        monkeypatch.setitem(config, "enabled", True)
        refresh.click()
        person.select_option("1")
        find("[name=kind]").select_option("room")
        find("[name=cost]").fill("8.01")
        button.click()
        expect(find(".budget-feedback")).to_contain_text("不得超过")
        assert len(svc.store.commands()) == 1

        # Keep a draft on refresh, excluding other members' queued proposals.
        queue(svc, "project", agent_id=2, kind="care", cost_cents=500, command_id="other")
        find("[name=cost]").fill("6.03")
        refresh.click()
        expect(person.locator("option[value='2']")).to_have_js_property("disabled", True)
        expect(person).to_have_value("1")
        expect(find("[name=cost]")).to_have_value("6.03")
        command = submit()
        assert command["cost_cents"] == 603
        expect(person.locator("option[value='1']")).to_have_js_property("disabled", True)

        queue(svc, "remove_member", agent_id=4)
        settle(1, "讨论项目")
        project.select_option(command["command_id"])
        expect(person.locator("option[value='4']")).to_have_js_property("disabled", True)
        person.select_option("3")
        find("[name=choice]").select_option("support")
        find("[name=reason]").fill("<img> 休息有益")
        submit()
        project.select_option(command["command_id"])
        expect(person.locator("option[value='3']")).to_have_js_property("disabled", True)
        project.select_option("other")
        expect(person.locator("option[value='3']")).to_have_js_property("disabled", False)

        settle(2, "分配投票")
        find(".budget-project summary").click()
        expect(panel).to_contain_text("<img> 休息有益")
        expect(find("img")).to_have_count(0)
        project.select_option(command["command_id"])
        person.select_option("3")
        vote = submit()
        assert vote["type"] == "allocate" and vote["project_id"] == command["command_id"]
        project.select_option("other")
        expect(person.locator("option[value='3']")).to_have_js_property("disabled", True)

        settle(3, "等待交付")
        expect(find("form")).to_have_count(0)
        expect(panel).to_contain_text("当前预留 ¥6.03")
        expect(panel).to_contain_text("未获选")
        settle(4, "已结算")
        expect(panel).to_contain_text("已交付")
        expect(panel).to_contain_text("实付 ¥6.03")
        expect(panel).to_contain_text("3 人受益")
        expect(panel).to_contain_text("平均压力 0.500 → 0.450")
        assert svc.store.get("projects", command["command_id"])["paid_cents"] == 603
        assert panel.evaluate("(el) => el.scrollWidth <= el.clientWidth")
        assert not errors
        browser.close()
