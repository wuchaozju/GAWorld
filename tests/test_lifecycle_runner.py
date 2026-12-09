"""Run calendar, continuation and checkpoint invariants for changing resident lists."""

import json
from types import SimpleNamespace

import pytest


def test_daily_settlement_preserves_period_reporting():
    from gaworld.sim.longrun import plan_horizon
    from gaworld.sim.resident_roster import settlement_steps

    horizon = plan_horizon(8, 33, "month")
    steps = list(settlement_steps(horizon, dynamic=True))
    assert [step.end_day for step, _ in steps] == list(range(8, 41))
    assert all(step.days == 1 for step, _ in steps)
    assert [(report.start_day, report.end_day) for _, report in steps if report] == [(8, 37), (38, 40)]
    assert list(settlement_steps(horizon, dynamic=False)) == [(p, p) for p in horizon]


def test_snapshot_round_trip_keeps_births_deaths_and_event_dedup():
    from gaworld.sim.resident_roster import load_roster, roster_snapshot

    original = [
        {"id": 4, "_recorded_life_event_ids": {"birth"}, "resident_lifecycle": {"death_day": 3}},
        {"id": 1000000, "age": 0, "resident_lifecycle": {"birth_day": 2, "birth_key": "a"}},
    ]
    registry = SimpleNamespace(residents={a["id"]: a for a in original})
    snapshot = json.loads(json.dumps(roster_snapshot(registry, [4])))
    assert load_roster(snapshot, [4]) == original
    assert load_roster(snapshot, [5]) is None
    assert load_roster(None, [4]) is None


def test_checkpoint_carries_archived_and_just_born_residents():
    import generative_city_sim as sim

    agents = [{"id": 1}, {"id": 2}, {"id": 3}]
    registry = SimpleNamespace(residents={a["id"]: a for a in agents})
    ctx = SimpleNamespace(resident_registry=registry, clock=SimpleNamespace(snapshot=dict))
    assert sim._checkpoint_carrier(agents[:1], ctx, None, {}, {})["agents"] == agents


@pytest.mark.parametrize("mode", ["day", "month", "year", "tick"])
def test_run_birth_then_checkpoint_and_flat_continuation(tmp_path, monkeypatch, mode):
    import shutil
    from pathlib import Path

    import generative_city_sim as sim
    from gaworld.events.life import add_life_event
    from gaworld.settings import CONFIG
    from tests.fixtures.mock_llm import install

    shutil.copytree(Path(sim.__file__).parent / "data", tmp_path / "data")
    monkeypatch.chdir(tmp_path)
    overrides = tmp_path / "family.json"
    overrides.write_text(
        json.dumps(
            {
                "4": {"marital_status": "married", "partner": {"kind": "agent", "agent_id": 5}},
                "5": {"marital_status": "married", "partner": {"kind": "agent", "agent_id": 4}},
            }
        )
    )
    for key, value in {
        "resident_lifecycle": {"enabled": True, "annual_mortality": 1},
        "family": {**CONFIG["family"], "enabled": True, "overrides_path": str(overrides)},
        "health": {**CONFIG["health"], "enabled": True},
        "distributed": {"enabled": False},
        "external_environment_service": {"enabled": False},
        "external_rag": {"bootstrap": {"enabled": False}},
        "long_run": {"enabled": mode != "tick", "unit": mode if mode != "tick" else "day", "brief_llm": True},
        "records": {"output_dir": "output/records"},
        "checkpoint": {"enabled": True, "run_id": "birth-check"},
        "agent_ids": [4, 5],
        "sim_days": 3,
        "stateful": True,
        "random_seed": 1234,
    }.items():
        monkeypatch.setitem(CONFIG, key, value)
    for name, value in {
        "DISTRIBUTED_CONFIG": {"enabled": False},
        "AGENT_IDS": [4, 5],
        "SIM_DAYS": 3,
        "STATEFUL": True,
        "SIMULATE_REALTIME": False,
        "SECONDS_PER_DAY": 1,
        "NEWS_ENABLED": False,
        "HUMAN_REALISM_ENABLED": False,
        "VISUALIZATION_ENABLED": False,
        "LONG_RUN_ENABLED": mode != "tick",
        "LONG_RUN_UNIT": mode,
    }.items():
        monkeypatch.setattr(sim, name, value)
    add_life_event(
        {
            "id": "birth-test",
            "template_key": "childbirth",
            "agent_id": 4,
            "day": 1,
            "schedule_mode": "scheduled",
        },
        CONFIG,
    )

    def current():
        return json.loads(Path("output/records/resident_lifecycle.json").read_text())

    with install() as llm:
        sim.run_simulation()
        after = current()
        assert after["day"] == 3 and after["births"] == 1 and after["living"] == 0
        by_id = {r["id"]: r for r in after["residents"]}
        child = next(r for r in by_id.values() if r.get("birth_day"))
        assert child["birth_day"] == 1 and child["death_day"] == 2
        assert by_id[4]["death_day"] == by_id[5]["death_day"] == 1
        assert not llm.call_count("fast_forward_period")
        snapshot = json.loads((tmp_path / "output/memory/sim_state.json").read_text())
        roster = snapshot["resident_roster"]
        assert snapshot["last_day"] == 3
        from gaworld.sim.resident_roster import load_roster

        residents = load_roster(roster, [4, 5])
        assert (
            sum(
                a["resident_lifecycle"]["settled_day"] - a["resident_lifecycle"].get("birth_day", 0)
                for a in residents
            )
            == 3
        )
        assert {(r["agent_id"], r["day"]) for r in roster["economy_module"]["day_rows"]} == {(4, 1), (5, 1)}
        monkeypatch.setattr(sim, "SIM_DAYS", 1)
        sim.run_simulation()
        assert current()["day"] == 4
        assert current()["residents"] == after["residents"]
        monkeypatch.setitem(CONFIG, "resume_from_checkpoint", "birth-check:day_0001")
        monkeypatch.setattr(sim, "LONG_RUN_ENABLED", False)
        sim.run_simulation()
        tick_end = current()
        child_again = next(r for r in tick_end["residents"] if r.get("birth_day"))
        assert tick_end["day"] == 2 and tick_end["living"] == 0
        assert child_again["id"] == child["id"] and child_again["death_day"] == 2
        assert not any(
            call["agent_id"] == child["id"]
            and call["task"] in {"planning", "perception", "reflection", "daily_routine"}
            for call in llm.calls
        )

        monkeypatch.setitem(CONFIG, "resume_from_checkpoint", "birth-check:day_0000")
        monkeypatch.setattr(sim, "LONG_RUN_ENABLED", True)
        monkeypatch.setattr(sim, "LONG_RUN_UNIT", "day")
        sim.run_simulation()
        replay = current()
        assert replay["day"] == 1 and replay["births"] == 1 and replay["living"] == 1
        assert next(r["id"] for r in replay["residents"] if r.get("birth_day")) == child["id"]


def test_resuming_in_middle_keeps_month_end_and_newborn_growth_days():
    from gaworld.sim.longrun import Period
    from gaworld.sim.resident_roster import reporting_steps, resident_period

    saved = {}
    steps = reporting_steps(8, 61, "month", None, calendar=saved)
    for step, _ in steps:
        if step.end_day == 29:
            break
    resumed = list(reporting_steps(30, 39, "month", None, calendar=saved.copy()))
    assert [(p.start_day, p.end_day) for _, p in resumed if p] == [(8, 37), (38, 67), (68, 68)]
    assert all(not report for _, report in reporting_steps(30, 4, "month", None, calendar=saved.copy()))

    # Third birthday is at the end of day 1100; the next ten days have a
    # preschool schedule and independent activity.
    report = Period("month", 1, 1081, 1110)
    child = {"id": 10, "age": 3, "resident_lifecycle": {"birth_day": 5}}
    assert resident_period(child, report).start_day == 1101
    assert resident_period(child, report).days == 10


@pytest.mark.parametrize("blank", [None, float("nan"), "  "])
def test_legacy_resident_with_empty_csv_metadata_retains_profile_work_and_income(blank, monkeypatch):
    import pandas as pd

    from gaworld.events.life import life_move_eligible
    from gaworld.sim import agent_setup

    row = pd.read_csv("data/hangzhou_agents_state_init.csv").iloc[:1].copy()
    row["id"] = 4
    row["employment"] = row["industry"] = row["monthly_income"] = blank
    monkeypatch.setattr(agent_setup, "init_agent_locations", lambda *args, **kwargs: {})
    resident = agent_setup.build_agent(4, row, city_map={})
    assert resident["employment"] == resident["industry"] == ""
    assert life_move_eligible("job_change", resident)
    assert str(resident.get("monthly_income")).lower() != "nan"
