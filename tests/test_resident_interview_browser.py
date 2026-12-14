"""Exercise the console hand-off, Studio identity changes, and a downloaded transcript."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"world": "class-1", "city": "city-a"}
ROSTER = [{"id": 1, "name": "林青"}, {"id": 2, "name": "张宁"}]


def test_console_interview_follow_up_retry_export_and_switch():
    pw = pytest.importorskip("playwright.sync_api")
    posts, pending = [], []
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(7000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def serve(route):
            path = urlsplit(route.request.url).path
            if path == "/api/interview":
                posts.append(route.request.post_data_json)
                if len(posts) == 1:
                    return route.fulfill(json={"returncode": 1, "answers": []})
                if len(posts) == 4:
                    pending.append(route)
                    return None
                return route.fulfill(json={"returncode": 0, "answers": [{"answer": f"回答 {len(posts)}"}]})
            if path.startswith("/api/"):
                data = {}
                if path == "/api/worlds":
                    data = {"mode": "accounts", "current": {"id": SCOPE["world"]}, "worlds": []}
                elif path == "/api/resident-projects":
                    data = {"jobs": []}
                elif path == "/api/agents":
                    data = {"agents": ROSTER, "scope": SCOPE}
                elif path == "/api/city/catalogue":
                    data = {"cities": [{"slug": "city-a", "name": "A"}], "selected": "city-a"}
                elif path.endswith("/detail") and path.startswith("/api/agents/"):
                    data = {"identity": ROSTER[int(path.split("/")[3]) - 1], "state": {}}
                return route.fulfill(json=data)
            path = {"/console": "/site/console/index.html", "/dashboard": "/site/dashboard/index.html"}.get(
                path, path
            )
            file = ROOT / path.lstrip("/")
            return route.fulfill(path=file) if file.is_file() else route.fulfill(status=404)

        page.route("**/*", serve)
        page.goto("http://studio.test/console#dashboard")
        dashboard = page.frame_locator('iframe[title="dashboard"]')
        dashboard.locator("#agentSelect").select_option("2")
        dashboard.locator("#interviewBtn").click()
        studio = page.frame_locator('iframe[title="studio"]')
        dialog = studio.locator("#depthDialog")
        pw.expect(dialog).to_be_visible()
        pw.expect(dialog.locator("h2")).to_contain_text("张宁")
        pw.expect(studio.locator("#agentSelect")).to_have_value("2")

        pw.expect(dialog.locator("#depthQuestion")).to_be_focused()
        pw.expect(dialog.locator("#depthOutline")).to_be_hidden()
        dialog.locator('[data-panel="backgroundOpen"] summary').click()
        dialog.locator("#depthBackground").fill("通勤")
        dialog.get_by_text("按提纲提问", exact=True).click()
        next_question = dialog.get_by_role("button", name="发送这道题")
        pw.expect(next_question).to_be_disabled()
        dialog.locator("#depthOutline").fill("昨天怎么回家？\n用了多久？")
        pw.expect(dialog.locator("#depthPreview")).to_contain_text("昨天怎么回家？")
        next_question.click()
        pw.expect(dialog.locator('[role="status"]')).to_contain_text("未收到有效回答")
        pw.expect(dialog.locator("#depthOutline")).to_have_value("昨天怎么回家？\n用了多久？")
        next_question.click()
        pw.expect(dialog.locator("#depthOutline")).to_have_value("用了多久？")
        pw.expect(dialog.locator("#depthPreview")).to_contain_text("用了多久？")
        dialog.locator('[data-ref="0"]').click()
        pw.expect(dialog.get_by_role("textbox", name="追问第 1 条回答")).to_be_focused()
        dialog.locator("#depthQuestion").fill("为什么？")
        dialog.locator('[data-act="ask"]').click()
        pw.expect(dialog.locator("li")).to_have_count(2)
        assert posts[2]["scope"] == SCOPE
        assert posts[2]["agent_id"] == 2
        assert posts[2]["history"][0]["answer"] == posts[2]["follow_up"]["answer"] == "回答 2"

        with page.expect_download() as downloaded:
            dialog.locator('[data-act="export"]').click()
        transcript = downloaded.value.path().read_text()
        assert all(
            t in transcript for t in ["张宁", "通勤", "昨天怎么回家？", "回答 2", "为什么？", "回答 3"]
        )
        next_question.click()
        pw.expect(next_question).to_be_disabled()
        dialog.get_by_role("button", name="关闭", exact=True).click()
        studio.locator("#agentSelect").select_option("1")
        studio.locator("#openDepthInterview").click()
        pw.expect(dialog.locator("h2")).to_contain_text("林青")
        pw.expect(dialog.locator("li")).to_have_count(0)
        pending[0].fulfill(json={"returncode": 0, "answers": [{"answer": "二十分钟"}]})
        pw.expect(dialog.locator("li")).to_have_count(0)
        dialog.get_by_role("button", name="关闭", exact=True).click()
        studio.locator("#agentSelect").select_option("2")
        studio.locator("#openDepthInterview").click()
        pw.expect(dialog.locator("li").last).to_contain_text("二十分钟")
        dialog.get_by_role("button", name="关闭", exact=True).click()
        studio.get_by_role("button", name="分配任务").click()
        project = studio.locator("dialog.resident-project")
        project.locator('[name="brief"]').fill("保留任务草稿")
        pw.expect(project.get_by_role("button", name="关闭")).to_be_visible()
        page.evaluate("setLocale('en')")
        pw.expect(project.get_by_role("heading", level=2)).to_contain_text("Assign a task to 张宁")
        pw.expect(project.locator('[name="brief"]')).to_have_value("保留任务草稿")
        project.get_by_role("button", name="Close", exact=True).click()
        pw.expect(studio.get_by_role("button", name="Assign task")).to_be_focused()
        studio.get_by_role("button", name="Interview resident").click()
        pw.expect(dialog.get_by_role("button", name="Send question", exact=True)).to_be_visible()
        dialog.get_by_role("button", name="Close").click()
        page.goto("http://studio.test/site/terminal/studio.html")
        page.get_by_role("button", name="Assign task").click()
        page.locator("dialog.resident-project").get_by_role("button", name="Close").click()
        assert not errors
        browser.close()
