"""Strict HBE values and defensive observations."""

import pytest


def test_intent_rejects_invalid_units_versions_and_enums():
    from gaworld.human_behavior.contracts import ActionIntent, HBEError

    valid = {
        "intent_id": "i1",
        "agent_id": "a1",
        "activity": "sleep",
        "location_id": "home",
        "duration_s": 60,
    }
    for patch in (
        {"duration_s": 0},
        {"duration_s": True},
        {"duration_s": 1.5},
        {"schema_version": 2},
        {"activity": "teleport"},
        {"cost_minor": -1},
        {"agent_id": ""},
        {"expected_versions": {"agent:a1": -1}},
    ):
        with pytest.raises(HBEError):
            ActionIntent(**(valid | patch))


def test_observation_is_recursively_immutable():
    from gaworld.human_behavior.contracts import freeze

    source = {"state": {"stress": 0.2}, "known": [{"id": "x"}]}
    view = freeze(source)
    source["state"]["stress"] = 0.9
    assert view["state"]["stress"] == 0.2
    with pytest.raises(TypeError):
        view["known"][0]["id"] = "changed"


def test_clock_seconds_keep_legacy_snapshot_contract():
    from gaworld.kernel.clock import Clock

    clock = Clock()
    clock.advance_seconds(86400 + 183, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")
    assert clock.sim_time_s == 86583
    assert clock.day == 2
    assert clock.time_str == "00:03:03"
    assert set(clock.snapshot()) == {"day", "time_str", "tick_index"}
