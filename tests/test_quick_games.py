"""Instant games run locally. Only the city picker needs a resident API."""

import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

SITE = Path(__file__).resolve().parents[1] / "site"
BASE = "http://gaworld.test/site/dashboard"
INSTANT = ["seating", "nightmarket", "trust"]


@pytest.mark.parametrize("game", INSTANT)
def test_game_rules(game):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    result = subprocess.run(
        [node, "--test", str(SITE / "dashboard" / f"{game}.test.js")],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture
def instant():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(f"Chromium unavailable: {str(exc).splitlines()[0]}")
        context = browser.new_context()
        context.set_default_timeout(5_000)
        errors = []
        draws = []
        context.on("page", lambda page: page.on("pageerror", lambda exc: errors.append(str(exc))))

        def serve(route):
            req = route.request
            url = urlsplit(req.url)
            if req.method == "GET" and url.hostname == "gaworld.test":
                if url.path == "/api/worlds":
                    return route.fulfill(json={"mode": "single"})
                if url.path == "/api/city/catalogue":
                    cities = [
                        {"slug": "", "display_name": "默认世界"},
                        {"slug": "a&b", "name": "小城"},
                        {"slug": "error", "name": "加载失败"},
                    ]
                    return route.fulfill(json={"cities": cities})
                if url.path == "/api/games/agents":
                    city = parse_qs(url.query, keep_blank_values=True)["city"][0]
                    draws.append(city)
                    if city == "error":
                        return route.fulfill(status=500, json={})
                    n = 8 if city == "" else 3
                    roster = [{"id": i, "name": "<b>同名</b>"} for i in range(1, n + 1)]
                    return route.fulfill(json={"agents": roster + roster})
                asset = (SITE.parent / url.path.lstrip("/")).resolve()
                if asset.is_relative_to(SITE) and asset.is_file():
                    return route.fulfill(path=asset)
                if url.path.startswith("/site/"):
                    return route.abort()
            errors.append(f"Unexpected request {req.method} {req.url}")
            return route.abort()

        context.route("**/*", serve)
        try:
            yield context.new_page(), draws
        finally:
            browser.close()
        assert not errors


def open_game(page, game):
    page.goto(f"{BASE}/{game}.html")
    page.wait_for_function("window.getLocale && getLocale() !== null")
    page.locator("#gameBoard > *").first.wait_for()


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def recap(page, game):
    with page.expect_download() as event:
        page.locator("#gameExportBtn").click()
    downloaded = event.value
    assert downloaded.suggested_filename.startswith(game + "-")
    text = downloaded.path().read_text(encoding="utf-8-sig")
    assert text.startswith("# " + page.locator("h1").inner_text())
    return text


@pytest.mark.parametrize("game", INSTANT)
def test_same_setup_link_and_privacy_in_english_dark_mode(instant, game):
    page, draws = instant
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 320, "height": 740})
    page.add_init_script("localStorage.setItem('gaworld-lang', 'en')")
    page.goto(f"{BASE}/{game}.html?private=not-for-sharing#password")
    page.wait_for_function("window.getLocale && getLocale() === 'en'")
    assert page.locator("html").get_attribute("data-theme") == "dark"
    start = page.locator("#gameBoard").inner_text()
    assert start and not re.search(r"\b(?:trust|nightmarket|seating)\.\w+|\{\w+\}", start)
    page.locator("#quickRules").click()
    assert len(page.locator("#quickMessage").inner_text()) > 50
    page.keyboard.press("Escape")
    page.locator("#quickShare").click()
    link = page.locator("#quickLink").input_value()
    assert re.fullmatch(re.escape(f"{BASE}/{game}.html") + r"\?challenge=[0-9a-f]{8}", link)
    page.locator("#quickOk").click()
    assert page.locator("#quickLink").evaluate("el => el.selectionEnd - el.selectionStart") == len(link)
    fits(page)
    page.goto(link)
    page.wait_for_function("window.getLocale && getLocale() === 'en'")
    assert page.locator("#gameBoard").inner_text() == start
    fits(page)
    page.locator("#quickNew").click()
    assert page.url == f"{BASE}/{game}.html"
    assert not draws


def test_catalogue_outage_does_not_block_play_or_clear_progress(instant):
    page, draws = instant
    page.route("**/api/city/catalogue", lambda route: route.fulfill(status=503), times=1)
    open_game(page, "trust")
    page.locator("#quickUnavailable").wait_for()
    page.locator("#trustCommit").click()
    before = page.locator("#gameBoard").inner_text()
    page.locator("#quickUnavailable button").click()
    page.wait_for_function("document.querySelector('#quickCity').options.length > 1")
    assert page.locator("#gameBoard").inner_text() == before
    assert page.locator("#quickUnavailable").is_hidden()
    assert not draws


def test_switch_city_failure_cancel_and_untrusted_names(instant):
    page, draws = instant
    open_game(page, "seating")
    page.locator("#seatingHint").click()
    board = page.locator("#gameBoard")
    before = board.inner_text()
    city = page.locator("#quickCity")
    city.select_option("a&b")
    page.locator("#quickCancel").click()
    assert city.input_value() == "@demo"
    assert not draws
    for slug, notice in [("a&b", "只有 3 位"), ("error", "未能载入居民")]:
        city.select_option(slug)
        page.locator("#quickOk").click()
        page.locator("#quickStatus", has_text=notice).wait_for()
        assert city.input_value() == "@demo"
        assert board.inner_text() == before
    city.select_option("")
    page.locator("#quickOk").click()
    page.locator("#gameBoard .seat-label bdi", has_text="同名").first.wait_for()
    assert city.input_value() == ""
    assert draws == ["a&b", "error", ""]
    names = board.locator(".seat-label bdi").all_text_contents()
    assert len(set(names)) == 6 and all("<b>同名</b> #" in name for name in names)
    assert not board.locator(".seat-label bdi b").count()
    assert page.locator("#quickShare").is_hidden()
    assert "同名" not in page.evaluate("JSON.stringify(localStorage)")
    assert "    默认世界" in recap(page, "seating")
    city.select_option("@demo")
    assert page.locator("#quickShare").is_visible()


def test_seating_undo_hint_win_and_replay(instant):
    page, _ = instant
    open_game(page, "seating")
    board = page.locator("#gameBoard")
    initial = board.inner_text()
    for i in (0, 1):
        board.locator(f"[data-seat='{i}']").press("Enter")
    board.locator("#seatingUndo").click()
    assert board.inner_text() == initial
    for _ in range(3):
        board.locator("#seatingHint").click()
        hints = board.locator("[data-seat].is-hint")
        assert hints.count() == 2
        hints.nth(0).click()
        hints.nth(1).click()
    assert "70" in board.locator("#seatingWon").inner_text()
    assert board.locator(".is-met").count() == 5
    assert "得分 70" in recap(page, "seating")
    page.locator("#quickRetry").click()
    assert board.inner_text() == initial


def test_night_market_five_nights_and_new_game(instant):
    page, _ = instant
    page.set_viewport_size({"width": 390, "height": 844})
    open_game(page, "nightmarket")
    assert page.locator("#gameExportBtn").is_hidden()
    for night in range(5):
        budgets = page.locator(".nm-queue li b").all_inner_texts()
        price = min(int(re.search(r"¥(\d+)", text)[1]) for text in budgets)
        for control, value in [("#marketStock", len(budgets)), ("#marketPrice", price)]:
            slider = page.locator(control)
            slider.press("Home")
            for _ in range(value - int(slider.get_attribute("min"))):
                slider.press("ArrowRight")
        predicted = page.locator("#marketNet").inner_text()
        page.locator("#marketOpen").click()
        assert page.locator(".nm-ledger > div").count() == night + 1
        assert page.locator(".nm-total b").inner_text() == predicted
        if night < 4:
            page.locator("#marketNext").click()
    assert "达标" in page.locator("#marketFinal").inner_text()
    assert "第 5 晚" in recap(page, "nightmarket")
    fits(page)
    page.locator("#marketReplay").click()
    assert page.locator("#marketOpen").is_visible()
    assert page.locator("#gameExportBtn").is_hidden()


def test_trust_six_rounds_translation_and_progress_guard(instant):
    page, _ = instant
    open_game(page, "trust")
    board = page.locator("#gameBoard")
    initial = board.inner_text()
    for i in range(6):
        if i % 2 == 0:
            page.locator("#trustAmount").press("End")
        page.locator("#trustCommit").click()
        assert page.locator("#trustLedger tbody tr").count() == i + 1
        if i == 0:
            page.locator("#quickNew").click()
            page.keyboard.press("Escape")
            page.evaluate("setLocale('en')")
            assert "Partnership ledger" in board.inner_text()
        if i < 5:
            page.locator("#trustNext").click()
    assert page.locator("#trustAgain").is_visible()
    assert "6." in recap(page, "trust")
    page.evaluate("setLocale('zh-CN')")
    page.locator("#quickRetry").click()
    assert board.inner_text() == initial
    page.locator("#trustCommit").click()
    page.locator("#quickRetry").click()
    page.locator("#quickOk").click()
    assert board.inner_text() == initial
