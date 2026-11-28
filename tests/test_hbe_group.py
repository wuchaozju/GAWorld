"""Multiparty authorization is checked against the booked people, money and time interval."""

import json
from copy import deepcopy

import pytest

from gaworld.human_behavior.config import resolve
from gaworld.human_behavior.contracts import ActionIntent, HBEError
from gaworld.human_behavior.execution import WorldExecutor
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.history import audit_history
from gaworld.human_behavior.p3 import coordinate, install, invite, respond
from gaworld.human_behavior.runtime import run
from gaworld.human_behavior.storage import Store, replay
from gaworld.kernel import build_kernel


def clock(executor, time_s):
    executor.clock.advance_seconds(time_s, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")


@pytest.mark.parametrize("optional_reply", ["accept", "decline", None])
def test_group_quorum_counter_deadline_money_and_witnesses(tmp_path, optional_reply):
    cfg = resolve(
        {
            "social": {
                "enabled": True,
                "required_participants": 3,
                "optional_participants": 1,
                "honorarium_minor": 90,
            },
            "learning": {"enabled": True},
        }
    )
    fixture = build_fixture(8, 2, 21)
    install(fixture, cfg)
    with Store.create(tmp_path / "state.sqlite", fixture) as store:
        ctx = build_kernel({"records": {"output_dir": str(tmp_path / "records")}}, load_entry_points=False)
        ex = WorldExecutor(ctx, store)
        clock(ex, 66720)
        for a in store.snapshot("agent:").values():
            ex.start(ActionIntent("primary-" + a["agent_id"], a["agent_id"], "leisure", a["home_id"], 1400))
        invite(ex, {"subject": "council", "actor": "a0000"}, ex.p3)

        def meeting():
            return store.get("interaction:council")

        def send(op):
            coordinate(ex, {"subject": "council", "actor": "", "revision": 2, "op": op})

        required, optional = meeting()["required_participants"], meeting()["optional_participants"]
        assert len(required) == 3 and len(optional) == 1
        respond(ex, "council", 1, required[0], "accept")
        respond(ex, "council", 1, required[1], "counter", counter_start_s=66990)
        assert meeting()["start_s"] == 66990 and not meeting()["confirmations"]
        with pytest.raises(HBEError):
            respond(ex, "council", 1, required[2], "accept")
        for person in required:
            respond(ex, "council", 2, person, "accept")
        assert meeting()["status"] == "awaiting_responses"
        if optional_reply:
            respond(ex, "council", 2, optional[0], optional_reply)
        else:
            clock(ex, meeting()["expires_s"])
            send("expire")
        assert meeting()["status"] == "agreed"
        send("reserve")
        booked = required + (optional if optional_reply == "accept" else [])
        assert set(meeting()["action_ids"]) == set(booked)
        held = sum(meeting()["resource_shares"][p] for p in booked)
        assert 0 < held == meeting()["held_minor"]
        clock(ex, meeting()["start_s"])
        send("begin")
        clock(ex, meeting()["start_s"] + meeting()["duration_s"])
        send("finish")
        assert meeting()["paid_minor"] == held and not meeting()["held_minor"]
        assert len(store.snapshot("relation:")) == len(booked) * (len(booked) - 1)
        assert {r["actor"] for r in store.snapshot("memory:").values()} == set(booked)
        for memory in store.snapshot("memory:").values():
            assert set(memory["peers"]) == set(booked) - {memory["actor"]}
        assert not audit_history(store.events())
        assert replay(store.events()) == store.snapshot()
        if optional_reply == "decline":
            # A forged optional refusal cannot end an otherwise agreed invitation.
            stream = deepcopy(list(store.events()))
            refusal = next(
                e
                for e in stream
                if e["event_type"] == "InteractionResponse" and e["payload"]["answer"] == "decline"
            )
            proposal_delta = next(
                d for d in refusal["state_deltas"] if d["entity_id"] == "interaction:council"
            )
            proposal_delta["value"]["status"] = "rejected"
            assert "INTERACTION_RESPONSE_OUTCOME" in {err["code"] for err in audit_history(stream)}


def test_scheduler_negotiates_group_versions_and_exports_actual_episodes(tmp_path):
    folder = tmp_path / "run"
    result = run(
        folder,
        agents=8,
        days=3,
        seed=21,
        config={
            "social": {
                "enabled": True,
                "required_participants": 2,
                "optional_participants": 1,
                "honorarium_minor": 75,
            },
            "learning": {"enabled": True},
        },
    )
    assert result["status"] == "completed"
    report = json.loads((folder / "p3.json").read_text())
    assert any(m["proposal_version"] > 1 for m in report["meetings"])
    assert any(len(e["participants"]) >= 3 for e in report["joint_episodes"])
    assert report["attendances"] == sum(len(e["primary_action_ids"]) for e in report["joint_episodes"])
    with Store(folder / "state.sqlite") as store:
        responses = [e["payload"] for e in store.events() if e["event_type"] == "InteractionResponse"]
    assert report["statements"] == len(responses)
    assert report["counteroffers"] == sum(p["answer"] == "counter" for p in responses) > 0
    assert report["commitments"] == sum(p["answer"] == "accept" for p in responses)
    assert report["current_version_commitments"] == sum(len(m["confirmations"]) for m in report["meetings"])


@pytest.mark.parametrize("frozen_legacy", [False, True])
def test_no_unwitnessed_failed_invitation_learning(tmp_path, frozen_legacy):
    cfg = resolve({"social": {"enabled": True}, "learning": {"enabled": True}})
    fixture = build_fixture(2, 1, 21)
    install(fixture, cfg)
    assert fixture["meta:p3"]["parameter_version"] == "hbe-community-v2"
    if frozen_legacy:
        fixture["meta:p3"]["parameter_version"] = "hbe-community-v1"
    with Store.create(tmp_path / "state.sqlite", fixture) as store:
        ctx = build_kernel({"records": {"output_dir": str(tmp_path / "records")}}, load_entry_points=False)
        ex = WorldExecutor(ctx, store)
        clock(ex, 66720)
        invite(ex, {"subject": "declined", "actor": "a0000"}, ex.p3)
        respond(ex, "declined", 1, "a0000", "decline")
        assert bool(store.get("meta:habits:a0001")["pending"]) == frozen_legacy
        assert not audit_history(store.events())
        if not frozen_legacy:
            stream = list(store.events())
            receipt = stream[-1]
            label = "contact:a0000"
            key = "meta:habits:a0001"
            new = store.get(key)
            source = receipt["event_id"]
            new["pending"] = {source + "|" + label: {"source": source, "label": label, "reward": -2}}
            receipt["state_deltas"].append({"entity_id": key, "value": new})
            assert "UNOBSERVED_LEARNING" in {e["code"] for e in audit_history(stream)}


def test_reserved_optional_withdrawal_keeps_required_meeting_and_releases_fee(tmp_path):
    cfg = resolve(
        {
            "social": {
                "enabled": True,
                "required_participants": 2,
                "optional_participants": 2,
                "honorarium_minor": 90,
            }
        }
    )
    fixture = build_fixture(8, 1, 21)
    install(fixture, cfg)
    with Store.create(tmp_path / "state.sqlite", fixture) as store:
        ctx = build_kernel({"records": {"output_dir": str(tmp_path / "records")}}, load_entry_points=False)
        ex = WorldExecutor(ctx, store)
        clock(ex, 66720)
        for a in store.snapshot("agent:").values():
            ex.start(ActionIntent("primary-" + a["agent_id"], a["agent_id"], "leisure", a["home_id"], 1400))
        invite(ex, {"subject": "council", "actor": "a0000"}, ex.p3)

        def read():
            return store.get("interaction:council")

        def send(op):
            coordinate(ex, {"subject": "council", "actor": "", "revision": 1, "op": op})

        for a in read()["participants"]:
            respond(ex, "council", 1, a, "accept")
        send("reserve")
        original = read()
        absent = next(a for a in original["optional_participants"] if original["resource_shares"][a])
        clock(ex, 66760)
        ex.interrupt("primary-" + absent, "unavailable")
        assert read()["status"] == "reserved"
        assert set(read()["action_ids"]) == set(original["participants"]) - {absent}
        assert read()["held_minor"] == original["held_minor"] - 90
        assert store.get("meta:contacts:" + absent)["slot"] is None
        clock(ex, read()["start_s"])
        send("begin")
        clock(ex, read()["start_s"] + read()["duration_s"])
        send("finish")
        assert not store.snapshot("memory:" + absent + ":") and not store.snapshot("relation:" + absent + ":")
        stream = list(store.events())
        assert not audit_history(stream)
        ending = stream[-1]
        rel = next(d for d in ending["state_deltas"] if d["entity_id"].startswith("relation:"))
        rel["value"]["trust"] = 100
        assert "RELATION_DELTA" in {e["code"] for e in audit_history(stream)}
        ending["state_deltas"].remove(rel)
        memory = next(d for d in ending["state_deltas"] if d["entity_id"].startswith("memory:"))
        ending["state_deltas"].remove(memory)
        assert "MISSING_SOCIAL_EVIDENCE" in {e["code"] for e in audit_history(stream)}
