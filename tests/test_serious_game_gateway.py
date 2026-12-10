"""Transient gateway errors must not cause a second game design to be submitted."""

from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "site/dashboard/serious-game.js"


@pytest.mark.parametrize("submit_status", [202, 502])
def test_design_retries_only_job_reads(submit_status):
    api = pytest.importorskip("playwright.sync_api")
    html = """
    <div id="rwPaneGame"></div><textarea id="sgDesc">scenario</textarea>
    <select id="sgRounds"></select><select id="sgRoles"></select><select id="sgProvider"></select>
    <button id="sgDesign"></button><p id="sgProgress"></p><div id="sgGames"></div><div id="sgSessions"></div>
    <script src="/game.js"></script>
    """
    submits, reads = [], []

    def route(req):
        path = req.request.url.removeprefix("http://game.test")
        if path == "/":
            req.fulfill(body=html, content_type="text/html")
        elif path == "/game.js":
            req.fulfill(path=str(SCRIPT), content_type="text/javascript")
        elif path.endswith("/design"):
            submits.append(path)
            req.fulfill(status=submit_status, json={"job_id": "one"} if submit_status == 202 else {})
        elif "/jobs/" in path:
            reads.append(path)
            if len(reads) == 1:
                req.fulfill(status=502, body="bad gateway")
            else:
                req.fulfill(json={"status": "failed", "error": "final job status"})
        else:
            req.fulfill(json={})

    with api.sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            page = browser.new_page()
            page.route("**/*", route)
            page.goto("http://game.test/")
            page.locator("#sgDesign").click()
            expected = "final job status" if submit_status == 202 else "HTTP 502"
            api.expect(page.locator("#sgProgress")).to_have_text(expected)
            assert len(submits) == 1
            assert reads == (["/api/research/games/jobs/one"] * 2 if submit_status == 202 else [])
        finally:
            browser.close()
