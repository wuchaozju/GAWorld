"""Play a kitchen scene through the same commands as the dashboard."""

import json
import random

import pytest

from gaworld.apps import roommate_api as game


@pytest.fixture
def apartment(monkeypatch):
    monkeypatch.setattr(game, "load_persona", lambda city, aid: {"name": ["林", "陈"][aid - 1], "age": 28})
    start = game.start_session(
        city="test", agent_ids=[1, 2], reaction_fn=lambda _: "{}", rng=random.Random(1)
    )
    session = game._require(start["id"])
    session.virtual_clock_minutes = session.opening_clock_minutes = 18 * 60
    monkeypatch.setattr(game, "_activity_for_hour", lambda hour, rng: "看书")
    yield session
    game.reset_sessions()


def direct(session, aid, activity):
    return game.direct_resident(session.id, agent_id=aid, activity=activity)


@pytest.mark.parametrize("step", [1, 5, 15, 30])
def test_dinner_takes_thirty_virtual_minutes(apartment, step):
    apartment.tick_minutes = step
    direct(apartment, 1, "做晚餐")
    for minute in range(step, 31, step):
        state = game.tick(apartment.id)
        cook = state["residents"][0]
        assert cook["room"] == "kitchen"
        assert cook["activity"] == ("吃晚餐" if minute == 30 else "做晚餐")
    notes = [e for e in state["events"] if e["kind"] == "activity" and "做好了晚餐" in e["note"]]
    assert [e["virtual_clock"] for e in notes] == ["18:30"]


def test_interrupt_and_resume_after_phone_call(apartment):
    direct(apartment, 1, "做晚餐")
    game.tick(apartment.id, steps=2)
    direct(apartment, 1, "打电话")
    state = game.tick(apartment.id)
    assert state["residents"][0]["activity"] == "打电话"
    assert state["residents"][0]["dinner_remaining"] == 20
    state = game.tick(apartment.id)
    assert state["residents"][0]["activity"] == "做晚餐"
    direct(apartment, 1, "做晚餐")  # repeating the order preserves progress
    assert game.tick(apartment.id, steps=3)["residents"][0]["activity"] == "做晚餐"
    state = game.tick(apartment.id)
    notes = [(e["virtual_clock"], e["note"]) for e in state["events"] if e["kind"] == "activity"]
    for clock, phrase in [("18:10", "暂停"), ("18:20", "继续"), ("18:40", "做好了晚餐")]:
        assert sum(t == clock and phrase in note for t, note in notes) == 1


@pytest.mark.parametrize(("choice", "visit"), [("做晚餐", "帮忙备菜"), ("吃晚餐", "拿饮料")])
def test_autonomous_visitor_can_help_or_leave(apartment, monkeypatch, choice, visit):
    direct(apartment, 1, "做晚餐")
    direct(apartment, 2, "打电话")
    monkeypatch.setattr(game, "_activity_for_hour", lambda hour, rng: choice)
    state = game.tick(apartment.id, steps=2)
    assert [r["activity"] for r in state["residents"]] == ["做晚餐", visit]
    assert all(r["room"] == "kitchen" for r in state["residents"])
    assert any(visit in e["note"] for e in state["events"])
    monkeypatch.setattr(game, "_activity_for_hour", lambda hour, rng: "看书")
    if visit == "帮忙备菜":
        state = direct(apartment, 1, "打电话")
        assert state["residents"][1]["activity"] != visit
    else:
        state = game.tick(apartment.id)
        assert [r["room"] for r in state["residents"]] == ["kitchen", "study"]


def test_roommate_can_eat_the_dinner_just_served(apartment, monkeypatch):
    direct(apartment, 1, "做晚餐")
    game.tick(apartment.id, steps=6)
    direct(apartment, 2, "打电话")
    monkeypatch.setattr(game, "_activity_for_hour", lambda hour, rng: "吃晚餐")
    state = game.tick(apartment.id, steps=2)
    assert [r["activity"] for r in state["residents"]] == ["吃晚餐", "吃晚餐"]
    assert sum("做好了晚餐" in e["note"] for e in state["events"]) == 1


def conversation(apartment, *lines):
    raw = json.dumps({"lines": [{"who": who, "text": text} for who, text in lines]}, ensure_ascii=False)
    game._trigger_interaction(apartment, *apartment.residents, "kitchen", reaction_fn=lambda _: raw)


def test_dish_promise_survives_interruption_and_is_fulfilled_at_sink(apartment, monkeypatch):
    # The same interaction committed by normal tick and the HTTP worker.
    monkeypatch.setattr(game, "_interaction_probability", lambda *_: 1.0)
    apartment._reaction_fn = lambda _: (
        '{"lines":[{"who":"林","text":"谢谢你做饭。"},{"who":"陈","text":"今晚我来洗碗。"}]}'
    )
    direct(apartment, 1, "做晚餐")
    direct(apartment, 2, "帮忙备菜")
    state = game.tick(apartment.id)
    assert len(state.get("dish_promises", [])) == 1
    promise = state["dish_promises"][0]
    assert (promise["owner_id"], promise["evidence"], promise["status"]) == (2, "今晚我来洗碗。", "pending")
    # Repeat/overhear the promise, or claim it is already done, before dinner.
    conversation(apartment, ("林", "我已经洗完碗了。"), ("陈", "今晚我来洗碗。"))
    state = game.tick(apartment.id, steps=5)
    assert state["dish_promises"][0]["status"] == "pending"
    state = game.tick(apartment.id, steps=4)
    for _ in range(6):  # wait until the owner's current activity finishes
        if state["dish_promises"][0]["status"] == "washing":
            break
        state = game.tick(apartment.id)
    assert [(r["room"], r["activity"]) for r in state["residents"] if r["agent_id"] == 2] == [
        ("kitchen", "洗碗")
    ]
    game.tick(apartment.id)
    state = direct(apartment, 2, "打电话")
    assert (state["dish_promises"][0]["status"], state["dish_promises"][0]["remaining"]) == ("paused", 10)
    assert "暂停" in game._interact_prompt(*apartment.residents, "living", "", apartment)
    assert game.tick(apartment.id)["dish_promises"][0]["remaining"] == 10
    state = game.tick(apartment.id)
    assert state["residents"][1]["activity"] == "洗碗"
    assert state["dish_promises"][0]["remaining"] == 10
    state = game.tick(apartment.id, steps=2)
    assert state["dish_promises"][0]["status"] == "done"
    assert state["dish_promises"][0]["remaining"] == 0
    conversation(apartment, ("林", "辛苦。"), ("陈", "今晚我来洗碗。"))
    final = game.tick(apartment.id, steps=6)
    assert len(final["dish_promises"]) == 1
    assert sum("洗完了晚餐的碗" in e["note"] for e in final["events"]) == 1


@pytest.mark.parametrize(
    "line",
    [
        "今晚你来洗碗？",
        "如果有空，今晚我来洗碗。",
        "今晚我来洗碗？",
        "他说今晚我来洗碗。",
        "今晚我来洗碗才怪。",
        "我已经洗过了。",
    ],
)
def test_dish_promise_requires_spoken_commitment(apartment, line):
    conversation(apartment, ("陈", line), ("林", "知道了。"))
    assert apartment.to_dict().get("dish_promises") == []


def test_roommate_can_accept_a_direct_request_to_wash(apartment):
    conversation(apartment, ("陈", "今晚你来洗碗好吗？"), ("林", "好，我来。"))
    promises = apartment.to_dict().get("dish_promises", [])
    assert [p["owner_id"] for p in promises] == [1]
    conversation(apartment, ("陈", "今晚我来洗碗。"), ("林", "我已经答应了。"))
    assert apartment.to_dict()["dish_promises"] == promises


@pytest.mark.parametrize("words", ["今晚的碗我来洗。", "行，今晚我负责刷碗！", "你做饭，今晚我来洗碗。"])
def test_dinner_offers_in_the_speakers_own_words(apartment, words):
    conversation(apartment, ("林", "那就开饭吧。"), ("陈", words))
    promises = apartment.to_dict()["dish_promises"]
    assert [p["evidence"] for p in promises] == [words]


def test_abandoned_meal_still_leaves_dishes_but_a_zero_time_command_does_not(apartment):
    conversation(apartment, ("陈", "今晚我来洗碗。"), ("林", "好。"))
    direct(apartment, 1, "吃晚餐")
    direct(apartment, 1, "看书")
    game.tick(apartment.id, steps=6)
    assert apartment.to_dict()["dish_promises"][0]["status"] == "pending"
    direct(apartment, 1, "吃晚餐")
    game.tick(apartment.id)
    direct(apartment, 1, "看书")
    state = game.tick(apartment.id, steps=6)
    assert state["dish_promises"][0]["status"] == "washing"
    assert state["residents"][1]["room"] == "kitchen"


def test_late_reply_is_attached_to_the_evening_it_was_spoken(apartment):
    direct(apartment, 1, "吃晚餐")
    game.tick(apartment.id, steps=4)
    spoken = apartment.virtual_clock_minutes
    apartment.virtual_clock_minutes = 1440 + 6 * 60
    raw = json.dumps({"lines": [{"who": "陈", "text": "今晚我来洗碗。"}]}, ensure_ascii=False)
    game._apply_interaction(apartment, *apartment.residents, "kitchen", raw, 4, spoken)
    state = game.tick(apartment.id)
    assert state["dish_promises"][0]["promised_at"] == spoken
    assert state["residents"][1]["activity"] == "洗碗"
    conversation(apartment, ("林", "今晚我来洗碗。"), ("陈", "谢谢。"))
    assert [p["owner_id"] for p in apartment.to_dict()["dish_promises"]] == [2, 1]


def test_direct_reply_counts_only_the_residents_own_words(apartment):
    game.direct_resident(apartment.id, agent_id=1, activity="看书", note="今晚我来洗碗。")
    assert not apartment.to_dict()["dish_promises"]
    state = game.direct_resident(
        apartment.id, agent_id=2, activity="拿饮料", reaction_fn=lambda _: '{"say":"今晚我来洗碗。"}'
    )
    assert [p["owner_id"] for p in state["dish_promises"]] == [2]
