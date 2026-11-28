"""Application and direct delivery must have matched offers and auditable household choices."""

import json

import pytest

from gaworld.human_behavior.config import resolve
from gaworld.human_behavior.contracts import HBEError


def test_delivery_experiment_records_submissions_separately_from_payments(tmp_path):
    from gaworld.human_behavior.cli import main
    from gaworld.human_behavior.storage import Store

    assert (
        main(
            [
                "experiment",
                "--scenario",
                "subsidy_delivery",
                "--agents",
                "6",
                "--days",
                "1",
                "--output",
                str(tmp_path / "pair"),
            ]
        )
        == 0
    )
    report = json.loads((tmp_path / "pair" / "comparison.json").read_text())
    assert report["valid"] and report["treatment_field"] == "subsidy.delivery"
    direct, application = (report["arms"][arm] for arm in ("control", "treatment"))
    assert direct["grant_uptake"]["eligible"] == application["grant_uptake"]["eligible"] == 2
    assert direct["grant_uptake"]["paid_households"] == 2
    assert direct["grant_uptake"]["submitted"] == 0
    assert application["grant_uptake"]["submitted"] == application["grant_uptake"]["paid_households"] == 1
    assert application["grant_uptake"]["declined"] == 1
    assert report["total_differences"]["paid_minor"] == -800
    with Store(tmp_path / "pair/treatment/state.sqlite") as st:
        events = list(st.events())
        choices = [e for e in events if e["event_type"] == "SubsidyApplicationDecided"]
        assert len(choices) == 2
        for event in choices:
            row = event["payload"]
            assert row["decision"]["actor"] in st.get("household:" + row["household_id"])["member_ids"]
            payments = [
                e
                for e in events
                if e["event_type"] == "SubsidyPaid" and e["payload"]["household_id"] == row["household_id"]
            ]
            assert all(event["commit_index"] < e["commit_index"] for e in payments)
            assert bool(payments) == (row["decision"]["choice"] == "apply")
        assert st.get("meta:grant:household2")["decision"] is None


def test_no_application_payment_before_choice_and_no_duplicate_decisions(tmp_path):
    from gaworld.human_behavior.execution import WorldExecutor
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.history import audit_history
    from gaworld.human_behavior.p3 import claim, install
    from gaworld.human_behavior.p3_grants import decide_application
    from gaworld.human_behavior.storage import Store
    from gaworld.kernel import build_kernel

    fixture = build_fixture(2, 1, 21)
    install(
        fixture,
        resolve(
            {"subsidy": {"enabled": True, "delivery": "application", "opens_s": 18000, "expires_s": 18002}}
        ),
    )
    context = build_kernel({"records": {"output_dir": str(tmp_path / "records")}}, load_entry_points=False)
    with Store.create(tmp_path / "state.sqlite", fixture) as st:
        ex = WorldExecutor(context, st)

        def set_time(now):
            ex.clock.advance_seconds(now, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")

        set_time(17999)
        with pytest.raises(HBEError, match="INTENT_INVALID"):
            decide_application(ex, "household0")
        set_time(18000)
        with pytest.raises(HBEError, match="INTENT_INVALID"):
            claim(ex, "household0")
        receipt = decide_application(ex, "household0")
        assert receipt == decide_application(ex, "household0")
        assert st.get("meta:grant:household0")["paid_minor"] == 0
        set_time(18002)
        with pytest.raises(HBEError, match="INTENT_INVALID"):
            claim(ex, "household0")
        assert not audit_history(st.events())


@pytest.mark.parametrize(
    "patch", [{"delivery": "whatever"}, {"opens_s": -1}, {"opens_s": 17, "expires_s": 17}]
)
def test_grant_terms_reject_invalid_window_or_method(patch):
    with pytest.raises(HBEError):
        resolve({"subsidy": patch})


def test_all_households_eligibility_and_policy_window(tmp_path):
    from gaworld.human_behavior.runtime import run
    from gaworld.human_behavior.storage import Store

    config = {
        "subsidy": {
            "enabled": True,
            "eligibility": "all_households",
            "amount_minor": 300,
            "opens_s": 40000,
            "expires_s": 40003,
        }
    }
    manifest = run(tmp_path / "policy", agents=6, days=1, seed=21, config=config)
    assert manifest["status"] == "completed"
    with Store(tmp_path / "policy/state.sqlite") as st:
        assert not st.get("household:household2")["care_obligations"]
        assert st.get("meta:grant:household2")["paid_minor"] == 300
        assert sum(g["used_minor"] for g in st.snapshot("meta:grant:").values()) == 0
        payments = [e for e in st.events() if e["event_type"] == "SubsidyPaid"]
        assert len(payments) == 3 and all(e["sim_time_s"] == 40000 for e in payments)


def test_forged_household_observation_cannot_authorize_application(tmp_path):
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.history import audit_history
    from gaworld.human_behavior.p3 import install
    from gaworld.human_behavior.storage import Store

    fixture = build_fixture(2, 1, 21)
    install(fixture, resolve({"subsidy": {"enabled": True, "delivery": "application"}}))
    with Store.create(tmp_path / "state.sqlite", fixture) as store:
        key = "meta:grant:household0"
        grant = store.get(key)
        # A well-formed claimed activity differs from the resident's actual idle state.
        decision = {
            "rule": "household-application-v1",
            "actor": grant["representative"],
            "time_s": 18000,
            "action_id": None,
            "activity": "work_or_study",
            "offered_minor": grant["amount_minor"],
            "opportunity_cost_minor": 1200,
            "choice": "decline",
        }
        store.commit(
            "forged",
            "SubsidyApplicationDecided",
            18000,
            {key: grant | {"decision": decision}},
            payload={"household_id": "household0", "decision": decision},
        )
        assert "SUBSIDY_APPLICATION" in {e["code"] for e in audit_history(store.events())}


def test_audit_rejects_extra_grant_credit_and_missing_payment_or_decision(tmp_path):
    from copy import deepcopy

    from gaworld.human_behavior.execution import WorldExecutor
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.history import audit_history
    from gaworld.human_behavior.p3 import claim, install
    from gaworld.human_behavior.p3_grants import decide_application
    from gaworld.human_behavior.storage import Store
    from gaworld.kernel import build_kernel

    state = build_fixture(6, 1, 21)
    install(state, resolve({"subsidy": {"enabled": True, "delivery": "application"}}))
    ctx = build_kernel({"records": {"output_dir": str(tmp_path / "records")}}, load_entry_points=False)
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ex = WorldExecutor(ctx, store)
        ex.clock.advance_seconds(18000, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")
        for hid in ("household0", "household1"):
            decide_application(ex, hid)
        claim(ex, "household0")
        events = list(store.events())
        second = store.get("meta:grant:household1") | {"paid_minor": 800}
    assert not audit_history(events)
    copied = deepcopy(events)
    copied[-1]["state_deltas"].append({"entity_id": "meta:grant:household1", "value": second})
    assert "UNAUTHORIZED_SUBSIDY" in {r["code"] for r in audit_history(copied)}
    for kind, code in (
        ("SubsidyApplicationDecided", "SUBSIDY_APPLICATION"),
        ("SubsidyPaid", "UNAUTHORIZED_SUBSIDY"),
    ):
        idx = next(i for i, e in enumerate(events) if e["event_type"] == kind)
        partial = deepcopy(events[: idx + 1])
        partial[-1]["state_deltas"] = [
            d for d in partial[-1]["state_deltas"] if not d["entity_id"].startswith("meta:grant:")
        ]
        assert code in {r["code"] for r in audit_history(partial)}


def test_missing_eligible_allocation_on_start_settlement_and_refund_fails_audit(tmp_path):
    from copy import deepcopy

    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.execution import WorldExecutor
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.history import audit_history
    from gaworld.human_behavior.p3 import claim, install
    from gaworld.human_behavior.storage import Store
    from gaworld.kernel import build_kernel

    state = build_fixture(2, 1, 21)
    state["meta:rules"]["activities"]["meal"]["cost_per_hour_minor"] = 300
    install(state, resolve({"subsidy": {"enabled": True}}))
    ctx = build_kernel({"records": {"output_dir": str(tmp_path / "records")}}, load_entry_points=False)
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ex = WorldExecutor(ctx, store)

        def advance(t):
            ex.clock.advance_seconds(t, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")

        actor = store.get("agent:a0000")
        advance(18000)
        claim(ex, actor["household_id"])
        ex.start(ActionIntent("meal1", "a0000", "meal", actor["home_id"], 3600, cost_minor=500))
        advance(19800)
        ex.settle("meal1")
        advance(21600)
        ex.complete("meal1")
        ex.refund("meal1", 300, "receipt1")
        events = list(store.events())
    assert not audit_history(events)
    for kind in ("ActionStarted", "ActionSettled", "ActionCompleted", "RefundIssued"):
        idx = next(i for i, e in enumerate(events) if e["event_type"] == kind)
        partial = deepcopy(events[: idx + 1])
        partial[-1]["state_deltas"] = [
            d for d in partial[-1]["state_deltas"] if not d["entity_id"].startswith("meta:grant:")
        ]
        assert "SUBSIDY_USE" in {r["code"] for r in audit_history(partial)}, kind
