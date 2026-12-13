"""Create, review, correct and manage organizations without touching the running world."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from gaworld.apps import organizations_api as api
from tests.test_organization_governance import boot, queue

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://organizations.test"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    svc = boot(tmp_path, ids=(1, 2, 3))
    monkeypatch.setattr(api.world_paths, "memory_base_dir", lambda: str(tmp_path / "memory"))
    monkeypatch.setattr(api.world_paths, "effective_config", lambda: svc.config)
    requests, errors = [], []
    scope = {"world": "w", "city": "here"}
    agents = [{"id": i, "name": f"居民{i}", "configured": i == 3} for i in (1, 2, 3, 4)]

    def serve(route):
        request = route.request
        url = urlsplit(request.url)
        if url.hostname != "organizations.test":
            return route.abort()
        if request.method == "POST":
            requests.append(url.path)
            if url.path != "/api/organizations/commands":
                return route.abort()
            data, status = api.handle_post(url.path, request.post_data_json)
            return route.fulfill(json=data, status=status)
        if url.path.startswith("/api/organizations"):
            data, status = api.handle_get(url.path, parse_qs(url.query))
            return route.fulfill(json=data, status=status)
        if url.path.startswith("/api/"):
            return route.fulfill(
                json={
                    "/api/worlds": {"mode": "single"},
                    "/api/agents": {"agents": agents, "scope": scope},
                    "/api/config": {"agent_ids": [3], "sim_days": 1, "llm": {"providers": ["local"]}},
                    "/api/run/status": {"running": False},
                }.get(url.path, {})
            )
        path = {"/console": "site/console/index.html", "/dashboard": "site/dashboard/index.html"}.get(
            url.path, url.path.lstrip("/")
        )
        file = ROOT / path
        return route.fulfill(path=file) if path.startswith("site/") and file.is_file() else route.abort()

    try:
        with pw.sync_playwright() as driver:
            try:
                browser = driver.chromium.launch()
            except pw.Error as exc:
                pytest.skip(f"Chromium unavailable: {exc}")
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(5000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", serve)
            yield page, svc, requests, pw.expect
            browser.close()
            assert not errors
    finally:
        svc.close()


def test_pending_preview_to_run_draft_and_settled_organization(desk):
    page, svc, requests, expect = desk
    page.goto(BASE + "/console#organizations")
    org = page.frame_locator('iframe[title="organizations"]').locator
    org("#orgNew").click()
    form = org("#orgCreateForm")
    form.locator("[name=kind]").select_option("company")
    expect(form.locator("#orgFunding")).to_have_value("firms")
    form.locator("[name=name]").fill("松林商店")
    form.locator("[name=organization_id]").fill("pine")
    form.locator("[name=leader_id]").fill("1")
    form.locator("[name=member_ids]").fill("2, 1, 2")
    form.locator("[name=initial_balance]").fill("317.09")
    expect(form).to_contain_text("运行名单缺少 2 位成员")
    form.locator("[type=submit]").click()
    expect(org("#orgPreview")).to_contain_text("¥317.09")
    expect(org("#orgPreview")).to_contain_text("居民1 #1")
    expect(org("#orgPreview li")).to_have_count(2)
    assert svc.store.list_organizations() == []
    org("#orgFilter").select_option("community")
    expect(org("#orgList")).to_contain_text("没有匹配")
    org("#orgFilter").select_option("")
    org("#orgSearch").fill("居民1")
    expect(org("#orgList")).to_contain_text("松林商店")
    org("#orgCommands summary").click()
    org("#orgRefresh").click()
    expect(org("#orgCommands pre")).to_be_visible()
    org("#orgToRun").click()
    run = page.frame_locator('iframe[title="dashboard"]')
    expect(run.locator("#organizationRosterNotice")).to_contain_text("松林商店")
    expect(run.locator("#agentIdsInput")).to_have_value("3,1,2")
    assert requests == ["/api/organizations/commands"]
    svc.process_day(1)
    page.goto(BASE + "/console#organizations")
    expect(org("#orgDetail h2")).to_have_text("松林商店")
    expect(org("#orgPreview")).to_be_hidden()
    org('[data-shortcut="fund"]').click()
    expect(org("#orgCommandInputs [name=source]")).to_have_value("firms")
    org("#orgCommandType").select_option("handover")
    expect(org("#orgCommandInputs option")).to_have_count(2)
    expect(org("#orgCommandInputs option").last).to_have_text("居民2 #2")
    org("#orgReceiptFilter").select_option("selected")
    expect(org("#orgCommands")).to_contain_text("已应用")


def test_rejected_create_retry_and_duplicate_guard_on_mobile(desk):
    page, svc, requests, expect = desk
    queue(svc, "create", "care", kind="community", name="松林", leader_id=1)
    queue(
        svc,
        "create",
        "school",
        kind="community",
        name="学校",
        leader_id=4,
        initial_balance_cents=1912,
        rule="need_first",
        rule_params={"members_only": False, "min_age": 12, "max_award_cents": 123},
    )
    svc.process_day(1)
    page.set_viewport_size({"width": 360, "height": 740})
    page.emulate_media(color_scheme="dark")
    page.goto(BASE + "/site/dashboard/organizations.html")
    find = page.locator
    find("#orgReceiptFilter").select_option("rejected")
    expect(find("#orgCommands article")).to_have_count(1)
    expect(find("#orgCommands")).to_contain_text("本次仿真未包含")
    find("[data-retry]").click()
    form = find("#orgCreateForm")
    expect(form.locator("[name=initial_balance]")).to_have_value("19.12")
    expect(form.locator("[name=cap]")).to_have_value("1.23")
    expect(form.locator("[name=rule]")).to_have_value("need_first")
    form.locator("[name=leader_id]").fill("2")
    form.locator("[name=organization_id]").fill("care")
    form.locator("[type=submit]").click()
    expect(find("#orgCreateError")).to_contain_text("代号已使用")
    assert not requests
    form.locator("[name=organization_id]").fill("school")
    form.locator("[type=submit]").click()
    expect(find("#orgPreview")).to_contain_text("学校")
    assert svc.store.commands()[-1]["payload"]["rule_params"] == {
        "members_only": False,
        "min_age": 12,
        "max_award_cents": 123,
    }
    assert requests == ["/api/organizations/commands"]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_multiple_pending_applications_merge_only_their_unique_members(desk):
    page, svc, requests, expect = desk
    queue(svc, "create", "pine", kind="company", name="松林", leader_id=1, member_ids=[2])
    queue(svc, "create", "bay", kind="community", name="海湾", leader_id=2, member_ids=[4])
    page.goto(BASE + "/console#organizations")
    org = page.frame_locator('iframe[title="organizations"]').locator
    expect(org("#orgPreview")).to_contain_text("同时处理 2 笔创建申请")
    expect(org("#orgAllToRun")).to_contain_text("带入全部 3 位成员")
    org("#orgAllToRun").click()
    run = page.frame_locator('iframe[title="dashboard"]')
    expect(run.locator("#organizationRosterNotice")).to_contain_text("2 家待创建组织")
    ids = run.locator("#agentIdsInput").input_value().split(",")
    assert ids[0] == "3" and sorted(ids) == ["1", "2", "3", "4"]
    assert not requests


def test_config_conflict_opens_cached_settings_without_losing_draft(desk):
    page, _, requests, expect = desk
    tree = {"sim_days": 1, "distributed": {"enabled": True}, "organizations": {"enabled": True}}
    settings = {
        "groups": [{"id": "run", "title": "运行"}],
        "sections": [
            {"id": "simulation", "group": "run", "title": "仿真运行", "keys": ["sim_days"]},
            {"id": "organizations", "group": "run", "title": "持久组织", "keys": ["organizations"]},
        ],
        "docs": {},
        "defaults": tree,
        "tree": tree,
        "sources": {},
        "can_edit_config": True,
        "choices": {},
    }
    # Servers already running before this page update lack the launch_issue field.
    info = {"execution": "next_day_boundary", "enabled": True, "can_write": True, "organizations": []}
    page.route("**/api/organizations", lambda route: route.fulfill(json=info))
    page.route("**/api/settings/overview", lambda route: route.fulfill(json=settings))
    page.goto(BASE + "/console#settings")
    editor = page.frame_locator('iframe[title="settings"]').locator
    days = editor('[data-path="sim_days"]')
    days.fill("6")
    org = page.frame_locator('iframe[title="organizations"]').locator
    for _ in range(2):
        page.goto(BASE + "/console#organizations")
        expect(org("#orgStatus")).to_contain_text("分布式中继")
        org("#orgSettingsLink").click()
        expect(editor("#setSectionSelect")).to_have_value("organizations")
        expect(editor('[data-path="distributed.enabled"]')).to_be_checked()
        editor('#setRail [data-tab="simulation"]').click()
        expect(days).to_have_value("6")
    assert not requests
