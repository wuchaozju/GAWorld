"""Exercise the pixel apartment and its real session handlers with a local model double."""

import json
import random
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from gaworld.apps import roommate_api as api

ROOT = Path(__file__).resolve().parents[1]
URL = "http://gaworld.test/site/dashboard/roommate.html"


@pytest.fixture
def apartment(monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    people = [{"id": i, "name": f"居民{i}", "age": i + 24, "job": f"职业{i}"} for i in range(1, 9)]
    model = Mock(
        return_value=json.dumps(
            {
                "lines": [
                    {"who": "a", "text": "先看这一集吗？"},
                    {"who": "b", "text": "好呀！"},
                    {"who": "a", "text": "我去泡茶。"},
                ],
                "thought_a": "把音量调低点。",
                "rel_deltas": {"trust": 3},
            },
            ensure_ascii=False,
        )
    )
    monkeypatch.setattr(api, "_SESSIONS", {})
    monkeypatch.setattr(api, "_default_reaction_llm", model)
    monkeypatch.setattr(api, "load_persona", lambda city, aid: people[aid - 1])
    monkeypatch.setattr(api, "_interaction_probability", lambda *_: 1)
    requests = []
    errors = []

    def serve(route):
        req = route.request
        path = urlsplit(req.url).path
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path == "/api/city/catalogue":
            return route.fulfill(
                json={"selected": "", "cities": [{"slug": "", "name": "默认"}, {"slug": "x"}]}
            )
        if path == "/api/population/schema":
            return route.fulfill(json={})
        if path == "/api/games/agents":
            roster = people[:3] if parse_qs(urlsplit(req.url).query).get("city") else people
            return route.fulfill(json={"agents": roster})
        if path.startswith("/api/games/roommate/"):
            if req.method == "POST":
                body = req.post_data_json
                requests.append((path.rsplit("/", 1)[-1], body))
                data, status = api.handle_post(path, body)
                if path.endswith("/start") and status == 200:
                    api._SESSIONS[data["id"]]._rng = random.Random(1)
            else:
                data, status = api.handle_get(path)
            return route.fulfill(json=data, status=status)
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
        page.set_default_timeout(7000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.route("**/*", serve)
        try:
            yield page, requests, model
        finally:
            browser.close()
        assert not errors


def open_setup(page):
    page.goto(URL)
    page.locator("#rHour:enabled").wait_for()
    page.wait_for_function("window.getLocale && getLocale() !== null")
    page.locator("#rAgents input").first.wait_for()


def move_in(page):
    page.uncheck("#rAuto")
    page.click("#rStartBtn")
    page.locator("#rResumeCtrl").wait_for()


def test_picker_time_limits_end_review_and_reuse(apartment):
    page, requests, model = apartment
    open_setup(page)
    assert page.is_disabled("#rStartBtn")
    assert page.locator("#rHour option").count() == 24
    page.locator("[data-scene=dinner]").click()
    assert page.input_value("#rHour") == "18"
    assert "谁掌勺" in page.input_value("#rVibe")
    page.fill("#rFilter", "职业1")
    page.check("#rAgents input")
    page.fill("#rFilter", "")
    for i in range(2, 7):
        page.check(f"#rAgents [value='{i}']")
    assert page.is_disabled("#rAgents [value='7']")
    page.fill("#rFilter", "职业7")
    page.click("#rChosen [data-remove='1']")
    assert page.is_enabled("#rAgents [value='7']")
    page.click("#rAdvanced summary")
    page.click("#rReset")
    page.select_option("#rCity", "x")
    page.wait_for_function("document.querySelectorAll('#rAgents input').length === 3")
    assert page.inner_text("#rPicked") == "0"
    page.click("#rPickRandom")
    page.select_option("#rHour", "23")
    page.fill("#rTick", "17")
    page.fill("#rHours", "1")
    move_in(page)
    assert requests[0][1]["city"] == "x"
    assert page.inner_text("#rClock") == "23:00"
    assert "+60" in page.inner_text("#rTick6Btn")
    page.click("#rTick6Btn")
    page.locator("#rAgain").wait_for()
    assert "00:00" in page.inner_text("#rClock")
    assert "60 分钟" in page.inner_text("#rSummary")
    assert page.is_hidden("#rResumeCtrl")
    assert page.is_disabled("#rGroupBtn")
    page.click("#rBack")
    page.click("#rResumeBtn")
    page.locator("#rSessions [data-session]").wait_for()
    assert "创建" in page.inner_text("#rSessions")
    page.click("#rSessions [data-session]")
    page.locator("#rAgain").wait_for()
    assert page.is_hidden("#rEndBtn")
    page.click("#rAgain")
    page.wait_for_function("document.querySelector('#rPicked').innerText === '3'")
    assert page.input_value("#rHour") == "23"
    assert page.input_value("#rTick") == "17"
    assert [name for name, _ in requests] == ["start", "tick"]
    model.assert_not_called()


def test_group_directives_pending_chat_replay_and_diary(apartment):
    page, requests, model = apartment
    open_setup(page)
    page.check("#rAgents [value='1']")
    page.check("#rAgents [value='2']")
    move_in(page)
    page.click("#rGroupBtn")
    page.click("#rAssignBtn")
    page.locator("#rActionDialog").wait_for(state="hidden")
    assert [op for op, _ in requests] == ["start", "direct", "direct"]
    assert [body["agent_id"] for _, body in requests[1:]] == [1, 2]
    assert "看电视" in page.inner_text("#rHousehold")
    assert page.inner_text("#rClock") == "08:00"
    model.assert_not_called()
    page.check("#rStopOnChat")
    page.click("#rResumeCtrl")
    page.click("#rTick1Btn")
    page.locator("#rConversation .r-utterance").first.wait_for()
    assert page.is_visible("#rResumeCtrl")
    assert page.inner_text("#rClock") == "08:05"
    assert page.locator("#rConversation .r-utterance").count() == 3
    page.click("#rConversation summary")
    assert "把音量调低" in page.inner_text("#rConversation")
    page.click("#rTick1Btn")
    page.locator("#rPrev:enabled").wait_for()
    page.click("#rPrev")
    assert "08:05" in page.inner_text("#rConversation")
    page.click("#rLatest")
    assert "08:10" in page.inner_text("#rConversation")
    page.click("[data-kind=direct]")
    page.select_option("#rWho", "1")
    assert page.locator("#rEvents li").count() == 1
    page.click("[data-kind=interact]")
    assert page.locator("#rEvents [data-chat]").count() == 2
    page.locator("#rEvents [data-chat]").last.click()
    assert "08:05" in page.inner_text("#rConversation")
    page.click("#rRelations summary")
    assert "信任" in page.inner_text("#rRelations")
    assert model.call_count == 2
    page.click("#rBack")
    page.click("#rResumeBtn")
    page.click("#rSessions [data-session]")
    page.locator("#rResumeCtrl").wait_for()
    assert page.inner_text("#rClock") == "08:10"
    page.click("#rEndBtn")
    page.keyboard.press("Escape")
    page.click("#rEndBtn")
    page.click("#rEndDialog [value=end]")
    page.locator("#rAgain").wait_for()
    with page.expect_download() as download:
        page.click("#rExportLink")
    diary = download.value.path().read_text(encoding="utf-8")
    assert "1 组室友聊了 2 段" in diary
    assert "08:05" in diary and "我去泡茶" in diary
    assert [op for op, _ in requests] == ["start", "direct", "direct", "tick", "tick", "end"]


def test_small_dark_screen_furniture_and_live_language_switch(apartment):
    page, requests, model = apartment
    page.set_viewport_size({"width": 320, "height": 740})
    page.emulate_media(color_scheme="dark")
    page.add_init_script("localStorage.setItem('gaworld-lang', 'en')")
    open_setup(page)
    assert page.inner_text("h1") == "Roommates"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#rPickRandom")
    move_in(page)
    page.click("#rZoom")
    box = page.locator("#rCanvas").bounding_box()
    page.locator("#rCanvas").click(position={"x": 60 * box["width"] / 640, "y": 65 * box["height"] / 400})
    page.locator("#rActionDialog [data-activity='做晚餐']").click()
    page.locator("#rActionDialog [data-agent-id]").first.click()
    page.click("#rAssignBtn")
    page.locator("#rActionDialog").wait_for(state="hidden")
    assert requests[-1][1]["activity"] == "做晚餐"
    assert requests[-1][1]["room"] == "kitchen"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.evaluate("setLocale('zh-CN')")
    assert "做晚餐" in page.inner_text("#rHousehold")
    assert page.inner_text("#rClock") == "08:00"
    page.click("#rGroupBtn")
    page.keyboard.press("Escape")
    assert page.is_visible("#rResumeCtrl")
    model.assert_not_called()


def test_older_catalogue_opens_at_eight_and_skips_new_payload_field(apartment, monkeypatch):
    page, requests, model = apartment
    original = api.handle_get

    def legacy(path):
        data, status = original(path)
        if path.endswith("/catalogue"):
            data.pop("supports_start_hour", None)
        return data, status

    monkeypatch.setattr(api, "handle_get", legacy)
    page.goto(URL)
    page.locator("#rLegacy").wait_for()
    page.locator("#rAgents input").first.wait_for()
    page.click("[data-scene=dinner]")
    assert page.is_disabled("#rHour")
    assert page.input_value("#rHour") == "8"
    page.click("#rPickRandom")
    move_in(page)
    assert "start_hour" not in requests[0][1]
    assert page.inner_text("#rClock") == "08:00"
    model.assert_not_called()
