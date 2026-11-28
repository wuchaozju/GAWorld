"""Independent analytic dynamics and hysteresis contracts."""

import math

import pytest

from gaworld.human_behavior import dynamics
from gaworld.human_behavior.contracts import HBEError


def test_zero_time_and_partition_invariance():
    state = dynamics.initial_state("a0000")
    assert dynamics.advance(state, 0, "leisure") == state
    whole = dynamics.advance(state, 6 * 3600, "leisure")
    pieces = state
    for when in range(900, 6 * 3600 + 1, 900):
        pieces = dynamics.advance(pieces, when, "leisure")
    for field in dynamics.VARIABLES:
        assert pieces[field] == pytest.approx(whole[field], abs=1e-12)
    assert pieces["stress_area_h"] == pytest.approx(whole["stress_area_h"], abs=1e-12)
    assert whole["fatigue"] > state["fatigue"]
    assert whole["hunger"] > state["hunger"]


def test_actual_sleep_and_meal_duration_determine_recovery():
    state = dynamics.initial_state("a0000", fatigue=0.8, hunger=0.8)
    short = dynamics.advance(state, 1800, "sleep")
    long = dynamics.advance(state, 3600, "sleep")
    assert long["fatigue"] < short["fatigue"] < state["fatigue"]
    assert dynamics.advance(state, 1800, "meal")["hunger"] < state["hunger"]
    assert dynamics.energy(short) == 1 - short["fatigue"]
    assert "energy" not in short


def test_threshold_has_sustained_entry_and_separate_exit():
    state = dynamics.initial_state("a0000", hunger=0.9)
    assert dynamics.next_check(state, "leisure") == 300
    before = dynamics.advance(state, 299, "leisure")
    assert "hunger" not in before["urgent"]
    entered = dynamics.advance(before, 300, "leisure")
    assert "hunger" in entered["urgent"]
    eating = dynamics.advance(entered, 600, "meal")
    assert "hunger" in eating["urgent"]
    relieved = dynamics.advance(eating, 2400, "meal")
    assert relieved["hunger"] < 0.65
    assert "hunger" not in relieved["urgent"]


def test_predicts_threshold_during_long_activity():
    state = dynamics.initial_state("a0000", hunger=0.84)
    wake = dynamics.next_check(state, "leisure")
    assert 300 < wake < 3600
    assert "hunger" in dynamics.advance(state, wake, "leisure")["urgent"]


def test_shocks_follow_elapsed_integration_and_are_bounded():
    state = dynamics.initial_state("a0000")
    result = dynamics.advance(state, 3600, "work_or_study", shock={"stress": 0.2, "valence": -2.0})
    normal = dynamics.advance(state, 3600, "work_or_study")
    assert result["stress"] == pytest.approx(normal["stress"] + 0.2)
    assert result["valence"] == -1.0
    assert result["stress_area_h"] == normal["stress_area_h"]


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, True, "0.5"])
def test_invalid_states_fail_closed(value):
    with pytest.raises(HBEError):
        dynamics.initial_state("a0000", fatigue=value)


def test_long_intervals_stay_finite_and_parameters_have_units_and_sources():
    state = dynamics.advance(dynamics.initial_state("a0000"), 1000 * 86400, "sleep")
    dynamics.validate_state(state)
    for variable, parameter in dynamics.PARAMETERS.items():
        assert parameter["unit"] and parameter["source"] and parameter["kind"] == "assumed"
        assert variable in dynamics.VARIABLES


def test_zero_duration_high_need_is_unchanged():
    state = dynamics.initial_state("a0000", hunger=0.9)
    assert dynamics.advance(state, 0, "leisure") == state


def test_executor_completion_and_replay_integrate_once(tmp_path):
    from gaworld.human_behavior.config import resolve
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.storage import Store, replay

    state = build_fixture(1, 1, 21)
    dynamics.install(state, resolve({"needs": {"enabled": True}}))
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            executor.start(ActionIntent("eat", "a0000", "meal", "home0", 600, cost_minor=500))
            ctx.clock.advance_seconds(600, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")
            executor.complete("eat")
            first = store.get("physiology:a0000")
            executor.complete("eat")
            assert store.get("physiology:a0000") == first
            assert first["last_s"] == 600
            assert first["hunger"] == pytest.approx(0.2 - 0.8 / 6 - 0.05)
            assert replay(store.events()) == store.snapshot()
        finally:
            ctx.recorder.close()


def test_long_running_activity_wakes_for_urgent_need_without_teleport(tmp_path):
    from gaworld.human_behavior.config import resolve
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.scheduler import EventScheduler
    from gaworld.human_behavior.storage import Store

    state = build_fixture(1, 1, 21)
    dynamics.install(state, resolve({"needs": {"enabled": True}}))
    state["physiology:a0000"] = dynamics.initial_state("a0000", hunger=0.9)
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            scheduler = EventScheduler(executor, seed=21, horizon=86400)

            def long_sleep(observation, _seed):
                return ActionIntent(f"sleep-{observation['sim_time_s']}", "a0000", "sleep", "home0", 20000)

            scheduler.step(long_sleep)
            scheduler.step(long_sleep)
            assert scheduler.next_event()[1]["time_s"] == 300
            scheduler.step(long_sleep)
            assert store.get("action:sleep-0")["status"] == "interrupted"
            assert store.get("agent:a0000")["location_id"] == "home0"
            assert store.get("physiology:a0000")["urgent"] == ["hunger"]
            assert store.get("physiology:a0000")["last_s"] == 300
        finally:
            ctx.recorder.close()


def test_in_transit_checks_keep_next_threshold_and_causation(tmp_path):
    from gaworld.human_behavior.config import resolve
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.scheduler import EventScheduler
    from gaworld.human_behavior.storage import Store

    state = build_fixture(1, 1, 21)
    dynamics.install(state, resolve({"needs": {"enabled": True}}))
    state["physiology:a0000"] = dynamics.initial_state("a0000", hunger=0.9, fatigue=0.84)
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            scheduler = EventScheduler(executor, seed=21, horizon=86400)

            def travel(_observation, _seed):
                return ActionIntent(
                    "trip",
                    "a0000",
                    "commute",
                    "work",
                    1800,
                    cost_minor=100,
                    route_id="home0-work-alternative",
                )

            scheduler.step(travel)
            scheduler.step(travel)
            first = store.get("queue:needs:a0000")
            assert first["time_s"] == 300
            scheduler.step(travel)
            later = store.get("queue:needs:a0000")
            assert 300 < later["time_s"] < 1800
            assert first["causation_event_id"]
            assert later["causation_event_id"] != first["causation_event_id"]
            assert store.get("agent:a0000")["location_id"] == "edge:home0-work-alternative"
        finally:
            ctx.recorder.close()


def test_bad_urgent_values_raise_stable_error():
    from gaworld.human_behavior.contracts import validate_entity

    for value in ([{}], [[]], [True], ["hunger", "hunger"]):
        state = dynamics.initial_state("a0000")
        state["urgent"] = value
        with pytest.raises(HBEError):
            validate_entity("physiology:a0000", state)
