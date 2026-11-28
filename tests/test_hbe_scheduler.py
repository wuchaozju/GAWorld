"""Staged scheduling, fair competition, and durable decision boundaries."""

import json

import pytest

from gaworld.human_behavior.contracts import ActionIntent, HBEError, digest
from gaworld.human_behavior.envelope import normalized_events
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.runtime import assemble
from gaworld.human_behavior.storage import Store


def test_same_time_back_insertion_and_future_reset():
    from gaworld.human_behavior.scheduler import queue_event

    current = {"time_s": 12, "microstep": 4, "phase": 3, "sequence": 1}
    base = {"time_s": 12, "microstep": 0, "phase": 2, "sequence": 0, "kind": "decision"}
    assert queue_event(base, current)["microstep"] == 5
    assert queue_event(base | {"phase": 3}, current)["microstep"] == 4
    assert queue_event(base | {"phase": 4}, current)["microstep"] == 4
    assert queue_event(base | {"time_s": 13, "microstep": 99}, current)["microstep"] == 0
    with pytest.raises(HBEError, match="TIME_INVALID"):
        queue_event(base | {"time_s": 11}, current)
    with pytest.raises(HBEError, match="MICROSTEP_LIMIT"):
        queue_event(base, current | {"microstep": 99})


def test_all_observations_precede_starts_and_preserve_observed_hash(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    with Store.create(tmp_path / "state.sqlite", build_fixture(2, 1, 21)) as store:
        ctx, ex = assemble(store, tmp_path)
        try:
            scheduler = EventScheduler(ex, seed=21)
            seen = {}

            def propose(observation, seed):
                agent = observation["self"]
                seen[agent["agent_id"]] = observation["observation_id"]
                assert all(a["active_action_id"] is None for a in store.snapshot("agent:").values())
                return ActionIntent(agent["agent_id"], agent["agent_id"], "sleep", "home0", 60)

            scheduler.step(propose)
            scheduler.step(propose)
            assert len(store.snapshot("queue:start:")) == 2
            assert not store.snapshot("action:")
            assert store.get("meta:scheduler")["phase"] == 2
            scheduler.step(propose)
            scheduler.step(propose)
            assert len(store.snapshot("action:")) == 2
            for decision in store.snapshot("decision:").values():
                assert decision["observation_hash"] == seen[decision["intent"]["agent_id"]]
            assert store.get("meta:scheduler")["phase"] == 3
        finally:
            ctx.recorder.close()


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("priority", ["urgent", "waited", "seeded"])
def test_last_seat_arbitration_is_independent_of_insertion(tmp_path, reverse, priority):
    from gaworld.human_behavior.scheduler import EventScheduler

    state = build_fixture(2, 1, 21, disruption=False)
    state["location:work"]["capacity"] = 1
    if priority == "waited":
        state["agent:a0001"]["waiting_since_s"] = 0
    for key, row in state.items():
        if key.startswith("queue:") and row["kind"] == "decision":
            row["time_s"] = 120
    if reverse:
        state = dict(reversed(list(state.items())))
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, ex = assemble(store, tmp_path)
        try:
            scheduler = EventScheduler(ex, seed=21)

            def propose(observation, seed):
                agent_id = observation["agent_id"]
                return ActionIntent(
                    agent_id,
                    agent_id,
                    "commute",
                    "work",
                    900,
                    cost_minor=200,
                    route_id="home0-work-main",
                    urgency=0 if priority == "urgent" and agent_id == "a0001" else 1,
                )

            for _ in range(7):
                scheduler.step(propose)
            winner = next(iter(store.get("location:work")["incoming"].values()))
            expected = (
                "a0001"
                if priority != "seeded"
                else min(
                    ("a0000", "a0001"),
                    key=lambda a: (int(digest([21, 120, a, "hbe-fairness-v1"])[:12], 16), a),
                )
            )
            assert winner == expected
            assert len(store.get("location:work")["incoming"]) == 1
            loser = "a0000" if winner == "a0001" else "a0001"
            action = store.get(f"action:{store.get(f'agent:{loser}')['active_action_id']}")
            assert action["activity"] == "wait"
            assert store.get(f"agent:{loser}")["waiting_since_s"] == 120
        finally:
            ctx.recorder.close()


def test_microstep_limit_leaves_durable_diagnostic(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    state = build_fixture(1, 1, 21, disruption=False)
    state["queue:decision:a0000"]["microstep"] = 100
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, ex = assemble(store, tmp_path)
        try:
            scheduler = EventScheduler(ex, seed=21, diagnostic_path=tmp_path / "scheduler_failure.json")
            with pytest.raises(HBEError, match="MICROSTEP_LIMIT"):
                scheduler.step(lambda *_: pytest.fail("must not make decision"))
            diagnostic = json.loads((tmp_path / "scheduler_failure.json").read_text())
            assert diagnostic["code"] == "MICROSTEP_LIMIT"
            assert diagnostic["event"]["microstep"] == 100
            assert store.contains("queue:decision:a0000")
            assert len(list(store.events())) == 1
        finally:
            ctx.recorder.close()


def test_completion_and_external_change_precede_new_observation(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    state = build_fixture(1, 1, 21, disruption=False)
    state["queue:external:close"] = {
        "kind": "external",
        "time_s": 60,
        "microstep": 0,
        "phase": 1,
        "sequence": 0,
        "edge_id": "home0-work-main",
        "open": False,
    }
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, ex = assemble(store, tmp_path)
        try:
            ex.start(ActionIntent("initial", "a0000", "sleep", "home0", 60))
            scheduler = EventScheduler(ex, seed=21)
            seen = []

            def propose(observation, seed):
                seen.append(observation)
                assert store.get("action:initial")["status"] == "completed"
                assert not observation["routes"]["edge:home0-work-main"]["open"]
                assert observation["self"]["active_action_id"] is None
                return ActionIntent("next", "a0000", "sleep", "home0", 60)

            for _ in range(3):
                scheduler.step(propose)
            assert len(seen) == 1
            assert [e["event_type"] for e in store.events()][-3:] == [
                "ActionCompleted",
                "ExternalChange",
                "IntentProposed",
            ]
            assert store.get("meta:scheduler")["phase"] == 2
        finally:
            ctx.recorder.close()


def test_shared_account_competition_rechecks_funds_at_start(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    state = build_fixture(2, 1, 21, disruption=False)
    state["account:household0"]["balance_minor"] = 500
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, ex = assemble(store, tmp_path)
        try:
            scheduler = EventScheduler(ex, seed=21)

            def propose(observation, seed):
                return ActionIntent(
                    f"{observation['agent_id']}-{observation['sim_time_s']}",
                    observation["agent_id"],
                    "meal",
                    "home0",
                    60,
                    cost_minor=500,
                )

            for _ in range(7):
                scheduler.step(propose)
            assert store.get("account:household0")["balance_minor"] == 0
            assert sorted(a["activity"] for a in store.snapshot("action:").values()) == ["meal", "wait"]
            loser = next(
                d["intent"]["agent_id"]
                for d in store.snapshot("decision:").values()
                if d["intent"]["reason_code"] == "BUDGET_EXHAUSTED"
            )
            for _ in range(6):
                scheduler.step(propose)
            assert store.get(f"agent:{loser}")["waiting_since_s"] == 0
            assert store.get("account:household0")["balance_minor"] == 0
        finally:
            ctx.recorder.close()


@pytest.mark.parametrize("fault_after,phase", [(1, 2), (3, 3)])
def test_crash_with_pending_intents_resumes_identically(tmp_path, fault_after, phase):
    import subprocess
    import sys

    from gaworld.human_behavior.runtime import resume, run

    source, recovered, reference = (tmp_path / p for p in ("source", "recovered", "reference"))
    crash = subprocess.run(
        [
            sys.executable,
            "-m",
            "gaworld.human_behavior",
            "run",
            "--agents",
            "2",
            "--days",
            "1",
            "--seed",
            "21",
            "--output",
            str(source),
            "--fault-after",
            str(fault_after),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert crash.returncode == 77, crash.stdout + crash.stderr
    with Store(source / "state.sqlite") as store:
        assert store.get("meta:scheduler")["phase"] == phase
        assert store.snapshot("queue:start:")
    resume(source, recovered)
    run(reference, agents=2, days=1, seed=21)
    with Store(recovered / "state.sqlite") as a, Store(reference / "state.sqlite") as b:
        assert a.snapshot() == b.snapshot()
        assert normalized_events(a.events()) == normalized_events(b.events())


def test_duplicate_terminal_completion_is_consumed_without_double_settlement(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21, disruption=False)) as store:
        ctx, ex = assemble(store, tmp_path)
        try:
            ex.start(ActionIntent("first", "a0000", "sleep", "home0", 60))
            scheduler = EventScheduler(ex, seed=21)
            scheduler.step(lambda *_: pytest.fail("completion only"))
            balance = store.get("account:household0")
            episodes = store.snapshot("episode:")
            key = "queue:complete:duplicate"
            store.commit(
                "redeliver",
                "Redelivered",
                60,
                {
                    key: {
                        "time_s": 60,
                        "microstep": 0,
                        "phase": 0,
                        "sequence": 1,
                        "kind": "complete",
                        "action_id": "first",
                    }
                },
            )
            scheduler.step(lambda *_: pytest.fail("completion only"))
            assert not store.contains(key)
            assert store.get("account:household0") == balance
            assert store.snapshot("episode:") == episodes
            assert store.get("meta:scheduler")["queue_id"] == key
            delivery = next(e for e in store.events() if e["idempotency_key"] == "redeliver")
            value = delivery["state_deltas"][0]["value"]
            store.commit("redeliver-again", "Redelivered", 60, {key: value})
            scheduler.step(lambda *_: pytest.fail("completion only"))
            assert not store.contains(key)
            assert store.get("account:household0") == balance
            assert store.snapshot("episode:") == episodes
        finally:
            ctx.recorder.close()


def test_closed_venue_rejection_can_wait_in_place(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    state = build_fixture(1, 1, 21, disruption=False)
    state["agent:a0000"]["location_id"] = "work"
    state["location:home0"]["occupants"] = []
    state["location:work"].update(occupants=["a0000"], opening_windows=[[3600, 7200]])
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, ex = assemble(store, tmp_path)
        try:
            scheduler = EventScheduler(ex, seed=21)

            def proposal(*_):
                return ActionIntent("meal", "a0000", "meal", "work", 60, cost_minor=500)

            for _ in range(5):
                scheduler.step(proposal)
            agent = store.get("agent:a0000")
            action = store.get(f"action:{agent['active_action_id']}")
            assert action["activity"] == "wait"
            assert action["end_s"] == 60
            assert agent["location_id"] == "work"
            assert not store.snapshot("queue:start:")
        finally:
            ctx.recorder.close()


def test_backward_phase_cycle_hits_limit_without_partial_commit(tmp_path, monkeypatch):
    from gaworld.human_behavior.scheduler import EventScheduler

    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21, disruption=False)) as store:
        ctx, ex = assemble(store, tmp_path)
        try:
            scheduler = EventScheduler(
                ex, seed=21, max_microsteps=2, diagnostic_path=tmp_path / "failure.json"
            )

            def cycle(intent, **kwargs):
                ex._commit(
                    f"cycle:{intent.intent_id}",
                    "Cycle",
                    {
                        "queue:decision:a0000": {
                            "time_s": 0,
                            "microstep": 0,
                            "phase": 2,
                            "sequence": 0,
                            "kind": "decision",
                            "agent_id": "a0000",
                        }
                    },
                    {},
                )

            monkeypatch.setattr(ex, "start", cycle)

            def propose(*_):
                return ActionIntent(str(store.head()["commit_index"]), "a0000", "sleep", "home0", 60)

            for _ in range(3):
                scheduler.step(propose)
            before = store.snapshot()
            with pytest.raises(HBEError, match="MICROSTEP_LIMIT"):
                scheduler.step(propose)
            assert store.snapshot() == before
            assert store.get("meta:scheduler")["microstep"] == 1
            assert json.loads((tmp_path / "failure.json").read_text())["code"] == "MICROSTEP_LIMIT"
        finally:
            ctx.recorder.close()
