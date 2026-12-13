"""Exercise the dashboard reader with the repository's own Markdown, without a running world."""

from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
URL = "http://gaworld.test/site/dashboard/docs.html"


@pytest.fixture
def reader():
    playwright = pytest.importorskip("playwright.sync_api")
    errors = []
    fetched = []

    def serve(route):
        path = unquote(urlsplit(route.request.url).path)
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path.endswith(".md"):
            fetched.append(path)
        file = (ROOT / path.lstrip("/")).resolve()
        if (
            file.is_relative_to(ROOT)
            and file.is_file()
            and (
                path.startswith(("/site/", "/docs/"))
                or path in {"/README.zh-CN.md", "/AGENTS.md", "/CHANGELOG.md"}
            )
        ):
            return route.fulfill(path=file)
        return route.abort()

    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as error:
            pytest.skip(f"Chromium unavailable: {error}")
        page = browser.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", serve)
        page.add_init_script("""
            Object.defineProperty(navigator, "clipboard", {
                value: { writeText: async text => { window.copied = text; } }
            });
        """)
        try:
            yield page, fetched
            assert not errors
        finally:
            browser.close()


def test_home_editions_and_shared_links(reader):
    page, fetched = reader
    page.goto(URL)
    page.wait_for_selector("#docGuides a")
    assert not fetched
    assert page.locator('#docSide a[href="#school-system"]').count() == 1
    assert page.locator('#docSide a[href="#school-system-en"]').count() == 0
    page.click("#docStart")
    page.wait_for_selector(".doc-body h1")
    assert "完整教程" in page.inner_text(".doc-body h1")
    assert fetched == ["/docs/guides/TUTORIAL.md"]
    page.locator(".doc-copy-code").first.click()
    assert "--no-llm" in page.evaluate("window.copied")
    page.locator(".doc-body h2 .doc-copy-section").first.click()
    link = page.evaluate("window.copied")
    assert unquote(link).endswith("#tutorial/先试跑一天")
    page.goto(link)
    page.wait_for_selector('#docToc [aria-current="location"]')
    assert page.inner_text("#docToc [aria-current]") == "先试跑一天"
    page.click("#docLang")
    page.wait_for_selector('.doc-body[lang="en"]')
    assert page.url.endswith("#tutorial-en")
    page.click(".doc-twin")
    page.wait_for_selector('.doc-body[lang="zh-CN"]')
    assert page.url.endswith("#tutorial")
    page.click(".doc-brand")
    page.click('#docReference a[href*="17-command"]')
    page.wait_for_selector('#docToc [aria-current="location"]')
    assert "Command Quick Reference" in page.inner_text("#docToc [aria-current]")
    page.reload()
    page.wait_for_selector('#docToc [aria-current="location"]')
    assert "Command Quick Reference" in page.inner_text("#docToc [aria-current]")


@pytest.mark.parametrize(("width", "theme"), [(320, "dark"), (390, "light"), (980, "dark")])
def test_responsive_reading_and_drawers(reader, width, theme):
    page, _ = reader
    page.set_viewport_size({"width": width, "height": 780})
    page.emulate_media(color_scheme=theme)
    page.goto(URL)
    page.wait_for_selector("#docStart")
    assert page.get_attribute("html", "data-theme") == theme
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click('#docGuides a[href="#city"]')
    page.wait_for_selector(".doc-body h1")
    assert page.locator(".doc-body h1").bounding_box()["y"] < 200
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#docOutline")
    page.click('#docToc [href="#city/4-切换当前城市"]')
    page.wait_for_selector("#docShade", state="hidden")
    y = page.locator('[id="4-切换当前城市"]').bounding_box()["y"]
    assert page.locator(".doc-bar").bounding_box()["height"] <= y < 120
    if width < 960:
        page.click("#docMenu")
        page.keyboard.press("Escape")
        assert not page.is_visible("#docSide")
        page.click("#docMenu")
    page.click('#docSide a[href="#home"]')
    page.wait_for_selector("#docHome")
    assert not page.is_visible("#docShade")


def test_search_body_code_keyboard_and_reset(reader):
    page, fetched = reader
    page.goto(URL)
    page.wait_for_selector("#docStart")
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.id") == "docSearch"
    page.fill("#docSearch", "50 --no-llm")
    page.wait_for_selector('#docResults a[href="#tutorial"]')
    page.wait_for_function("document.getElementById('docSearchHint').innerText.includes('找到')")
    assert len(fetched) == len(set(fetched))
    page.click('#docResults a[href="#tutorial"]')
    page.wait_for_selector("mark.is-current")
    assert page.is_visible("#docMatches")
    assert not page.is_visible("#docPopup")
    first = page.inner_text("#docPosition")
    page.click("#docNext")
    assert page.inner_text("#docPosition") != first
    page.click("#docPrev")
    assert page.inner_text("#docPosition") == first
    page.fill("#docSearch", "--no-llm")
    page.click('#docResults a[href="#tutorial"]')
    page.wait_for_selector("p code mark.is-current")
    page.click("#docNext")
    page.wait_for_selector("pre code mark.is-current")
    page.locator(".doc-copy-code").first.click()
    assert page.evaluate("window.copied") == "python -m gaworld.group --size 50 --days 1 --no-llm"
    page.keyboard.press("Escape")
    assert page.locator(".doc-body mark").count() == 0
    page.fill("#docSearch", "impossible-query-nothing-matches")
    assert "没有找到" in page.inner_text("#docSearchHint")
    page.fill("#docSearch", "城市教程")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_selector('#docSide [href="#city"][aria-current]')
    page.wait_for_selector(".doc-body h1")
    assert "城市" in page.inner_text(".doc-body h1")


def test_index_links_unlisted_markdown_and_retry(reader):
    page, fetched = reader
    page.route("**/docs/README.md", lambda route: route.fulfill(status=503), times=1)
    page.goto(URL + "#docs-index")
    page.wait_for_selector("#docRetry")
    assert "503" in page.inner_text("#docArticle")
    page.click("#docRetry")
    page.click('.doc-body a[href*="IMPLICIT_LEARNING.md"]')
    page.wait_for_selector('.doc-source[href="/docs/research/IMPLICIT_LEARNING.md"]')
    assert "#file=" in page.url
    page.reload()
    page.wait_for_selector(".doc-body h1")
    assert fetched[-1] == "/docs/research/IMPLICIT_LEARNING.md"
    page.goto(URL + "#file=..%2FAGENTS.md")
    page.wait_for_selector("#docHome")
    assert "/AGENTS.md" not in fetched


def test_links_outside_static_roots_open_in_repository(reader):
    page, _ = reader
    repo = "https://github.com/wuchaozju/GAWorld/"
    page.goto(URL + "#docs-index")
    page.wait_for_selector(f'.doc-body a[href="{repo}tree/Dev/textbook"]')
    page.wait_for_selector(f'.doc-body a[href="{repo}blob/Dev/textbook/README.md"]')
    page.goto(URL + "#api-reference")
    link = page.locator(f'.doc-body a[href="{repo}blob/Dev/benchmark/GAWORLD_BENCH_DESIGN.md"]').first
    assert link.get_attribute("target") == "_blank"
    assert link.get_attribute("rel") == "noopener"


def test_late_response_does_not_replace_newer_document(reader):
    page, _ = reader
    pending = []
    page.route("**/docs/guides/CITY_TUTORIAL.md", lambda route: pending.append(route))
    page.goto(URL)
    with page.expect_request("**/docs/guides/CITY_TUTORIAL.md"):
        page.click('#docGuides a[href="#city"]')
    page.click('#docSide a[href="#tutorial"]')
    page.wait_for_selector(".doc-body h1")
    with page.expect_response("**/docs/guides/CITY_TUTORIAL.md"):
        pending[0].fulfill(body="# delayed")
    assert "完整教程" in page.inner_text(".doc-body h1")


@pytest.mark.parametrize(("width", "theme"), [(360, "dark"), (1440, "light")])
def test_public_manual_suggestions_full_text_and_quickstart(reader, width, theme):
    page, _ = reader
    page.set_viewport_size({"width": width, "height": 880})
    page.emulate_media(color_scheme=theme, reduced_motion="reduce")
    manual = "http://gaworld.test/site/home/docs/"
    page.goto(manual + "index.html")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator(".guide-cover img").evaluate("image => image.naturalWidth > 0")
    assert page.locator(".guide-routes a").count() == 4
    assert page.locator(".intro-video video").count() == 1
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.id") == "guide-query"
    page.fill("#guide-query", "建城")
    assert page.locator(".guide-finder nav a").first.get_attribute("href") == "cities.html"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_url(manual + "cities.html")
    page.goto(manual + "index.html")
    page.fill("#guide-query", "压力")
    page.keyboard.press("Enter")
    page.wait_for_selector("#search-results a[href*='results.html']")
    page.goto(manual + "index.html")
    page.click(".guide-cover a[href='quickstart.html']")
    page.wait_for_selector("article .highlight")
    assert "--no-llm" in page.inner_text("article")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [320, 1280])
def test_terminal_guide_links_to_reader(reader, width):
    page, _ = reader
    page.set_viewport_size({"width": width, "height": 800})
    page.emulate_media(reduced_motion="reduce")
    page.goto("http://gaworld.test/site/terminal/docs.html")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator('.toc a[href^="#"]').evaluate_all(
        "links => links.length === 9 && links.every(link => document.querySelector(link.hash))"
    )
    page.click('.toc a[href="#first-run"]')
    assert page.locator("#first-run").bounding_box()["y"] >= page.locator(".topbar").bounding_box()["height"]
    page.click('.prose a[href*="#tutorial/16-"]')
    target = page.locator('[id="16-常见问题"]')
    assert page.locator(".doc-bar").bounding_box()["height"] <= target.bounding_box()["y"] < 120
    if width < 1150:
        page.click("#docOutline")
    page.wait_for_selector('#docToc [aria-current="location"]')
    assert "常见问题" in page.inner_text("#docToc [aria-current]")


def test_public_manual_assets_match_their_sources():
    manual = ROOT / "site/home/docs"
    source = ROOT / "site/documentation"
    for asset in ["_static/gaworld.css", "_static/navigation.js"]:
        assert (manual / asset).read_bytes() == (source / asset).read_bytes()
    for name in ["index", "installation", "quickstart"]:
        assert (manual / "_sources" / f"{name}.md.txt").read_text(encoding="utf-8") == (
            source / f"{name}.md"
        ).read_text(encoding="utf-8")
    assert (manual / "_images/docs-city.svg").read_bytes() == (
        ROOT / "site/dashboard/docs-city.svg"
    ).read_bytes()
