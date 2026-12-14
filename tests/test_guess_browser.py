"""Play the guess game in a browser against its real handlers and a stub model."""

from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from gaworld.apps import guess_api

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def game(monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    model = Mock(side_effect=['{"choice":"A","why":"近一点"}', '{"choice":"B"}', '{"choice":"B"}'])
    monkeypatch.setattr(guess_api, "_ROUNDS", {})
    monkeypatch.setattr(guess_api, "_default_choice_llm", model)
    monkeypatch.setattr(
        "gaworld.interview.roster.load_population",
        lambda city: [{"id": 1, "name": "居民", "age": 25, "job": "园丁", "gender": "", "residence": city}],
    )
    monkeypatch.setattr("gaworld.interview.roster.profile_block", lambda *_: "**档案** " + "x" * 500)
    deals = []
    errors = []

    def serve(route):
        path = urlsplit(route.request.url).path
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path == "/api/city/catalogue":
            return route.fulfill(json={"selected": "city", "cities": [{"slug": "city"}, {"slug": "town"}]})
        if path.startswith("/api/games/guess/"):
            if route.request.method == "POST":
                payload = route.request.post_data_json
                if path.endswith("/deal"):
                    deals.append(payload)
                data, status = guess_api.handle_post(path, payload)
            else:
                data, status = guess_api.handle_get(path)
            return route.fulfill(status=status, json=data)
        file = (ROOT / path.lstrip("/")).resolve()
        if file.is_relative_to(ROOT / "site") and file.is_file():
            return route.fulfill(path=file)
        return route.abort()

    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", serve)
        try:
            yield page, deals, model
            assert not errors
        finally:
            browser.close()


@pytest.mark.parametrize(("width", "theme"), [(360, "dark"), (1200, "light")])
def test_deal_filter_guess_repeat_and_change_city(game, width, theme):
    page, deals, model = game
    page.set_viewport_size({"width": width, "height": 850})
    page.emulate_media(color_scheme=theme)
    page.goto("http://gaworld.test/site/dashboard/guess.html")
    page.wait_for_selector("#gTopic:enabled")
    assert page.locator("#gTopic option").count() == len(guess_api.DILEMMA_BANK) + 1
    assert deals == [{"city": "city"}]
    page.select_option("#gTopic", "job")
    page.wait_for_selector(".guess-option:enabled")
    assert deals[-1] == {"city": "city", "dilemma_id": "job"}
    assert page.inner_text("#gDilemma") == guess_api.dilemma_by_id("job")["text"]
    model.assert_not_called()

    page.click(".guess-option[data-key=A]")
    page.wait_for_selector("#gReveal.is-hit")
    assert page.is_visible("#gameExportBtn")
    assert not page.is_visible("#gNextBtn")
    page.click("#gAgainBtn")
    page.click("#gAgainBtn")
    page.wait_for_selector("#gAgainBtn:disabled:not(.is-busy)")
    assert "A / B / B" in page.inner_text("#gReveal")
    assert model.call_count == 3
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.click("#gSameBtn")
    page.wait_for_selector(".guess-option:enabled")
    assert deals[-1] == {"city": "city", "dilemma_id": "job"}
    assert not page.is_visible("#gameExportBtn")
    page.select_option("#gTopic", "")
    page.wait_for_selector(".guess-option:enabled")
    assert deals[-1] == {"city": "city"}

    pending = []
    page.route("**/api/games/guess/deal", lambda route: pending.append(route), times=1)
    with page.expect_request("**/api/games/guess/deal"):
        page.select_option("#gCity", "town")
    assert page.is_disabled("#gCity") and page.is_disabled("#gTopic") and page.is_disabled("#gDealBtn")
    assert not page.is_visible("#gFile")
    pending[0].fulfill(status=503, json={"error": "Unavailable"})
    page.wait_for_selector("#gStatus.is-error")
    assert not page.is_visible(".guess-option")
    page.click("#gDealBtn")
    page.wait_for_selector(".guess-option:enabled")
    assert "town" in page.inner_text("#gFile")
    assert deals[-1] == {"city": "town"}
    assert model.call_count == 3


def test_terminal_random_game_without_topic_picker(game):
    page, deals, model = game
    page.goto("http://gaworld.test/site/terminal/guess.html")
    page.click(".guess-option[data-key=A]")
    page.click("#gNextBtn")
    page.wait_for_selector(".guess-option:enabled")
    assert deals == [{"city": "city"}] * 2
    assert model.call_count == 1


def test_random_redraw_and_failed_answer_preserve_the_selected_topic(game):
    page, deals, model = game
    page.goto("http://gaworld.test/site/dashboard/guess.html")
    page.wait_for_selector(".guess-option:enabled")
    prompt = page.inner_text("#gDilemma")
    topic = next(row["id"] for row in guess_api.DILEMMA_BANK if row["text"] == prompt)
    page.route(
        "**/api/games/guess/answer",
        lambda route: route.fulfill(status=503, json={"error": "Try again"}),
        times=1,
    )
    page.click(".guess-option[data-key=A]")
    page.wait_for_selector("#gStatus.is-error")
    assert page.is_enabled(".guess-option[data-key=A]")
    assert not page.is_visible("#gReveal")
    model.assert_not_called()
    page.click(".guess-option[data-key=A]")
    page.wait_for_selector("#gSameBtn:enabled")
    page.evaluate("setLocale('en')")
    assert page.inner_text("#gStatus") == "Correct"
    assert page.is_visible("#gNextBtn")
    page.click("#gSameBtn")
    page.wait_for_selector(".guess-option:enabled")
    assert deals[-1] == {"city": "city", "dilemma_id": topic}
    assert page.inner_text("#gDilemma") == prompt
    assert page.input_value("#gTopic") == ""
    assert model.call_count == 1
