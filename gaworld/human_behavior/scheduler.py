"""Durable phase separation and deterministic same-time resource arbitration."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from .boundaries import close_day, project_day, settle_day
from .config import DEFAULTS
from .contracts import ActionIntent, HBEError, digest, integer
from .execution import WorldExecutor
from .observations import CANDIDATE_VERSION, candidates
from .storage import atomic_json

SCHEDULER_VERSION = "hbe-scheduler-v1"
FAIRNESS_VERSION = "hbe-fairness-v1"
RECOVERABLE = frozenset(
    {
        "INTENT_INVALID",
        "CAPACITY_EXCEEDED",
        "ROUTE_CLOSED",
        "NO_FEASIBLE_ACTION",
        "BUDGET_EXHAUSTED",
        "VENUE_CLOSED",
        "STALE_OBSERVATION",
        "PERMISSION_DENIED",
        "ROLE_FORBIDDEN",
    }
)


def _coordinates(event: dict) -> tuple[int, int, int]:
    values = tuple(integer(event.get(key), key) for key in ("time_s", "microstep", "phase"))
    if values[2] > 4:
        raise HBEError("SCHEMA_UNSUPPORTED", "event phase must be 0..4")
    return values  # type: ignore[return-value]


def queue_event(event: dict, current: dict, max_microsteps: int = 100) -> dict:
    """Schedule relative to the current phase, never back into elapsed time."""
    now, microstep, phase = _coordinates(current)
    when, _, target_phase = _coordinates(event)
    if when < now:
        raise HBEError("TIME_INVALID", "cannot schedule into the past")
    target_microstep = 0 if when > now else microstep + int(target_phase < phase)
    if target_microstep >= max_microsteps:
        raise HBEError("MICROSTEP_LIMIT", f"timestamp {now}, microstep {target_microstep}")
    return event | {"microstep": target_microstep}


class EventScheduler:
    """One queue item, one atomic business/queue/cursor transaction per step."""

    def __init__(
        self,
        executor: WorldExecutor,
        *,
        seed: int,
        max_microsteps: int = 100,
        diagnostic_path: Path | None = None,
        horizon: int | None = None,
    ) -> None:
        integer(max_microsteps, "max_microsteps_per_timestamp", 1)
        if max_microsteps > 100:
            raise HBEError("CONFIG_INVALID", "max_microsteps_per_timestamp exceeds 100")
        self.executor = executor
        self.store = executor.store
        self.seed = seed
        self.max_microsteps = max_microsteps
        self.diagnostic_path = diagnostic_path
        self.horizon = horizon
        self.current: dict | None = None
        executor.commit_hook = self.prepare

    def next_event(self) -> tuple[str, dict] | None:
        item = self.store.next_event()
        if item is not None and self.horizon is not None and item[1]["time_s"] >= self.horizon:
            item = self.store.terminal_event(self.horizon)
        if item is None or item[1]["phase"] != 3:
            return item
        event = item[1]
        # Select one indexed winner, not an entire batch on every start.
        return self.store.next_start(event["time_s"], event["microstep"])

    def prepare(self, changes: dict, payload: dict) -> tuple[dict, dict]:
        if self.current is None:
            if not self.store.contains("meta:scheduler"):
                return changes, payload
            cursor = self.store.get("meta:scheduler")
            now = self.executor.clock.sim_time_s
            if now > cursor["time_s"]:
                cursor = cursor | {"time_s": now, "microstep": 0, "phase": 1}
            return {
                key: queue_event(value, cursor, self.max_microsteps)
                if key.startswith("queue:") and value is not None
                else value
                for key, value in changes.items()
            }, payload
        changes = dict(changes)
        for key, value in changes.items():
            if key.startswith("queue:") and value is not None:
                changes[key] = queue_event(value, self.current, self.max_microsteps)
        changes.setdefault(self.current["queue_id"], None)
        changes["meta:scheduler"] = self.current
        return changes, payload | {"scheduler": self.current}

    def _wait(self, agent_id: str, reason: str) -> ActionIntent:
        agent = self.store.get(f"agent:{agent_id}")
        now = self.executor.clock.sim_time_s
        return ActionIntent(
            f"{agent_id}-{now}-wait",
            agent_id,
            "wait",
            agent["location_id"],
            60,
            decision_mode="fallback",
            reason_code=reason,
        )

    def _decide(self, event: dict, propose: Callable[[Mapping[str, Any], int], ActionIntent]) -> None:
        agent_id = event["agent_id"]
        observation = self.executor.observe(agent_id)
        try:
            intent = propose(observation, self.seed)
        except HBEError as exc:
            if exc.code not in RECOVERABLE:
                raise
            intent = self._wait(agent_id, exc.code)
        if intent.agent_id != agent_id:
            raise HBEError("INTENT_INVALID", "decision actor differs from queue actor")
        now = self.executor.clock.sim_time_s
        waiting_since = observation["self"].get("waiting_since_s")
        waiting_since = now if waiting_since is None else waiting_since
        integer(waiting_since, "waiting_since_s")
        if waiting_since > now:
            raise HBEError("TIME_INVALID", "waiting starts in the future")
        expected = {f"agent:{agent_id}": observation["self"]["version"]}
        if intent.route_id is not None:
            expected[f"edge:{intent.route_id}"] = observation["routes"][f"edge:{intent.route_id}"]["version"]
        intent = replace(intent, expected_versions=expected)
        pending = {
            "kind": "start",
            "time_s": now,
            "microstep": 0,
            "phase": 3,
            "sequence": int(digest([self.seed, now, agent_id, FAIRNESS_VERSION])[:12], 16),
            "urgency": intent.urgency,
            "waiting_since_s": waiting_since,
            "intent": intent.record(),
            "observation_hash": observation["observation_id"],
            "fairness_version": FAIRNESS_VERSION,
        }
        usage_key = f"meta:usage:{agent_id}"
        usage = (
            self.store.get(usage_key)
            if self.store.contains(usage_key)
            else {"day_index": now // 86400, "decisions": 0, "model_requests": 0, "invitations": 0}
        )
        usage["decisions"] += 1
        changes: dict[str, dict | None] = {f"queue:start:{agent_id}": pending, usage_key: usage}
        decision_key = f"queue:decision:{agent_id}"
        if event.get("kind") == "resume" and self.store.contains(decision_key):
            changes[decision_key] = None
        from .routing import RoutingPolicy

        policy_evidence = {}
        if isinstance(propose, RoutingPolicy):
            policy_evidence = propose.evidence()
            changes.update(propose.state_changes)
        self.executor._commit(
            f"propose:{intent.intent_id}",
            "IntentProposed",
            changes,
            {
                "intent": intent.record(),
                "observation_hash": observation["observation_id"],
                "candidate_set_version": CANDIDATE_VERSION,
                "candidates": policy_evidence["candidates"]
                if "candidates" in policy_evidence
                else candidates(observation),
                "trigger_ids": list(observation.get("visible_event_ids", ()))
                + ([event["causation_event_id"]] if event.get("causation_event_id") else []),
                "visibility_policy_version": observation["visibility_policy_version"],
                "policy_version": "hbe-routine-v1",
                "rng_key": [self.seed, agent_id, now],
                "model_call_refs": [],
                **policy_evidence,
            },
        )

    def step(
        self,
        propose: Callable[[Mapping[str, Any], int], ActionIntent],
        *,
        item: tuple[str, dict] | None = None,
    ) -> None:
        if item is None:
            item = self.next_event()
        if item is None:
            return
        key, event = item
        cursor = self.store.get("meta:scheduler") if self.store.contains("meta:scheduler") else None
        try:
            when, microstep, phase = _coordinates(event)
            if microstep >= self.max_microsteps:
                raise HBEError("MICROSTEP_LIMIT", f"timestamp {when}, microstep {microstep}")
            if cursor is not None and (when, microstep, phase) < _coordinates(cursor):
                raise HBEError("EVENT_ORDER_INVALID", key)
            if (
                event["kind"] != "p3"
                and {
                    "needs_check": 1,
                    "complete": 0,
                    "day_settle": 0,
                    "day_boundary": 0,
                    "day_projection": 4,
                    "external": 1,
                    "decision": 2,
                    "start": 3,
                    "resume": 2,
                }.get(event["kind"])
                != phase
            ):
                raise HBEError("SCHEMA_UNSUPPORTED", "queue kind and phase disagree")
            self.executor.clock.advance_seconds(
                when,
                epoch=DEFAULTS["simulation"]["epoch"],
                timezone=DEFAULTS["simulation"]["timezone"],
            )
            self.current = {
                "time_s": when,
                "microstep": microstep,
                "phase": phase,
                "sequence": event["sequence"],
                "queue_id": key,
                "scheduler_version": SCHEDULER_VERSION,
            }
            if event.get("causation_event_id"):
                self.current["causation_event_id"] = event["causation_event_id"]
            if event["kind"] == "p3":
                from .p3 import coordinate

                coordinate(self.executor, event)
            elif event["kind"] == "needs_check":
                from .dynamics import check_needs

                check_needs(self.executor, event)
            elif event["kind"] == "complete":
                self.executor.complete(event["action_id"])
            elif event["kind"] == "day_settle":
                settle_day(self.executor, event)
            elif event["kind"] == "day_boundary":
                close_day(self.executor, event)
            elif event["kind"] == "day_projection":
                project_day(self.executor, event)
            elif event["kind"] == "external":
                edge_key = f"edge:{event['edge_id']}"
                edge = self.store.get(edge_key) | {"open": event["open"]}
                self.executor._commit(
                    f"external:{key}",
                    "ExternalChange",
                    {
                        edge_key: edge,
                        "meta:visible_events": {"event_ids": [f"e-{self.store.commit_index() + 1}"]},
                    },
                    {
                        "edge_id": event["edge_id"],
                        "open": event["open"],
                        "change_id": key,
                        "target_ids": [edge_key],
                        "rule_patch": {"open": event["open"]},
                        "effective_interval": [when, None],
                        "visibility_rule": "public-at-effective-time",
                    },
                )
            elif event["kind"] == "resume":
                intent = ActionIntent.from_record(event["intent"])
                self._decide(event | {"agent_id": intent.agent_id}, lambda *_: intent)
            elif event["kind"] == "decision":
                self._decide(event, propose)
            else:
                intent = ActionIntent.from_record(event["intent"])
                try:
                    self.executor.start(intent, observation_hash=event["observation_hash"])
                except HBEError as exc:
                    if exc.code not in RECOVERABLE:
                        raise
                    if intent.decision_mode == "fallback" and intent.activity == "wait":
                        raise HBEError("INVARIANT_VIOLATION", "legal wait rejected") from exc
                    count = event.get("retry_count", 0)
                    observation = self.executor.observe(intent.agent_id)
                    retry = self._wait(intent.agent_id, exc.code)
                    retry_evidence: dict = {}
                    retry_changes: dict = {}
                    if count < 2:
                        try:
                            candidate = propose(observation, self.seed)
                            if candidate.agent_id != intent.agent_id:
                                raise HBEError("INTENT_INVALID", "retry actor differs from requested actor")
                            expected = {f"agent:{intent.agent_id}": observation["self"]["version"]}
                            if candidate.route_id:
                                expected[f"edge:{candidate.route_id}"] = observation["routes"][
                                    f"edge:{candidate.route_id}"
                                ]["version"]
                            retry = replace(
                                candidate,
                                intent_id=f"{intent.agent_id}-{when}-retry{count + 1}",
                                expected_versions=expected,
                            )
                            from .routing import RoutingPolicy

                            if isinstance(propose, RoutingPolicy):
                                retry_evidence = propose.evidence()
                                retry_changes = propose.state_changes
                        except HBEError as retry_error:
                            if retry_error.code not in RECOVERABLE:
                                raise
                    pending = event | {
                        "intent": retry.record(),
                        "observation_hash": observation["observation_id"],
                        "retry_count": count + 1,
                        "urgency": retry.urgency,
                    }
                    self.executor._commit(
                        f"reject:{intent.intent_id}:{count}",
                        "ActionRejected",
                        {key: pending, **retry_changes},
                        {
                            "intent_id": intent.intent_id,
                            "agent_id": intent.agent_id,
                            "reason_codes": [exc.code],
                            "retry_count": count,
                            **({"retry_intent": retry.record(), **retry_evidence} if retry_evidence else {}),
                        },
                    )
                    return
            # A redelivered terminal action returns its original receipt. The
            # queue delivery still needs its own durable consumption and cursor.
            if self.store.contains(key) and self.store.get(key) == event:
                delivery_head = self.store.commit_index()
                self.executor._commit(
                    f"consume:{key}:{delivery_head}:{digest(event)}",
                    "DuplicateEventIgnored",
                    {key: None},
                    {"queue_id": key, "kind": event["kind"]},
                )
        except HBEError as exc:
            if self.diagnostic_path is not None:
                atomic_json(
                    self.diagnostic_path,
                    {
                        "code": exc.code,
                        "detail": str(exc),
                        "queue_id": key,
                        "event": event,
                        "cursor": cursor,
                        "head": self.store.head(),
                    },
                )
            raise
        finally:
            self.current = None
