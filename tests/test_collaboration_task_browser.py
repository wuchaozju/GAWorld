"""Exercise cooperation setup, recovery and downloads with an isolated dashboard."""

import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import pytest

from gaworld.apps import dashboard_server, world_paths
from gaworld.collaboration.service import CollaborationService

SITE = Path(__file__).resolve().parents[1] / "site"
SESSIONS = "/api/collaboration/sessions"
RESIDENTS = [
    {"id": 1, "name": "陈静", "job": "教师", "residence": "湖滨"},
    {"id": 11, "name": "王林", "job": "室内设计师，兼职摄影"},
    *({"id": n, "name": f"孙{n}", "job": "电工"} for n in range(20, 32)),
]
ANSWER = "# 交付成果\n<em>原样显示</em>"


@pytest.fixture
def collaboration(tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    agents = {agent["id"]: agent for agent in RESIDENTS}
    state = {"fail": False, "posts": [], "errors": []}

    def llm(prompt, task=None, **kwargs):
        if state["fail"]:
            raise RuntimeError("模拟连接中断")
        if task == "collaboration_execute":
            return "一份调研稿"
        if task == "collaboration_review":
            return '{"approved":true}'
        if task == "collaboration_synthesis":
            state["synthesis"] = json.loads(prompt)
            return ANSWER
        return "{}"

    service = CollaborationService(
        config={"step_retries": 0},
        sessions_dir=tmp_path / "sessions",
        memory_dir=tmp_path / "memory",
        agent_loader=agents.get,
        llm=llm,
        background=False,
    )
    monkeypatch.delenv("GAWORLD_DASHBOARD_TOKEN", raising=False)
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(
        world_paths, "effective_config", lambda: {"collaboration": {"sessions_dir": "sessions"}}
    )
    monkeypatch.setattr(dashboard_server, "_COLLABORATION_SERVICE", service)
    server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard_server.DashboardHandler)
    base = f"http://127.0.0.1:{server.server_port}"
    worker = Thread(target=server.serve_forever)
    worker.start()

    def serve(route):
        path = urlsplit(route.request.url).path
        if path.startswith("/site/"):
            asset = (SITE / path.removeprefix("/site/")).resolve()
            if asset.is_relative_to(SITE) and asset.is_file():
                return route.fulfill(path=asset)
            return route.abort()
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path == "/api/agents":
            return route.fulfill(json={"agents": RESIDENTS})
        if path.endswith("/detail"):
            return route.fulfill(json={"capabilities": {"skills": ["方案评审"]}})
        if path.endswith("/avatar"):
            return route.fulfill(
                content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg"/>'
            )
        if path.endswith("/organization-methods"):
            return route.fulfill(
                json={
                    "methods": [
                        {
                            "id": "builtin:full",
                            "name": "全员互联",
                            "builtin": True,
                            "version": 1,
                            "method": {"roles": []},
                        },
                        {
                            "id": "M1",
                            "name": "编审组",
                            "version": 2,
                            "method": {"roles": ["写作", "编辑", "审阅"]},
                        },
                    ]
                }
            )
        if path.startswith((SESSIONS, "/api/collaboration/files/")):
            if route.request.method == "POST":
                state["posts"].append((path, route.request.post_data_json))
            return route.continue_()
        return route.fulfill(json={})

    try:
        with playwright.sync_playwright() as pw:
            try:
                browser = pw.chromium.launch()
            except playwright.Error as exc:
                pytest.skip(f"Chromium unavailable: {exc}")
            try:
                page = browser.new_page()
                page.set_default_timeout(6000)
                page.on("pageerror", lambda error: state["errors"].append(str(error)))
                page.route("**/*", serve)
                page.goto(base + "/site/dashboard/collaboration.html")
                page.wait_for_function(
                    "getLocale() && document.querySelectorAll('.member-card').length === 14"
                )
                page.wait_for_selector('#organizationMethodSelect option[value="M1"]', state="attached")
                yield page, service, state
                assert state["errors"] == []
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)
        service.shutdown()


def test_roster_and_organization_constraints_survive_filtering_and_locale_changes(collaboration):
    page, _, state = collaboration
    page.click('[data-example="cl.example_park"]')
    page.fill("#memberSearch", "湖滨")
    page.locator(".member-card:visible").click()
    page.fill("#role-agent-1", "采访")
    page.fill("#memberSearch", "设计")
    page.locator(".member-card:visible").click()
    page.select_option("#leaderSelect", "11")
    page.select_option("#organizationMethodSelect", "M1")
    page.fill("#taskInput", "评审方案")
    assert page.is_disabled("#leaderSelect")
    assert page.is_disabled("#role-agent-1")
    assert page.is_disabled("#startTaskBtn")
    assert "3" in page.inner_text("#formStatus")
    page.fill("#memberSearch", "#20")
    page.click("#sampleTeamBtn")
    assert page.input_value("#role-agent-20") == "审阅"
    assert page.is_enabled("#startTaskBtn")
    page.evaluate("setLocale('en')")
    assert page.is_disabled("#role-agent-1")
    page.select_option("#organizationMethodSelect", "")
    assert page.input_value("#role-agent-1") == "采访"
    assert page.input_value("#leaderSelect") == "11"
    page.fill("#memberSearch", "电工")
    for identifier in range(21, 32):
        page.click(f'.member-card[data-agent="{identifier}"]')
    page.select_option("#organizationMethodSelect", "builtin:full")
    assert page.is_disabled("#startTaskBtn")
    assert "12" in page.inner_text("#formStatus")
    page.click("#clearTeamBtn")
    assert page.locator(".role-row").count() == 0
    assert not state["posts"]


def test_old_review_feedback_is_readable_without_changing_the_saved_verdict(collaboration):
    page, _, _ = collaboration
    reviews = page.evaluate(
        """inputs => inputs.map(content => GAWorldCooperationPage.activityEntry({
            type: 'review', content, metadata: {approved: false}
        }))""",
        [
            '```json\n{"approved":false,"feedback":"第一段\\n请补充来源',
            '{"approved":true,"feedback":"已读"}',
            '{"approved":false}',
            "请补充来源。",
        ],
    )
    assert [item["speech"] for item in reviews] == ["第一段\n请补充来源…", "已读", "", "请补充来源。"]
    assert all(item["action"] == "提出了修改意见" for item in reviews)


def test_failed_session_resumes_and_downloads_registered_file(collaboration):
    page, service, state = collaboration
    state["fail"] = True
    page.fill("#taskInput", "  调研新路线  ")
    page.click('[data-agent="1"]')
    page.click('[data-agent="11"]')
    page.fill("#role-agent-11", "走访")
    page.select_option("#leaderSelect", "1")
    page.click("#startTaskBtn")
    page.wait_for_selector("#sessionCode")
    identifier = page.inner_text("#sessionCode")
    service.run_session(identifier)
    page.wait_for_selector("#resumeTaskBtn")
    assert "模拟连接中断" in page.inner_text("#sessionNotice")
    state["fail"] = False
    page.click("#resumeTaskBtn")
    page.wait_for_selector("#pauseTaskBtn")
    service.run_session(identifier)
    page.wait_for_selector("#artifactList .is-final")
    assert state["posts"] == [
        (
            SESSIONS,
            {
                "kind": "cooperation",
                "task": "调研新路线",
                "agent_ids": [1, 11],
                "leader_id": 1,
                "role_overrides": {"11": "走访"},
            },
        ),
        (f"{SESSIONS}/{identifier}/resume", {}),
    ]
    assert [entry["content"] for entry in state["synthesis"]["artifacts"]] == ["一份调研稿"] * 2
    assert page.get_attribute("#taskProgress", "aria-valuenow") == "100"
    assert page.is_hidden("#sessionNotice")
    page.click("#artifactList .is-final button")
    page.wait_for_function("document.querySelector('#previewText').textContent.includes('交付成果')")
    assert page.text_content("#previewText") == ANSWER
    assert not page.locator("#previewText em").count()
    with page.expect_download() as result:
        page.click("#previewDownload")
    assert result.value.suggested_filename == "final.md"
    assert result.value.path().read_text(encoding="utf-8") == ANSWER


@pytest.mark.parametrize(("width", "theme"), [(390, "dark"), (1200, "light")])
def test_history_return_and_reuse_preserve_draft_until_confirmed(collaboration, width, theme):
    page, service, state = collaboration
    page.set_viewport_size({"width": width, "height": 820})
    page.emulate_media(color_scheme=theme)
    session = service.create_cooperation([11, 1], task="老街改造", leader_id=11, role_overrides={"1": "记录"})
    service.run_session(session.id)
    page.fill("#taskInput", "新任务")
    page.click("#taskHistoryBtn")
    page.fill("#taskHistory input", session.id)
    page.locator("#sessionList .session-entry").click()
    page.wait_for_selector("#activityFeed .activity-event")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.click("#newTaskBtn")
    assert page.input_value("#taskInput") == "新任务"
    page.click("#taskHistoryBtn")
    page.locator("#sessionList .session-entry").click()
    page.once("dialog", lambda d: d.dismiss())
    page.click("#reuseTaskBtn")
    assert page.is_visible("#activeTaskTitle")
    page.once("dialog", lambda d: d.accept())
    page.click("#reuseTaskBtn")
    assert page.input_value("#taskInput") == "老街改造"
    assert page.input_value("#role-agent-1") == "记录"
    assert page.input_value("#leaderSelect") == "11"
    assert page.is_enabled("#startTaskBtn")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not state["posts"]
