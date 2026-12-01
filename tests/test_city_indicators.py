"""Observation contracts for the results workbench."""

from gaworld.city.indicators import FinanceWindow, frame_days


def test_trips_count_departures_once_and_each_person_has_one_state_per_day():
    def step(aid, mood, stress, status):
        return {
            "agent_id": aid,
            "state": {"emotion": mood, "stress": stress},
            "travel": {"status": status, "minutes": 20, "free_flow_minutes": 10},
        }

    frames = [
        {"day": 4, "agents": [step(1, 0, 1, "departed"), step(2, 0, 1, "stationary")]},
        {"day": 4, "agents": [step(1, 1, 0, "in_transit")]},
    ]
    row = frame_days({"frames": frames})[4]
    assert row["traffic"] == {"value": 50, "trips": 1, "measured": 1, "delay": 10}
    assert row["happiness"]["value"] == 50
    assert row["happiness"]["residents"] == 2
    assert row["happiness"]["low"] == 50


def test_incomplete_historical_trip_and_no_departures_are_distinguishable():
    old = {"agent_id": 1, "travel": {"status": "arrived", "minutes": 12, "rush_hour": True}}
    rows = frame_days(
        {
            "frames": [
                {"day": 1, "agents": [old]},
                {"day": 2, "agents": [{"agent_id": 1, "travel": {"status": "stationary"}}]},
                {"day": 3, "time": "fast_forward", "agents": []},
            ]
        }
    )
    assert rows[1]["traffic"]["value"] is None and rows[1]["traffic"]["trips"] == 1
    assert rows[2]["traffic"]["trips"] == 0
    assert rows[3].get("traffic") is None


def test_month_to_date_aggregates_households_and_residents_before_ranking():
    def ledger(aid, home, income, rent, employment, aid_status):
        return {
            "agent_id": aid,
            "household": home,
            "disposable": income,
            "rent": rent,
            "renter": True,
            "employed": employment,
            "expense": 20,
            "aid": aid_status,
        }

    window = FinanceWindow()
    sample = [
        ledger(1, "a", 80, 20, True, "paid"),
        ledger(2, "a", 20, 10, False, "unmet"),
        ledger(3, "b", 0, 4, None, "none"),
    ]
    row = window.observe(1, 1, sample, 1)
    assert row["housing"]["value"] == 30 and row["housing"]["zero_income"] == 1
    assert row["inequality"]["value"] == 4
    assert row["aid"] == {"requests": 2, "helped": 1, "value": 50}
    assert row["economy"]["value"] == 100
    row = window.observe(2, 1, sample, 2)
    assert row["economy"]["value"] < 100
    assert row["housing"]["value"] == 30
    assert window.observe(3, 1, [], 1).get("aid") is None


def test_settlement_reaches_live_and_archived_replay_without_cross_run_data(tmp_path):
    import json

    from gaworld.apps.analytics import overview
    from gaworld.apps.visualizer import SimulationVisualizer
    from gaworld.city.indicators_plugin import CityIndicatorsPlugin
    from gaworld.economy.plugin import EconomyPlugin
    from gaworld.kernel import build_kernel
    from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start
    from tests.test_economy_module import _build_agent, _build_config

    config = _build_config(str(tmp_path), stateful=False)
    config.update(records={"output_dir": str(tmp_path / "records")}, extensions={"strict": True})
    sim = build_kernel(config, load_entry_points=False)
    EconomyPlugin().setup(sim)
    CityIndicatorsPlugin().setup(sim)
    agent = _build_agent()
    agent["ext"] = {"family": {"household_id": "home-a"}}
    agent["locations"] = {"workplace": "Hospital"}
    visual = SimulationVisualizer(str(tmp_path / "viz"), {}, [agent])
    context = {"config": config, "agents": [agent], "extension_state": {}, "daily_logs": {1: ""}}
    sim.bus.emit("on_simulation_start", visualizer=visual, **context)
    boundary = DayBoundary.intra_day(1)
    emit_day_start(sim.bus, boundary, **context)
    agent["economy"]["daily_income"] = 200
    sim.bus.emit(
        "agent.moved",
        agent=agent,
        activity="看病",
        movement={
            "target_location": "Hospital",
            "travel": {"status": "arrived", "minutes": 20, "free_flow_minutes": 10},
        },
        city_map={"nodes": {"Hospital": {"category": "medical"}}},
    )
    emit_day_end(sim.bus, boundary, **context)
    visual.finalize()
    sim.recorder.close()

    def read(folder):
        return overview(
            str(tmp_path), str(tmp_path / "memory"), str(folder), str(tmp_path / "diaries"), include_city=True
        )["city_indicators"]

    live = read(tmp_path / "viz")
    assert len(live) == 1 and read(tmp_path / "viz" / "runs" / visual.run_id) == live
    assert read(tmp_path / "other-world") == []
    row = live[0]
    assert row["economy"]["value"] == 100 and row["housing"]["value"] > 0
    assert row["aid"] == {"requests": 0, "helped": 0, "value": None}
    assert row["services"]["medical"]["value"] == 100
    assert row["traffic"]["delay"] == 10 and row["happiness"]["residents"] == 1
    stored = json.loads((tmp_path / "records" / "city.indicators.jsonl").read_text())
    assert stored["run_id"] == visual.run_id


def test_friend_loan_requests_count_partial_payments_and_failed_requests():
    from gaworld.economy.finance import _process_friend_loans
    from tests.test_economy_api import _agent

    borrower = _agent(1, "A", 0, 0, distress=True, neighbors=(2,))
    lender = _agent(2, "B", 6010, 0)
    unsuccessful = _agent(3, "C", 0, 0, distress=True, neighbors=(1,))
    agents = [borrower, lender, unsuccessful]
    outcomes = _process_friend_loans({a["id"]: a for a in agents}, agents, {})
    assert outcomes == {1: "paid", 3: "unmet"}
    assert 0 < borrower["economy"]["friend_debts"]["2"] < 10


def test_invalid_prices_leave_distribution_available_and_composite_missing():
    rows = [
        {
            "agent_id": 1,
            "household": None,
            "disposable": 20,
            "rent": 0,
            "renter": False,
            "expense": 10,
            "employed": True,
            "aid": None,
        }
    ]
    row = FinanceWindow().observe(30, 30, rows, 0)
    assert row["economy"]["value"] is None and row["economy"]["real_income"] is None
    assert row["inequality"]["value"] == 40 and row["housing"] is None


def test_staying_at_clinic_after_long_trip_does_not_erase_travel_time():
    from gaworld.city.indicators_plugin import CityIndicatorsPlugin
    from gaworld.kernel import build_kernel

    ctx = build_kernel({}, load_entry_points=False)
    plugin = CityIndicatorsPlugin()
    plugin.setup(ctx)
    hook = {
        "agent": {"id": 1},
        "activity": "就医",
        "city_map": {"nodes": {"clinic": {"category": "medical"}}},
    }
    for status, minutes in [("departed", 55), ("in_transit", 55), ("stationary", 0)]:
        plugin.moved(
            {
                **hook,
                "movement": {"target_location": "clinic", "travel": {"status": status, "minutes": minutes}},
            }
        )
    assert plugin.services["medical"] == {1: False}
