"""Check-in time, room assignments and the shared clock in roommate sessions."""

import random

import pytest

from gaworld.apps import games_api, openapi
from gaworld.apps import roommate_api as game

BASE = "/api/games/roommate"
CAST = {"city": "test", "agent_ids": [1, 2]}


@pytest.fixture(autouse=True)
def apartment(monkeypatch):
    monkeypatch.setattr(game, "_SESSIONS", {})
    monkeypatch.setattr(game, "load_persona", lambda city, aid: {"name": f"居民{aid}", "age": 28})
    monkeypatch.setattr(
        game, "_default_reaction_llm", lambda _: pytest.fail("Clock tests should not need a model")
    )


def test_catalogue_and_openapi_advertise_optional_start_hour():
    catalogue, status = games_api.handle_get(BASE + "/catalogue")
    assert status == 200 and catalogue["supports_start_hour"] is True
    assert catalogue["default_start_hour"] == 8
    operation = openapi.spec()["paths"][BASE + "/start"]["post"]
    payload = operation["requestBody"]["content"]["application/json"]["schema"]
    assert "start_hour" not in payload["required"]
    assert payload["properties"]["start_hour"] == {
        "type": "integer",
        "minimum": 0,
        "maximum": 23,
        "default": 8,
    }


def test_default_check_in_keeps_the_original_morning():
    snapshot = game.start_session(**CAST, rng=random.Random(42))
    expected = random.Random(42)
    assert snapshot["start_hour"] == 8
    assert snapshot["virtual_clock"] == "08:00"
    assert snapshot["events"] == []
    for resident in snapshot["residents"]:
        assert resident["activity"] == expected.choice(("做早餐", "吃早餐", "刷短视频", "看书"))
        assert resident["mood"] == 0
        assert resident["activity_remaining"] > 0


@pytest.mark.parametrize("invalid", [-1, 24, 5.5, True, None, "8:30"])
def test_invalid_start_hour_rejected_before_storing_a_session(invalid):
    body, status = games_api.handle_post(BASE + "/start", {**CAST, "start_hour": invalid})
    assert status == 400 and "入住时间" in body["error"]
    assert game.list_sessions() == []


def test_midnight_zero_survives_the_api_and_session_picker():
    snapshot, status = games_api.handle_post(
        BASE + "/start", {**CAST, "start_hour": 0, "tick_minutes": 15, "max_hours": 7}
    )
    assert status == 200 and snapshot["is_night"] and snapshot["day_phase"] == "深夜"
    assert snapshot["start_hour"] == snapshot["opening_clock_minutes"] == 0
    assert snapshot["virtual_clock"] == "00:00"
    assert snapshot["events"] == []
    for resident in snapshot["residents"]:
        assert resident["room"] == resident["bedroom"]
        assert resident["activity"] == "睡觉"
        assert resident["activity_remaining"] == 360
    state, status = games_api.handle_post(BASE + "/tick", {"session_id": snapshot["id"]})
    assert status == 200 and state["residents"][0]["activity_remaining"] == 345
    listed, status = games_api.handle_get(BASE + "/sessions")
    assert status == 200
    (card,) = listed["sessions"]
    assert card["residents"] == ["居民1", "居民2"]
    assert card["virtual_clock"] == "00:15"
    assert card["tick_minutes"] == 15 and card["max_hours"] == 7
    assert all(card[key] == state[key] for key in card if key != "residents")


def test_evening_check_in_uses_a_single_cook_and_helper(monkeypatch):
    monkeypatch.setattr(game, "_activity_for_hour", lambda hour, rng: "做晚餐" if hour == 18 else "看书")
    snapshot = game.start_session(**CAST, start_hour=18, reaction_fn=lambda _: "{}")
    assert snapshot["events"] == [] and snapshot["tick_index"] == 0
    assert [r["activity"] for r in snapshot["residents"]] == ["做晚餐", "帮忙备菜"]
    assert [r["activity_remaining"] for r in snapshot["residents"]] == [30, 10]
    cooked = game.tick(snapshot["id"], steps=6)
    assert cooked["virtual_clock"] == "18:30"
    assert [e["virtual_clock"] for e in cooked["events"] if "做好了晚餐" in e["note"]] == ["18:30"]


def test_short_final_tick_clips_clock_and_activity_events_at_midnight():
    snapshot = game.start_session(**CAST, start_hour=23, max_hours=1, tick_minutes=17)
    assert snapshot["is_night"] and snapshot["residents"][0]["activity"] == "睡前阅读"
    assert snapshot["residents"][0]["activity_remaining"] == 60
    session_id = snapshot["id"]
    assert game.tick(session_id, steps=2)["virtual_clock"] == "23:34"
    end = game.tick(session_id, steps=6)
    assert end["finished"] and not end["running"] and end["tick_index"] == 4
    assert end["virtual_clock_minutes"] == 1440
    assert end["virtual_clock"] == "00:00 第2天"
    assert end["events"] and all(e["virtual_clock"] == end["virtual_clock"] for e in end["events"])
    assert game.tick(session_id) == end


def test_window_instruction_changes_the_activity_without_advancing_time():
    snapshot = game.start_session(**CAST)
    state, status = games_api.handle_post(
        f"{BASE}/sessions/{snapshot['id']}/direct", {"agent_id": 1, "room": "balcony", "activity": "看窗外"}
    )
    assert status == 200
    resident = state["residents"][0]
    assert resident["room"] == "balcony" and resident["activity"] == "看窗外"
    assert resident["activity_remaining"] == 15
    assert state["events"][-1]["kind"] == "direct"
    assert state["virtual_clock"] == snapshot["virtual_clock"]
