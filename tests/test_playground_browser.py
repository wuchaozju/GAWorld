"""Playground discovery and account isolation in Chromium, without starting a game."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

SITE = Path(__file__).resolve().parents[1] / "site"
HUB = "http://gaworld.test/site/dashboard/games.html"
INSTANT = {"seating", "nightmarket", "trust"}
GAMES = {
    *INSTANT,
    "arena",
    "persuade",
    "disaster",
    "warzone",
    "rumor",
    "duel",
    "referendum",
    "guess",
    "novel",
    "jury",
    "commentary",
    "roommate",
    "whois",
    "timeslip",
    "serial",
}
INTERACTIVE = {"guess", "persuade", "whois"}


@pytest.fixture
def playground():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(f"Chromium unavailable: {str(exc).splitlines()[0]}")
        context = browser.new_context()
        context.set_default_timeout(8_000)
        user = {"id": 11, "nickname": "Player", "role": "member"}
        errors = []
        context.on("page", lambda page: page.on("pageerror", lambda exc: errors.append(str(exc))))

        def serve(route):
            req = route.request
            path = urlsplit(req.url).path
            if req.method != "GET":
                errors.append(f"Unexpected {req.method} {path}")
                return route.abort()
            if path == "/api/auth/me":
                return route.fulfill(json={"mode": "accounts", "user": user})
            if path == "/api/worlds":
                return route.fulfill(json={"mode": "accounts", "current": None})
            asset = (SITE.parent / path.lstrip("/")).resolve()
            if not asset.is_relative_to(SITE) or not asset.is_file():
                return route.abort()
            if asset.suffix == ".html" and asset.stem in GAMES:
                # Exercise browser navigation, but keep the destination's scripts inert.
                return route.fulfill(content_type="text/html", body=f"<title>{asset.stem}</title>")
            return route.fulfill(path=asset)

        context.route("**/*", serve)
        try:
            yield context.new_page(), user
        finally:
            browser.close()
        assert not errors


def open_hub(page):
    with page.expect_response("**/api/auth/me"):
        page.goto(HUB)
    page.wait_for_function("window.getLocale && getLocale() !== null")
    page.locator("#gameSearch").wait_for()


def visible_games(page):
    return page.locator("article[data-game]:visible").evaluate_all("cards => cards.map(c => c.dataset.game)")


def test_catalogue_search_filters_random_choice_and_reset(playground):
    page, _ = playground
    open_hub(page)
    links = page.locator("article[data-game] a.game-open:visible")
    paths = links.evaluate_all("links => links.map(a => a.pathname)")
    assert len(paths) == len(GAMES)
    assert set(paths) == {f"/site/dashboard/{game}.html" for game in GAMES}
    assert all((SITE.parent / path.lstrip("/")).is_file() for path in paths)

    page.locator("button[data-group=instant]").click()
    assert set(visible_games(page)) == INSTANT
    page.locator("[data-game=nightmarket] .game-info").click()
    assert "0 次" in page.locator("#previewCost").inner_text()
    assert page.locator("#gamePreview small").is_hidden()
    page.keyboard.press("Escape")
    page.locator("button[data-group=interactive]").click()
    assert set(visible_games(page)) == INTERACTIVE
    page.locator("#randomGame").click()
    dialog = page.locator("#gamePreview[open]")
    dialog.wait_for()
    assert dialog.locator("small").is_visible()
    previous = None
    for i in range(3):
        if i:
            dialog.locator("#reroll").click()
        game = Path(dialog.locator("#previewOpen").evaluate("a => a.pathname")).stem
        assert game in INTERACTIVE and game != previous
        previous = game
        assert (
            dialog.locator("#previewTitle").inner_text()
            == page.locator(f"[data-game={game}] h2").inner_text()
        )
    page.keyboard.press("Escape")
    search = page.locator("#gameSearch")
    page.keyboard.press("/")
    assert search.evaluate("input => input === document.activeElement")
    search.fill("匿名 群聊")
    assert visible_games(page) == ["whois"]
    search.fill("猜人局")
    assert visible_games(page) == ["guess"]
    page.locator("#randomGame").click()
    assert "猜人局" in dialog.locator("#previewTitle").inner_text()
    assert dialog.locator("#reroll").is_hidden()
    page.keyboard.press("Escape")
    search.fill("陪审团")
    assert visible_games(page) == []
    assert page.locator("#randomGame").is_disabled()
    assert page.locator("#gameEmpty [data-empty=filtered]").is_visible()
    page.locator("#resetGames").click()
    assert search.input_value() == ""
    assert len(visible_games(page)) == len(GAMES)


def test_saved_and_recent_survive_navigation_and_are_private_to_each_account(playground):
    page, user = playground
    open_hub(page)
    page.locator("[data-game=guess] .save-game").click()
    page.locator("#gameSearch").fill("陪审团")
    page.locator("button[data-view=saved]").click()
    assert visible_games(page) == ["guess"]
    page.locator("button[data-view=all]").click()
    page.locator("[data-game=jury] .game-open").click()
    page.wait_for_url("**/jury.html")
    open_hub(page)
    page.locator("[data-game=guess] .game-info").click()
    page.locator("#gamePreview #previewOpen").click()
    page.wait_for_url("**/guess.html")
    open_hub(page)
    page.locator("button[data-view=recent]").click()
    assert visible_games(page) == ["guess", "jury"]

    user["id"] = 12
    # Chromium under automation may bypass bfcache. Dispatch its restore event explicitly.
    with page.expect_response("**/api/auth/me"):
        page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
    for view in ("saved", "recent"):
        page.locator(f"button[data-view={view}]").click()
        assert visible_games(page) == []
    open_hub(page)
    page.locator("button[data-view=saved]").click()
    assert visible_games(page) == []

    user["id"] = 11
    page = page.context.new_page()
    open_hub(page)
    page.locator("button[data-view=recent]").click()
    assert visible_games(page) == ["guess", "jury"]
    page.locator("#clearRecent").click()
    assert not visible_games(page)
    assert page.locator("#gameEmpty [data-empty=recent]").is_visible()
    open_hub(page)
    page.locator("button[data-view=recent]").click()
    assert not visible_games(page)
    page.locator("button[data-view=saved]").click()
    assert visible_games(page) == ["guess"]
    page.locator("[data-game=guess] .save-game").click()
    assert visible_games(page) == []


def test_blocked_storage_keeps_saved_games_for_the_current_page(playground):
    page, _ = playground
    page.add_init_script("""Object.defineProperty(window, "localStorage", {
        get() { throw new DOMException("Storage blocked", "SecurityError"); }
    });""")
    open_hub(page)
    save = page.locator("[data-game=guess] .save-game")
    save.click()
    assert save.get_attribute("aria-pressed") == "true"
    page.locator("button[data-view=saved]").click()
    assert visible_games(page) == ["guess"]
    page.locator("button[data-view=all]").click()
    assert save.get_attribute("aria-pressed") == "true"
    open_hub(page)
    assert save.get_attribute("aria-pressed") == "false"


def test_dark_mobile_catalogue_and_localized_preview_fit_the_viewport(playground):
    page, _ = playground
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    open_hub(page)
    assert page.locator("html").get_attribute("data-theme") == "dark"
    card = page.locator("[data-game=jury]")
    card.locator(".game-info").click()
    dialog = page.locator("#gamePreview[open]")
    dialog.wait_for()
    for language, title in (("en", "Jury"), ("zh-CN", "陪审团")):
        page.evaluate("lang => setLocale(lang)", language)
        assert title in card.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert dialog.is_visible()
        assert title in dialog.locator("#previewTitle").inner_text()
        assert dialog.locator("#previewCost").inner_text() == card.locator(".cost").text_content()
        assert dialog.locator("#previewRules").inner_text() == card.locator(".rules").text_content()
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth && el.offsetWidth <= innerWidth")
    page.keyboard.press("Escape")
    assert card.locator(".game-info").evaluate("button => button === document.activeElement")
