"""One-shot household applications in the synthetic grant-delivery experiment."""

from collections.abc import Callable
from typing import Any

from .contracts import HBEError

RULE = "household-application-v1"
# Synthetic reservation values of filling a short online form at this instant,
# expressed in ledger minor units for comparison; these are never cash charges.
APPLICATION_EFFORT = {
    "idle": 100,
    "leisure": 100,
    "wait": 100,
    "housework": 200,
    "meal": 300,
    "social": 300,
    "personal_care": 400,
    "shopping": 400,
    "work_or_study": 1200,
    "sleep": None,
    "commute": None,
    "care": None,
}


def choice(grant: dict, actor: str, action: dict | None, now: int) -> dict:
    activity = action["activity"] if action else "idle"
    effort = APPLICATION_EFFORT[activity]
    return {
        "rule": RULE,
        "actor": actor,
        "time_s": now,
        "action_id": action["action_id"] if action else None,
        "activity": activity,
        "offered_minor": grant["amount_minor"],
        "opportunity_cost_minor": effort,
        "choice": "apply" if effort is not None and grant["amount_minor"] > effort else "decline",
    }


def decide_application(executor: Any, hid: str) -> dict:
    from .p3 import delivery

    store, now = executor.store, executor.clock.sim_time_s
    key = f"application:{hid}"
    receipt = store.receipt(key)
    if receipt:
        return receipt
    grant_key = "meta:grant:" + hid
    grant = store.get(grant_key)
    if (
        grant.get("delivery") != "application"
        or not grant["eligible"]
        or grant["decision"] is not None
        or not grant["opens_s"] <= now < grant["expires_s"]
    ):
        raise HBEError("INTENT_INVALID", "household application outside eligible offer")
    agent = store.get("agent:" + grant["representative"])
    action_id = agent["active_action_id"]
    action = store.get("action:" + action_id) if action_id else None
    decision = choice(grant, agent["agent_id"], action, now)
    changes = {grant_key: grant | {"decision": decision}}
    if decision["choice"] == "apply":
        changes.update(delivery("claim", hid, now))
    return executor._commit(
        key, "SubsidyApplicationDecided", changes, {"household_id": hid, "decision": decision}
    )


def audit_decision(
    event: dict, key: str, old: dict, new: dict, state: dict, active: dict, fail: Callable
) -> None:
    if old.get("decision") == new.get("decision"):
        return
    hid, now, kind = old["household_id"], event["sim_time_s"], event["event_type"]
    household = state["household:" + hid]
    actor = household["member_ids"][0]
    action_id = state["agent:" + actor]["active_action_id"]
    action = active.get("action:" + action_id) if action_id else None
    if (
        kind != "SubsidyApplicationDecided"
        or old.get("delivery") != "application"
        or not old["eligible"]
        or (old.get("eligibility_rule") != "all_households" and not household["care_obligations"])
        or old["representative"] != actor
        or old.get("decision") is not None
        or not old["opens_s"] <= now < old["expires_s"]
        or (action_id and not action)
        or new["decision"] != choice(old, actor, action, now)
        or event["payload"].get("decision") != new["decision"]
        or event["payload"].get("household_id") != hid
    ):
        fail("SUBSIDY_APPLICATION", key)


EXPENSE_EVENTS = {
    "ActionStarted",
    "ActionSettled",
    "ActionCompleted",
    "ActionInterrupted",
    "ActionCancelled",
    "RefundIssued",
}
FROZEN_GRANT_FIELDS = (
    "household_id",
    "account_id",
    "eligible",
    "eligibility_rule",
    "opens_s",
    "expires_s",
    "amount_minor",
    "delivery",
    "representative",
)


def audit_grants(event: dict, changes: dict, state: dict, active: dict, fail: Callable) -> None:
    """Derive all required grant writes from the event and prior state, including missing writes."""
    kind, payload, now = event["event_type"], event["payload"], event["sim_time_s"]
    hid = payload.get("household_id")
    target = "meta:grant:" + hid if isinstance(hid, str) else None
    if kind in {"SubsidyPaid", "SubsidyApplicationDecided"}:
        grant = state.get(target, {})
        new = changes.get(target) or {}
        if kind == "SubsidyApplicationDecided" and (
            not new.get("decision") or grant.get("decision") is not None
        ):
            fail("SUBSIDY_APPLICATION", target or "grants")
        if kind == "SubsidyApplicationDecided" and (new.get("decision") or {}).get("choice") == "apply":
            payout = changes.get(f"queue:p3:claim:{hid}:1:") or {}
            if payout.get("op") != "claim" or payout.get("subject") != hid or payout.get("time_s") != now:
                fail("SUBSIDY_APPLICATION", target or "grants")
        if kind == "SubsidyPaid" and (
            not grant or grant["paid_minor"] != 0 or new.get("paid_minor") != grant["amount_minor"]
        ):
            fail("UNAUTHORIZED_SUBSIDY", target or "grants")

    expense_grant = None
    for action_key, action in changes.items():
        if (
            not action_key.startswith("action:")
            or not action
            or action["activity"] not in {"meal", "shopping"}
        ):
            continue
        actor = state["agent:" + action["agent_id"]]
        key = "meta:grant:" + actor["household_id"]
        old = state.get(key)
        if not old or action["account_key"] != "account:" + old["account_id"]:
            continue
        aid = action["action_id"]
        before = old["allocations"].get(aid, 0)
        if kind == "RefundIssued":
            after = min(before, action["cost_paid"] - action["refunded_minor"])
        elif kind in EXPENSE_EVENTS and old["opens_s"] <= now < old["expires_s"]:
            paid_before = active.get(action_key, {}).get("cost_paid", 0)
            after = before + min(action["cost_paid"] - paid_before, old["paid_minor"] - old["used_minor"])
        else:
            continue
        if after != before:
            if payload.get("action_id") != aid or expense_grant is not None:
                fail("SUBSIDY_USE", key)
            expense_grant = key
            expected_allocation = old["allocations"] | {aid: after}
            expected_use = old["used_minor"] + after - before
            new = changes.get(key) or {}
            if new.get("allocations") != expected_allocation or new.get("used_minor") != expected_use:
                fail("SUBSIDY_USE", key)

    for key, new in changes.items():
        if key.startswith("household:") and state["meta:p3"]["subsidy"]:
            old_house = state.get(key)
            if (
                not old_house
                or not new
                or any(
                    old_house[f] != new[f]
                    for f in ("household_id", "member_ids", "care_obligations", "shared_account_id")
                )
            ):
                fail("SUBSIDY_TERMS", key)
        if not key.startswith("meta:grant:"):
            continue
        old = state.get(key)
        if not old or not new or any(old.get(k) != new.get(k) for k in FROZEN_GRANT_FIELDS):
            fail("SUBSIDY_TERMS", key)
            continue
        if new["paid_minor"] != old["paid_minor"] and (
            kind != "SubsidyPaid"
            or key != target
            or old["paid_minor"]
            or new["paid_minor"] != old["amount_minor"]
        ):
            fail("UNAUTHORIZED_SUBSIDY", key)
        audit_decision(event, key, old, new, state, active, fail)
        if key != expense_grant and (
            old["allocations"] != new["allocations"] or old["used_minor"] != new["used_minor"]
        ):
            fail("SUBSIDY_USE", key)


def uptake(households: dict) -> dict:
    eligible = sum(v["eligible"] for v in households.values())
    submitted = sum(v["application_choice"] == "apply" for v in households.values())
    claimed = sum(v["paid_minor"] > 0 for v in households.values())
    paid = sum(v["paid_minor"] for v in households.values())
    used = sum(v["used_minor"] for v in households.values())
    return {
        "eligible": eligible,
        "paid_households": claimed,
        "submitted": submitted,
        "declined": sum(v["application_choice"] == "decline" for v in households.values()),
        "application_rate": submitted / eligible
        if eligible and any(v["delivery"] == "application" for v in households.values())
        else None,
        "payment_rate": claimed / eligible if eligible else None,
        "use_rate": used / paid if paid else None,
    }
