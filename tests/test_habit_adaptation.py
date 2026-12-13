"""A resident can break a routine without losing it over one exception."""

import pytest

from gaworld.cognition.realism import build_context_key, update_habits_from_episode
from gaworld.memory.experience import load_agent_habits, save_agent_habits
from gaworld.sim import _action
from gaworld.sim._memory_recall import _same_activity_habit_entry

WALK, BIKE, BUS = "步行去上班", "骑车去上班", "坐公交去上班"
ACTIVITY = "上班通勤"


def record(agent, actions, *, time="08:00", cfg=None):
    key = build_context_key(time, "Home", ACTIVITY)
    last_day = agent.get("habits", {}).get(key, {}).get("last_updated_day", 0)
    for day, action in enumerate(actions, last_day + 1):
        episode = {"day": day, "time": time, "location": "Home", "final_activity": ACTIVITY, "action": action}
        update_habits_from_episode(agent, episode, cfg)
    return agent["habits"][key]


def test_learning_requires_repeating_the_same_action_in_the_same_context():
    agent = {}
    morning = record(agent, [WALK, BIKE, BUS, WALK])
    record(agent, [WALK, WALK], time="13:00")
    assert morning["preferred_action"] == ""
    assert morning["strength"] == 0
    assert _same_activity_habit_entry(agent, ACTIVITY) == {}
    record(agent, [WALK])
    assert morning["preferred_action"] == WALK
    assert morning["strength"] == pytest.approx(0.08)


def test_one_exception_weakens_a_habit_and_a_sustained_change_replaces_it():
    agent = {}
    item = record(agent, [WALK] * 24)
    initial = item["strength"]
    record(agent, [BIKE])
    assert item["preferred_action"] == WALK
    assert 0 < item["strength"] < initial
    record(agent, [BIKE] * 2)
    assert item["preferred_action"] == WALK  # Three votes each in the window.
    record(agent, [BIKE])
    assert item["preferred_action"] == BIKE
    assert item["strength"] == pytest.approx(0.08)
    record(agent, [BIKE] * 2)
    assert item["strength"] > 0.08
    assert item["recent_actions"] == [BIKE] * 6
    assert item["action_counts"] == {WALK: 24, BIKE: 6}
    assert _same_activity_habit_entry(agent, ACTIVITY)["preferred_action"] == BIKE


def test_no_preference_when_the_old_routine_fades_without_a_clear_replacement():
    agent = {}
    item = record(agent, [WALK] * 10 + [BIKE, BUS, BUS, BIKE])
    assert item["preferred_action"] == ""
    assert item["strength"] == 0


def test_old_save_keeps_its_counts_and_can_switch_across_restarts(tmp_path):
    key = build_context_key("08:00", "Home", ACTIVITY)
    old = {"preferred_action": WALK, "strength": 0.9, "action_counts": {WALK: 250}, "last_updated_day": 250}
    agent = {"habits": {key: old}}
    store = {"memory_dir": str(tmp_path)}
    item = record(agent, [BIKE] * 2)
    assert item["preferred_action"] == WALK
    assert 0 < item["strength"] < 0.9
    save_agent_habits(7, agent["habits"], cfg=store)
    restored = {"habits": load_agent_habits(7, cfg=store)}
    item = record(restored, [BIKE] * 2)
    assert item["preferred_action"] == BIKE
    assert item["action_counts"] == {WALK: 250, BIKE: 4}
    assert item["last_updated_day"] == 254


def test_cross_context_tie_abstains_and_opposing_strength_is_not_transferred():
    agent = {}
    cfg = {"behavior": {"habit_min_occurrences": 2, "habit_learning_rate": 0.5}}
    morning = record(agent, [WALK] * 2, cfg=cfg)
    record(agent, [BIKE] * 2, time="13:00", cfg=cfg)
    assert morning["strength"] == 0.5
    assert _same_activity_habit_entry(agent, ACTIVITY) == {}
    record(agent, [WALK], cfg=cfg)
    assert _same_activity_habit_entry(agent, ACTIVITY) == {"preferred_action": WALK, "strength": 0.75 / 2}


@pytest.mark.parametrize("location_time_relevant", [True, False])
def test_identical_lifetime_counts_but_opposite_recent_routines_flip_action_weights(
    monkeypatch, location_time_relevant
):
    monkeypatch.setitem(_action.CONFIG, "stateful", False)
    monkeypatch.setitem(_action.CONFIG, "human_realism", {"enabled": True, "behavior": {"decision_noise": 0}})
    for previous, current in [(WALK, BIKE), (BIKE, WALK)]:
        agent = {"id": 7, "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5}}
        item = record(agent, [previous] * 6 + [current] * 6)
        assert item["action_counts"] == {WALK: 6, BIKE: 6}
        _, meta = _action.choose_action(
            agent,
            ACTIVITY,
            {ACTIVITY: [WALK, BIKE]},
            location="Home",
            time_str="08:00",
            recall_context={},
            decision_refs={"location_time_relevant": location_time_relevant},
            return_debug=True,
        )
        scores = meta["scores"]
        assert "habit" not in scores[previous]["components"]
        assert scores[current]["components"]["habit"] > 0
        assert scores[current]["weight"] > scores[previous]["weight"]


def test_studio_and_analytics_show_learned_habits_only(tmp_path):
    from gaworld.apps import analytics, residents

    agent = {}
    record(agent, [WALK, BIKE, BUS, WALK])
    record(agent, [BUS] * 3, time="13:00")
    habits = agent["habits"]
    habits["night|home|散步"] = {"preferred_action": "沿河走", "strength": 0}
    habits["night|public|临时活动"] = {"preferred_action": "看看", "strength": "?"}
    save_agent_habits(7, habits, cfg={"memory_dir": str(tmp_path)})
    assert [row["preferred_action"] for row in residents._habit_rows(habits)] == [BUS]
    report = analytics.behavior(str(tmp_path), {7: "小林"})
    assert [row["action"] for row in report["habits"]] == [BUS]
    assert report["heatmap"]["periods"] == ["afternoon"]
    assert len(habits) == 4
