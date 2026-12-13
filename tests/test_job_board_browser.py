"""Use the real page, HTTP handlers and background worker with an offline model."""

import threading
from http.server import ThreadingHTTPServer

import pytest

from gaworld.apps import job_board_api as api
from gaworld.apps.dashboard_server import DashboardHandler
from gaworld.work.job_payouts import payouts_by_agent


@pytest.fixture
def board(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(api.paths, "run_root", lambda: str(tmp_path))
    monkeypatch.setattr(
        api.job_candidates,
        "roster",
        lambda: [
            {"agent_id": 4, "name": "小余", "job": "编辑", "skills": ["文案写作"], "interests": ["市集"]}
        ],
    )
    prompts = []
    replies = iter(
        [
            '{"accept":true,"reason":"我很喜欢逛市集。"}',
            '周六来市集 <img src=x onerror="document.title=123">',
            "周六来市集，欢迎新手！",
        ]
    )

    def model(prompt, **kwargs):
        prompts.append(prompt)
        return next(replies)

    monkeypatch.setattr(api, "call_llm", model)
    monkeypatch.delenv("GAWORLD_DASHBOARD_TOKEN", raising=False)
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        with ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                page = browser.new_page(viewport={"width": 1200, "height": 900})
                page.set_default_timeout(8000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/site/dashboard/job-board.html")
                page.wait_for_selector("#post")
                yield page, prompts, tmp_path
                assert not errors
            finally:
                browser.close()
                server.shutdown()
                worker.join(timeout=5)


def test_post_review_download_revise_and_pay(board):
    page, prompts, root = board
    page.click('[data-example="copy"]')
    page.set_input_files(
        "#file", {"name": "资料.txt", "mimeType": "text/plain", "buffer": "可带书籍".encode()}
    )
    page.wait_for_function("document.getElementById('brief').value.includes('可带书籍')")
    page.click("#publish")
    page.wait_for_selector("#accept")
    assert all("可带书籍" in prompt for prompt in prompts)
    assert page.locator("#detail img").count() == 0
    assert "onerror" in page.inner_text("#detail pre")
    assert "小余" in page.inner_text("#detail")
    assert "我很喜欢逛市集。" in page.inner_text("#detail")
    page.click("#revise")
    assert page.locator("#feedback:invalid").count() == 1
    page.fill("#feedback", "请提到新手")
    page.click("#revise")
    page.get_by_text("历史版本", exact=True).click()
    page.wait_for_selector("#detail .past a")
    assert "请提到新手" in prompts[-1]
    assert "欢迎新手" in page.inner_text("#detail pre")
    with page.expect_download() as output:
        page.locator(".download").first.click()
    download = output.value
    assert download.suggested_filename.endswith("-v2.txt")
    assert download.path().read_text(encoding="utf-8") == "周六来市集，欢迎新手！\n"
    assert not payouts_by_agent(root)
    page.click("#accept")
    page.wait_for_selector("#detail .paid")
    assert list(payouts_by_agent(root)[4].values()) == [120]
    page.reload()
    page.wait_for_selector("#detail .paid")
    assert page.locator("#accept").count() == 0
    page.set_viewport_size({"width": 375, "height": 820})
    page.emulate_media(color_scheme="dark")
    page.evaluate("setLocale('en')")
    page.wait_for_selector("#detail .paid:text('Paid')")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#new")
    page.click('[data-example="table"]')
    assert page.input_value("#format") == "csv"
    assert "signup" in page.input_value("#brief")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
