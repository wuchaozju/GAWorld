"""Actions must execute physically and settle only their actual intervals."""

import json

import pytest


def world():
    return {
        "agent:a": {"agent_id": "a", "location_id": "home", "account_id": "a", "active_action_id": None},
        "agent:b": {"agent_id": "b", "location_id": "home", "account_id": "b", "active_action_id": None},
        "location:home": {"capacity": 2, "type": "home", "occupants": ["a", "b"], "incoming": {}},
        "location:work": {"capacity": 1, "type": "work", "occupants": [], "incoming": {}},
        "account:a": {"balance_minor": 10000, "reserved_minor": 0, "credit_limit_minor": 0},
        "account:b": {"balance_minor": 10000, "reserved_minor": 0, "credit_limit_minor": 0},
        "account:external": {"balance_minor": 1000000, "reserved_minor": 0, "credit_limit_minor": 0},
        "edge:out": {"from_id": "home", "to_id": "work", "duration_s": 600, "fare_minor": 100, "open": True},
        "edge:back": {"from_id": "work", "to_id": "home", "duration_s": 600, "fare_minor": 100, "open": True},
        "meta:rules": {
            "activities": {
                "sleep": {"locations": ["home"]},
                "wait": {"locations": ["home", "work"]},
                "work_or_study": {"locations": ["work"], "wage_per_hour_minor": 101},
                "meal": {"locations": ["home"], "cost_minor": 100},
            },
            "external_account_id": "external",
        },
        "meta:time": {"sim_time_s": 0},
    }


def setup(tmp_path):
    from gaworld.human_behavior.execution import WorldExecutor
    from gaworld.human_behavior.storage import Store
    from gaworld.kernel import build_kernel

    store = Store.create(tmp_path / "state.sqlite", world())
    ctx = build_kernel({"records": {"output_dir": str(tmp_path / "records")}}, load_entry_points=False)
    return WorldExecutor(ctx, store), store


def advance(executor, time):
    executor.clock.advance_seconds(time, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")


def test_travel_reserves_destination_and_never_teleports(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent, HBEError

    ex, store = setup(tmp_path)
    trip = ActionIntent("trip", "a", "commute", "work", 600, route_id="out", cost_minor=100)
    ex.start(trip)
    assert store.get("agent:a")["location_id"] == "edge:out"
    with pytest.raises(HBEError, match="CAPACITY"):
        ex.start(ActionIntent("second", "b", "commute", "work", 600, route_id="out", cost_minor=100))
    advance(ex, 300)
    with pytest.raises(HBEError, match="IN_TRANSIT"):
        ex.interrupt("trip", "road-closed")
    advance(ex, 600)
    receipt = ex.complete("trip")
    assert store.get("agent:a")["location_id"] == "work"
    assert ex.complete("trip") == receipt
    assert store.get("account:a")["balance_minor"] == 9900
    assert store.get("account:a")["reserved_minor"] == 0
    store.close()


def test_work_interruption_invalidates_completion_and_pays_elapsed_only(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent

    ex, store = setup(tmp_path)
    ex.start(ActionIntent("trip", "a", "commute", "work", 600, route_id="out", cost_minor=100))
    advance(ex, 600)
    ex.complete("trip")
    ex.start(ActionIntent("work", "a", "work_or_study", "work", 3600))
    advance(ex, 2400)
    receipt = ex.interrupt("work", "obligation")
    assert store.get("account:a")["balance_minor"] == 9950  # floor(101 * 1/2)
    assert store.get("action:work")["remaining_s"] == 1800
    advance(ex, 4200)
    assert ex.complete("work") == receipt
    assert store.get("account:a")["balance_minor"] == 9950
    assert not store.contains("queue:complete:work")
    store.close()


def test_settlement_partition_invariance(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent

    balances = []
    for name, pieces in (("whole", [4200]), ("split", [601, 900, 2400, 3600, 4200])):
        folder = tmp_path / name
        folder.mkdir()
        ex, store = setup(folder)
        ex.start(ActionIntent("trip", "a", "commute", "work", 600, route_id="out", cost_minor=100))
        advance(ex, 600)
        ex.complete("trip")
        ex.start(ActionIntent("work", "a", "work_or_study", "work", 3600))
        for time in pieces:
            advance(ex, time)
            ex.settle("work")
        ex.complete("work")
        balances.append(store.get("account:a")["balance_minor"])
        assert sum(v["balance_minor"] for v in store.snapshot("account:").values()) == 1020000
        store.close()
    assert balances == [10001, 10001]


def test_invalid_intent_is_pure_and_observation_hides_other_agents(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent, HBEError

    ex, store = setup(tmp_path)
    before = store.snapshot()
    with pytest.raises(HBEError, match="LOCATION"):
        ex.start(ActionIntent("bad", "a", "work_or_study", "work", 3600))
    assert store.snapshot() == before
    obs = ex.observe("a")
    assert "b" not in obs and "accounts" not in obs
    with pytest.raises(TypeError):
        obs["self"]["location_id"] = "work"
    assert store.snapshot() == before
    store.close()


def test_action_id_cannot_overwrite_another_agents_decision(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.storage import Store

    with Store.create(tmp_path / "state.sqlite", build_fixture(2, 1, 7)) as store:
        ctx, ex = assemble(store, tmp_path)
        before = {
            key: value
            for key, value in store.snapshot("queue:").items()
            if value.get("kind") == "decision" and value.get("agent_id") == "a0001"
        }
        ex.start(ActionIntent("decision-a0001", "a0000", "sleep", "home0", 60))
        assert all(store.get(key) == value for key, value in before.items())
        assert any(e.get("kind") == "complete" for e in store.snapshot("queue:").values())
        ctx.recorder.close()


def test_completion_exactly_at_horizon_settles_reward_and_releases(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble, drive
    from gaworld.human_behavior.storage import Store

    state = build_fixture(1, 1, 7)
    state["meta:simulation"]["horizon_s"] = 60
    state["meta:rules"]["activities"]["sleep"]["reward_minor"] = 10
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, ex = assemble(store, tmp_path)
        ex.start(ActionIntent("end", "a0000", "sleep", "home0", 60, reward_minor=10))
        drive(store, tmp_path, {})
        report = json.loads((tmp_path / "time_use.json").read_text(encoding="utf-8"))
        assert all(row["residents"] == 0 for row in report["rows"])
        assert store.get("action:end")["status"] == "completed"
        assert store.get("action:end")["reward_paid"] == 10
        assert store.get("account:external")["reserved_minor"] == 0
        assert store.get("agent:a0000")["active_action_id"] is None
        ctx.recorder.close()


@pytest.mark.parametrize(
    "activity",
    [
        "sleep",
        "personal_care",
        "meal",
        "work_or_study",
        "commute",
        "housework",
        "care",
        "shopping",
        "leisure",
        "social",
        "wait",
    ],
)
def test_all_p1_activities_execute_real_intervals(tmp_path, activity):
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.history import audit_history
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.storage import Store

    state = build_fixture(2, 1, 21, disruption=False)
    agent = state["agent:a0001"]
    place = "work" if activity == "work_or_study" else "shop" if activity == "shopping" else "home0"
    if place != "home0":
        state["location:home0"]["occupants"].remove("a0001")
        state["location:" + place]["occupants"].append("a0001")
        agent["location_id"] = place
    with Store.create(tmp_path / "db", state) as s:
        ctx, ex = assemble(s, tmp_path)
        destination = "work" if activity == "commute" else place
        fee = (
            200 if activity == "commute" else state["meta:rules"]["activities"][activity].get("cost_minor", 0)
        )
        ex.start(
            ActionIntent(
                "activity",
                "a0001",
                activity,
                destination,
                900,
                cost_minor=fee,
                route_id="home0-work-main" if activity == "commute" else None,
            )
        )
        advance(ex, 900)
        ex.complete("activity")
        episode = next(iter(s.snapshot("episode:").values()))
        assert episode["activity"] == activity and episode["end_s"] - episode["start_s"] == 900
        assert not audit_history(s.events())
        ctx.recorder.close()
