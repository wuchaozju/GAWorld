"""Four recovery choices preserve actual work and never promise future resources."""

import pytest

from gaworld.human_behavior.contracts import ActionIntent, HBEError
from tests.test_hbe_execution import advance, setup


def test_validation_has_no_side_effect_and_returns_requirements(tmp_path):
    ex, s = setup(tmp_path)
    before = s.head(), s.snapshot()
    intent = ActionIntent("trip", "a", "commute", "work", 600, route_id="out", cost_minor=100)
    result = ex.validate(intent, ex.observe("a"))
    assert result["valid"] and result["reservation_requirements"]
    assert (s.head(), s.snapshot()) == before
    invalid = ex.observe("b")
    assert ex.validate(intent, invalid)["reason_codes"] == ["IDENTITY_MISMATCH"]
    s.close()


def test_postpone_resume_uses_remaining_work_and_new_action(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    ex, s = setup(tmp_path)
    ex.start(ActionIntent("sleep", "a", "sleep", "home", 1000))
    advance(ex, 250)
    receipt = ex.recover("sleep", "postpone", "r1", resume_at_s=500)
    assert ex.recover("sleep", "postpone", "r1", resume_at_s=500) == receipt
    assert s.get("action:sleep")["remaining_s"] == 750
    assert s.get("account:a")["reserved_minor"] == 0
    assert s.get("queue:resume:r1")["time_s"] == 500
    assert not s.contains("queue:complete:sleep")
    # Other test-world agents have no routine queues; delivery is the deferred continuation.
    scheduler = EventScheduler(ex, seed=21)
    for _ in range(4):
        scheduler.step(lambda *_: None)
    resumed = s.get("action:resume-r1")
    assert resumed["resume_of"] == "sleep" and resumed["end_s"] - resumed["start_s"] == 750
    assert s.get("action:sleep")["status"] == "interrupted"
    assert s.get("action:sleep")["resumed_by"] == "resume-r1"
    advance(ex, 1250)
    ex.complete("resume-r1")
    episodes = s.snapshot("episode:")
    assert sum(e["end_s"] - e["start_s"] for e in episodes.values() if e["activity"] == "sleep") == 1000
    assert sum(e["end_s"] - e["start_s"] for e in episodes.values()) == 1250
    s.close()


def test_persist_cancel_substitute_and_transit_rules(tmp_path):
    ex, s = setup(tmp_path)
    ex.start(ActionIntent("sleep", "a", "sleep", "home", 1000))
    advance(ex, 200)
    ex.recover("sleep", "persist", "keep")
    assert s.get("action:sleep")["status"] == "started"
    replacement = ActionIntent("replacement", "a", "meal", "home", 300, cost_minor=100)
    ex.recover("sleep", "substitute", "replace", replacement=replacement)
    assert s.get("action:sleep")["status"] == "interrupted"
    assert s.get("queue:resume:replace")["intent"]["intent_id"] == "replacement"
    # Cancellation records elapsed work and releases all funds.
    ex.start(ActionIntent("meal", "b", "meal", "home", 400, cost_minor=100))
    advance(ex, 300)
    ex.recover("meal", "cancel", "cancel")
    assert s.get("action:meal")["status"] == "cancelled"
    assert s.get("account:b")["reserved_minor"] == 0
    ex.start(ActionIntent("trip", "b", "commute", "work", 600, route_id="out", cost_minor=100))
    with pytest.raises(HBEError, match="IN_TRANSIT"):
        ex.recover("trip", "cancel", "bad")
    assert s.get("agent:b")["location_id"] == "edge:out"
    s.close()


def test_refund_price_change_and_partitioned_settlement(tmp_path):
    from gaworld.human_behavior.history import audit_history

    ex, s = setup(tmp_path)
    rules = s.get("meta:rules")
    rules["activities"]["meal"]["cost_per_hour_minor"] = 101
    s.commit("rate", "RuleChanged", 0, {"meta:rules": rules})
    ex.start(ActionIntent("paid", "a", "meal", "home", 7200, cost_minor=100))
    advance(ex, 1800)
    ex.settle("paid")
    receipt = ex.refund("paid", 30, "partial")
    assert ex.refund("paid", 30, "partial") == receipt
    rules = s.get("meta:rules")
    rules["activities"]["meal"]["cost_per_hour_minor"] = 999
    s.commit("new-rate", "RuleChanged", 1800, {"meta:rules": rules})
    advance(ex, 3600)
    ex.settle("paid")
    advance(ex, 7200)
    ex.complete("paid")
    assert s.get("account:a")["balance_minor"] == 10000 - 302 + 30
    assert s.get("account:a")["reserved_minor"] == 0
    ex.refund("paid", 20, "after-complete")
    with pytest.raises(HBEError):
        ex.refund("paid", 300, "over-refund")
    assert not audit_history(s.events())
    s.close()


def test_external_same_timestamp_cancel_respects_durable_phase(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    ex, s = setup(tmp_path)
    s.commit(
        "queue",
        "Test",
        0,
        {
            "queue:decision:a": {
                "kind": "decision",
                "time_s": 0,
                "microstep": 0,
                "phase": 2,
                "sequence": 0,
                "agent_id": "a",
            }
        },
    )
    scheduler = EventScheduler(ex, seed=21)

    def policy(*_):
        return ActionIntent("sleep", "a", "sleep", "home", 1000)

    scheduler.step(policy)
    scheduler.step(policy)
    ex.recover("sleep", "cancel", "cancel")
    scheduler.step(lambda *_: ActionIntent("next", "a", "sleep", "home", 100))
    assert s.get("queue:start:a")["microstep"] == 1
    s.close()


def test_cancel_postponement_wait_cancels_deferred_continuation(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    ex, s = setup(tmp_path)
    ex.start(ActionIntent("sleep", "a", "sleep", "home", 1000))
    advance(ex, 250)
    ex.recover("sleep", "postpone", "r1", resume_at_s=500)
    scheduler = EventScheduler(ex, seed=21)
    scheduler.step(lambda *_: None)
    advance(ex, 350)
    ex.recover("wait-r1", "cancel", "cancel")
    assert not s.contains("queue:resume:r1")
    ex.start(ActionIntent("other", "a", "sleep", "home", 1000))
    assert s.get("agent:a")["active_action_id"] == "other"
    s.close()


def test_retry_cannot_change_actor(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    ex, s = setup(tmp_path)
    s.commit(
        "queue",
        "Test",
        0,
        {
            "queue:decision:a": {
                "kind": "decision",
                "time_s": 0,
                "microstep": 0,
                "phase": 2,
                "sequence": 0,
                "agent_id": "a",
            }
        },
    )
    scheduler = EventScheduler(ex, seed=21)
    scheduler.step(lambda *_: ActionIntent("bad", "a", "meal", "home", 60, cost_minor=999))
    scheduler.step(lambda *_: ActionIntent("wrong-actor", "b", "meal", "home", 60, cost_minor=100))
    scheduler.step(lambda *_: None)
    assert s.get("agent:b")["active_action_id"] is None
    assert s.get("agent:a")["active_action_id"] is not None
    s.close()


def test_history_rejects_wrong_payer(tmp_path):
    from gaworld.human_behavior.history import audit_history

    ex, s = setup(tmp_path)
    changes, payload = ex._prepare_start(ActionIntent("meal", "a", "meal", "home", 60, cost_minor=100))
    changes["action:meal"]["account_key"] = "account:b"
    changes["account:b"] = changes.pop("account:a")
    s.commit("forged", "ActionStarted", 0, changes, payload=payload)
    assert any(e["code"] == "ACCOUNT_OWNERSHIP" for e in audit_history(s.events()))
    s.close()
