"""The P3 integrations must produce independently observable, durable evidence."""

import json

from gaworld.human_behavior.config import resolve
from gaworld.human_behavior.runtime import run
from gaworld.human_behavior.storage import Store, replay


def test_community_compares_statements_promises_and_actual_shared_minutes(tmp_path):
    cfg = {"social": {"enabled": True, "honorarium_minor": 75}, "learning": {"enabled": True}}
    manifest = run(tmp_path / "town", agents=6, days=3, seed=21, config=cfg)
    assert manifest["status"] == "completed"
    root = tmp_path / "town"
    report = json.loads((root / "p3.json").read_text())
    assert report["shared_seconds"] > 0
    assert report["honoraria_paid_minor"] == 75 * report["by_medium"]["remote"] > 0
    assert all(m["held_minor"] == 0 for m in report["meetings"])
    assert len(report["joint_episodes"]) == report["by_status"]["completed"]
    assert report["statements"] >= report["commitments"] >= report["attendances"] > 0
    with Store(root / "state.sqlite") as store:
        assert replay(store.events()) == store.snapshot()
        for interaction in store.snapshot("interaction:").values():
            if interaction["actual_s"]:
                assert interaction["status"] in {"completed", "interrupted"}
                assert set(interaction["confirmations"]) == set(interaction["participants"])
                for agent, action_id in interaction["action_ids"].items():
                    action = store.get(f"action:{action_id}")
                    assert action["agent_id"] == agent
                    assert action["start_s"] <= interaction["start_s"]
                    assert interaction["start_s"] + interaction["actual_s"] <= action["settled_until_s"]
        assert store.snapshot("relation:")
        assert store.snapshot("memory:")
        assert report["learning_updates"] > 0


def test_subsidy_pays_eligible_households_once_and_accounts_balance(tmp_path):
    config = {"subsidy": {"enabled": True, "amount_minor": 800}}
    manifest = run(tmp_path / "city", agents=6, days=2, seed=21, config=config)
    assert manifest["status"] == "completed"
    report = json.loads((tmp_path / "city/p3.json").read_text())["subsidy"]
    assert 0 < report["paid_minor"] == report["claims"] * 800
    assert report["used_minor"] <= report["paid_minor"]
    assert report["household_spending_minor"] > 0
    assert report["eligible"] == report["claims"] == 2
    with Store(tmp_path / "city/state.sqlite") as store:
        assert {g["household_id"] for g in store.snapshot("meta:grant:").values() if g["paid_minor"]} == {
            "household0",
            "household1",
        }
        assert store.get("meta:grant:household2")["used_minor"] == 0
    assert resolve()["social"]["enabled"] is False


def make_executor(folder, *, config, meal_hourly=0):
    from gaworld.human_behavior.execution import WorldExecutor
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.p3 import install
    from gaworld.kernel import build_kernel

    fixture = build_fixture(2, 2, 21)
    fixture["meta:rules"]["activities"]["meal"]["cost_per_hour_minor"] = meal_hourly
    install(fixture, resolve(config))
    store = Store.create(folder / "state.sqlite", fixture)
    context = build_kernel({"records": {"output_dir": str(folder / "records")}}, load_entry_points=False)
    return WorldExecutor(context, store), store


def set_time(ex, when):
    ex.clock.advance_seconds(when, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")


def test_grant_matches_net_settled_expense_after_refund(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.history import audit_history
    from gaworld.human_behavior.p3 import claim

    ex, store = make_executor(tmp_path, config={"subsidy": {"enabled": True}}, meal_hourly=300)
    with store:
        agent = next(iter(store.snapshot("agent:").values()))
        hid = agent["household_id"]
        grant_key = "meta:grant:" + hid
        set_time(ex, 18000)
        receipt = claim(ex, hid)
        assert claim(ex, hid) == receipt
        ex.start(ActionIntent("breakfast", agent["agent_id"], "meal", agent["home_id"], 3600, cost_minor=500))
        assert store.get(grant_key)["used_minor"] == 500
        set_time(ex, 21600)
        ex.complete("breakfast")
        assert store.get(grant_key)["used_minor"] == 800
        ex.refund("breakfast", 650, "return")
        assert store.get(grant_key)["used_minor"] == 150
        assert not audit_history(store.events())


def test_joint_counter_conflict_partial_attendance_and_duplicate_delivery(tmp_path):
    import pytest

    from gaworld.human_behavior.contracts import ActionIntent, HBEError
    from gaworld.human_behavior.history import audit_history
    from gaworld.human_behavior.p3 import coordinate, invite, recent_memories, respond

    ex, store = make_executor(tmp_path, config={"social": {"enabled": True}, "learning": {"enabled": True}})
    with store:
        people = sorted(store.snapshot("agent:").values(), key=lambda a: a["agent_id"])
        a, b = [row["agent_id"] for row in people]
        set_time(ex, 66720)
        for row in people:
            ex.start(
                ActionIntent("primary-" + row["agent_id"], row["agent_id"], "leisure", row["home_id"], 900)
            )

        def send(op, subject, rev):
            coordinate(ex, {"op": op, "subject": subject, "revision": rev, "actor": ""})

        def meeting(subject):
            return store.get("interaction:" + subject)

        invite(ex, {"actor": a, "subject": "first"}, ex.p3)
        first = respond(ex, "first", 1, a, "accept")
        assert respond(ex, "first", 1, a, "accept") == first
        assert meeting("first")["status"] == "awaiting_responses"
        with pytest.raises(HBEError, match="IDEMPOTENCY_CONFLICT"):
            respond(ex, "first", 1, a, "counter")
        respond(ex, "first", 1, b, "counter")
        assert not meeting("first")["confirmations"]
        respond(ex, "first", 2, a, "accept")
        respond(ex, "first", 2, b, "accept")
        send("reserve", "first", 2)
        invite(ex, {"actor": a, "subject": "other"}, ex.p3)
        for person in (a, b):
            respond(ex, "other", 1, person, "accept")
        send("reserve", "other", 1)
        assert meeting("other")["status"] == "cancelled"
        start = meeting("first")["start_s"]
        set_time(ex, start)
        send("begin", "first", 2)
        set_time(ex, start + 70)
        ex.interrupt("primary-" + a, "schedule_change")
        assert meeting("first")["actual_s"] == 70
        assert meeting("first")["status"] == "interrupted"
        assert store.get("relation:" + b + ":" + a)["conflict"] == 1
        for person in (a, b):
            assert store.get("meta:contacts:" + person)["slot"] is None
            assert [m["actual_s"] for m in recent_memories(store, person, start + 70)] == [70]
            assert not recent_memories(store, person, start + 70 + 7 * 86400)
        relations = store.snapshot("relation:")
        send("finish", "first", 2)
        assert relations == store.snapshot("relation:")
        assert not audit_history(store.events())
        store.commit(
            "tamper",
            "InteractionTransition",
            time_s=start + 70,
            changes={
                "interaction:first": meeting("first")
                | {"action_ids": {a: "primary-" + a, b: "primary-" + a}},
                "meta:habits:" + b: store.get("meta:habits:" + b) | {"scores": {"route:never": 90}},
            },
            payload={},
        )
        codes = {e["code"] for e in audit_history(store.events())}
        assert {"INTERACTION_TRANSITION", "UNATTRIBUTED_LEARNING"} <= codes


def test_imported_p3_fixture_hash_and_disabled_config(tmp_path):
    import pytest

    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.inputs import build_files, load_fixture

    source = build_files(tmp_path / "source", agents=2, days=1, seed=21)
    run(
        tmp_path / "on",
        agents=2,
        days=1,
        seed=21,
        config={"social": {"enabled": True}},
        fixture_dir=tmp_path / "source",
    )
    _, metadata = load_fixture(tmp_path / "on")
    assert metadata["source_fixture_hash"] == source["hash"]
    with pytest.raises(HBEError, match="P3 fixture"):
        run(tmp_path / "off", agents=2, days=1, seed=21, fixture_dir=tmp_path / "on")
    assert not (tmp_path / "off").exists()


def test_failed_route_changes_the_next_days_executable_choice(tmp_path):
    from gaworld.human_behavior.boundaries import close_day
    from gaworld.human_behavior.p3 import record
    from gaworld.human_behavior.routine import propose

    ex, store = make_executor(tmp_path, config={"learning": {"enabled": True}})
    with store:
        agent = next(a for a in store.snapshot("agent:").values() if a["occupation"] == "worker")
        who = agent["agent_id"]
        set_time(ex, 9 * 3600)
        preferred = propose(ex.observe(who), 21)
        assert preferred.route_id
        label = "route:" + preferred.route_id
        pending = {}
        for source in ("failure1", "failure2", "failure2", "failure3"):
            record(store, pending, who, source, label, -5)
        ex._commit("inject-costs", "FixtureExperience", pending, {})
        assert len(store.get("meta:habits:" + who)["pending"]) == 3
        set_time(ex, 86400)
        close_day(ex, {"day_index": 1, "time_s": 86400})
        assert store.get("meta:habits:" + who)["scores"][label] == -10
        set_time(ex, 86400 + 9 * 3600)
        assert propose(ex.observe(who), 21).route_id != preferred.route_id


def test_expired_invitation_leaves_no_slot_payment_or_shared_memory(tmp_path):
    import pytest

    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.p3 import coordinate, invite, respond

    ex, store = make_executor(tmp_path, config={"social": {"enabled": True}})
    with store:
        set_time(ex, 66720)
        invite(ex, {"actor": "a0000", "subject": "invitation"}, ex.p3)
        respond(ex, "invitation", 1, "a0000", "accept")
        event = {"op": "expire", "subject": "invitation", "revision": 1, "actor": ""}
        with pytest.raises(HBEError, match="TIME_INVALID"):
            coordinate(ex, event)
        set_time(ex, 66900)
        coordinate(ex, event)
        with pytest.raises(HBEError, match="INTENT_INVALID"):
            respond(ex, "invitation", 1, "a0001", "accept")
        assert store.get("interaction:invitation")["status"] == "expired"
        assert all(v["slot"] is None for v in store.snapshot("meta:contacts:").values())
        assert not store.snapshot("memory:")


def test_experiment_cli_pairs_each_household_once(tmp_path, capsys):
    from gaworld.human_behavior.cli import main

    folder = tmp_path / "trial"
    assert (
        main(
            [
                "experiment",
                "--scenario",
                "household_subsidy",
                "--agents",
                "6",
                "--days",
                "1",
                "--output",
                str(folder),
            ]
        )
        == 0
    )
    report = json.loads((folder / "comparison.json").read_text())
    assert report == json.loads(capsys.readouterr().out.splitlines()[-1])
    differences = report["household_paired_differences"]
    assert set(differences) == {"household0", "household1", "household2"}
    assert differences["household2"]["paid_minor"] == 0
    assert report["total_differences"]["paid_minor"] == 1600
    assert report["claim_rate"] == report["use_rate"] == 1
