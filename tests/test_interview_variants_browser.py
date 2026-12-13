"""The public preview can be inspected and exported one resident at a time offline."""

import json
from pathlib import Path

import pytest

from gaworld.interview.variants import run_variants

ROOT = Path(__file__).resolve().parents[1]


def test_preview_round_trip_offline(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    out = tmp_path / "preview"
    run_variants(ROOT / "examples/interview_variants/spec.json", out)
    preview = out / "results.json"
    original = json.loads(preview.read_text("utf-8"))
    assert len(original["contexts"]) == 4
    assert sum(len(c["answers"]) for c in original["contexts"]) == 16
    errors = []
    requests = []
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(offline=True)
            page.set_default_timeout(5000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("request", lambda request: requests.append(request.url))
            page.goto((ROOT / "site/dashboard/variants.html").as_uri())
            assert page.evaluate("typeof window.GAWorldTheme?.set") == "function"
            page.emulate_media(color_scheme="dark")
            page.locator("html[data-theme=dark]").wait_for(state="attached")
            page.emulate_media(color_scheme="light")
            page.locator("html[data-theme=light]").wait_for(state="attached")
            assert page.evaluate(
                "document.styleSheets[document.styleSheets.length - 1].href.endsWith('/city-lab.css')"
            )
            assert page.locator(".gaworld-logo").evaluate("img => img.naturalWidth > 0")
            page.set_input_files("#file", preview)
            page.wait_for_selector("#study")
            assert "Preview only" in page.inner_text("#answers")
            page.select_option("#resident", "2")
            page.click("#branch-announcement")
            page.click("#round-2")
            assert page.inner_text("#branch-title") == "announcement"
            assert page.get_attribute("#round-2", "aria-pressed") == "true"
            with page.expect_download() as download:
                page.click("#export")
            exported = tmp_path / "resident.json"
            download.value.save_as(exported)
            subset = json.loads(exported.read_text("utf-8"))
            assert subset["contexts"] == [c for c in original["contexts"] if c["resident"] == 2]
            assert len(subset["contexts"]) == 2
            page.set_input_files("#file", exported)
            playwright.expect(page.locator("#resident option")).to_have_count(1)
            assert page.input_value("#resident") == "2"
            assert not errors
            assert all(url.startswith("file:") for url in requests)
        finally:
            browser.close()
