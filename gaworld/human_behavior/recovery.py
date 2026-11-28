"""Atomic recovery decisions; deferred intents never reserve future resources."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .execution import WorldExecutor

from .contracts import ActionIntent, HBEError, identifier, integer


def recover(
    executor: WorldExecutor,
    action_id: str,
    choice: str,
    request_id: str,
    *,
    resume_at_s: int | None = None,
    replacement: ActionIntent | None = None,
) -> dict:
    identifier(request_id, "recovery request")
    if choice not in {"persist", "substitute", "postpone", "cancel"}:
        raise HBEError("INTENT_INVALID", "unknown recovery choice")
    request = {
        "action_id": action_id,
        "choice": choice,
        "resume_at_s": resume_at_s,
        "replacement": replacement.record() if replacement else None,
    }
    key = f"recovery:{request_id}"
    prior = executor.store.receipt(key)
    if prior:
        if prior["payload"].get("recovery") != request:
            raise HBEError("IDEMPOTENCY_CONFLICT", request_id)
        return prior
    action = executor.store.get(f"action:{action_id}")
    if action["status"] != "started":
        raise HBEError("INTENT_INVALID", "recovery requires an active action")
    now = executor.clock.sim_time_s
    if choice == "persist":
        if resume_at_s is not None or replacement is not None:
            raise HBEError("INTENT_INVALID", "persist has no replacement")
        return executor._commit(key, "RecoverySelected", {}, {"action_id": action_id, "recovery": request})
    if action["activity"] == "commute":
        raise HBEError("IN_TRANSIT", "continue to safe endpoint before replanning")
    changes: dict[str, dict | None] = {}
    if choice in {"postpone", "substitute"}:
        if choice == "postpone":
            if replacement is not None:
                raise HBEError("INTENT_INVALID", "postpone retains original remaining work")
            when = integer(resume_at_s, "resume_at_s")
            if when <= now or now >= action["end_s"]:
                raise HBEError("TIME_INVALID", "postpone needs a future start and positive remaining work")
            # Resume fees use the current world rules at dispatch; rate locking begins at start.
            rules = executor.store.get("meta:rules")["activities"][action["activity"]]
            intent = ActionIntent(
                f"resume-{request_id}",
                action["agent_id"],
                action["activity"],
                action["destination"],
                action["end_s"] - now,
                cost_minor=rules.get("cost_minor", 0),
                reward_minor=rules.get("reward_minor", 0),
                resume_of=action_id,
                reason_code="RESUME",
            )
        else:
            if (
                replacement is None
                or replacement.agent_id != action["agent_id"]
                or replacement.intent_id == action_id
            ):
                raise HBEError("INTENT_INVALID", "substitute requires a new intent for the same actor")
            when = now if resume_at_s is None else integer(resume_at_s, "resume_at_s")
            if when < now:
                raise HBEError("TIME_INVALID", "replacement in the past")
            intent = replacement
        changes[f"queue:resume:{request_id}"] = {
            "kind": "resume",
            "time_s": when,
            "phase": 2,
            "microstep": 0,
            "sequence": now,
            "intent": intent.record(),
            "recovery_id": request_id,
        }
        if when > now:
            wait = ActionIntent(
                f"wait-{request_id}",
                action["agent_id"],
                "wait",
                action["origin"],
                when - now,
                decision_mode="fallback",
                reason_code="POSTPONED",
                deferred_for=request_id,
            )
            changes[f"queue:start:{action['agent_id']}"] = {
                "kind": "start",
                "time_s": now,
                "phase": 3,
                "microstep": 0,
                "sequence": now,
                "intent": wait.record(),
                "observation_hash": executor.observe(action["agent_id"])["observation_id"],
                "urgency": wait.urgency,
                "waiting_since_s": now,
                "fairness_version": "hbe-fairness-v1",
            }
        # The suspended task owns its next wakeup; no second routine starts in the gap.
        changes[f"queue:decision:{action['agent_id']}"] = None
    if choice == "cancel" and (replacement is not None or resume_at_s is not None):
        raise HBEError("INTENT_INVALID", "cancel has no future intention")
    receipt = executor._finish(
        action_id,
        "cancelled" if choice == "cancel" else "interrupted",
        request_id,
        extra_changes=changes,
        extra_payload={"recovery": request},
        transaction_key=key,
    )
    assert receipt is not None
    return receipt
