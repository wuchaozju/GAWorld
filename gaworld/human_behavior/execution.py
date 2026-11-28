"""The only HBE writer: validate intentions, reserve, execute and settle."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any

from gaworld.kernel import SimContext

from .contracts import ActionIntent, HBEError, canonical, freeze
from .storage import Store


class WorldExecutor:
    def __init__(self, context: SimContext, store: Store) -> None:
        self.context = context
        self.clock = context.clock
        self.store = store
        self.p3 = store.get("meta:p3") if store.contains("meta:p3") else None
        self.norms_enabled = self.p3 is not None and store.contains("meta:institution:policy")
        self.needs_enabled = store.contains("meta:needs")
        self._route_token: tuple[int, int] | None = None
        self._routes: dict[str, dict] = {}
        self._frozen_routes: Mapping[str, Any] = freeze({})
        self._routes_json = b"{}"
        self._route_versions: dict[str, int] = {}
        self.commit_hook: Callable[[dict, dict], tuple[dict, dict]] | None = None

    def observe(self, agent_id: str) -> Mapping[str, Any]:
        agent = self.store.get(f"agent:{agent_id}")
        own_account = self.store.get(f"account:{agent['account_id']}")
        # Only public route availability, not future external events or private records.
        token = self.store.route_revision()
        if token != self._route_token:
            self._routes = self.store.snapshot("edge:")
            self._frozen_routes = freeze(self._routes)
            self._routes_json = canonical(self._routes).encode()
            self._route_versions = {key: value["version"] for key, value in self._routes.items()}
            self._route_token = token
        observation = {
            "agent_id": agent_id,
            "sim_time_s": self.clock.sim_time_s,
            "self": agent,
            "own_account": own_account,
            "routes": self._routes,
            "activity_rules": self.store.get("meta:rules")["activities"],
            "current_location": {
                key: value
                for key, value in self.store.get(f"location:{agent['location_id']}").items()
                if key in {"type", "opening_windows"}
            }
            if not agent["location_id"].startswith("edge:")
            else {"type": "transit"},
        }
        if self.p3 and self.p3["learning"]:
            observation["learned_scores"] = self.store.get(f"meta:habits:{agent_id}")["scores"]
        if self.norms_enabled:
            from .institutions import view

            observation["local_norm"] = view(self.store, agent_id)
        if self.p3 and self.p3["social"]:
            from .p3 import recent_memories

            observation["social_memories"] = recent_memories(self.store, agent_id, self.clock.sim_time_s)
        if self.needs_enabled:
            from .dynamics import _activity, _thresholds, advance, energy

            physiology = advance(
                self.store.get(f"physiology:{agent_id}"),
                self.clock.sim_time_s,
                _activity(self.store, agent),
                **_thresholds(self.store),
            )
            observation["needs"] = physiology | {"energy": energy(physiology)}
        # Keep the complete original observation and its canonical hash. Only
        # the already-frozen route subtree is shared between observations.
        result = {key: freeze(value) for key, value in observation.items() if key != "routes"}
        result["routes"] = self._frozen_routes
        from .observations import decorate_observation, observation_digest

        result["observation_id"] = observation_digest(observation, self._routes_json)

        result.update(
            decorate_observation(
                self.store,
                observation,
                self.store.run_id,
                self.context.extras.get("human_behavior_world_id", self.store.run_id),
                content_hash=result["observation_id"],
                route_versions=self._route_versions,
            )
        )
        return MappingProxyType(result)

    def _commit(self, key: str, event_type: str, changes: dict[str, dict | None], payload: dict) -> dict:
        if self.p3:
            from .p3 import effects

            effects(self, changes, payload, event_type)
        changes["meta:time"] = {"sim_time_s": self.clock.sim_time_s}
        if self.needs_enabled:
            from .dynamics import prepare_effects

            changes, payload = prepare_effects(self, changes, payload, event_type)
        next_event_id = f"e-{self.store.commit_index() + 1}"
        for entity, value in changes.items():
            if entity.startswith("queue:") and value is not None and "causation_event_id" not in value:
                changes[entity] = value | {"causation_event_id": next_event_id}
        if self.commit_hook is not None:
            changes, payload = self.commit_hook(changes, payload)
        expected = {
            key: value["version"]
            for key, value in changes.items()
            if value is not None and "version" in value
        }
        unchecked = changes.keys() - expected.keys()
        revisions = self.store.entity_revisions(unchecked)
        expected.update((key, revisions.get(key, ("", 0))[1]) for key in unchecked)
        return self.store.commit(
            key, event_type, self.clock.sim_time_s, changes, expected=expected, payload=payload
        )

    def start(self, intent: ActionIntent, *, observation_hash: str | None = None) -> dict:
        prior = self.store.receipt(f"start:{intent.intent_id}")
        if prior:
            if prior["payload"]["intent"] != intent.record():
                raise HBEError("IDEMPOTENCY_CONFLICT", intent.intent_id)
            return prior
        changes, payload = self._prepare_start(intent, observation_hash=observation_hash)
        return self._commit(f"start:{intent.intent_id}", "ActionStarted", changes, payload)

    def validate(self, intent: ActionIntent, snapshot: Mapping | None = None) -> dict:
        """Pure preparation; never reserves, commits, or exposes private balances."""
        return self._validate(intent, snapshot, self.store.get)

    def validate_batch(self, intents: list[ActionIntent], snapshot: Mapping) -> list[dict]:
        """Speculative checks share reads only within this synchronous batch.

        Every preparation receives its own copy. Nothing survives this call,
        and start() always reads the live authoritative entities again.
        """
        cached: dict[str, dict] = {}

        def read(key: str) -> dict:
            if key not in cached:
                cached[key] = self.store.get(key)
            # Preparation changes top-level actor/account fields and the two
            # occupancy collections. Configuration and route fields are read-only.
            value = cached[key].copy()
            if key.startswith("location:"):
                value["occupants"] = value["occupants"].copy()
                value["incoming"] = value["incoming"].copy()
            return value

        return [self._validate(intent, snapshot, read) for intent in intents]

    def _validate(self, intent: ActionIntent, snapshot: Mapping | None, read: Callable[[str], dict]) -> dict:
        try:
            if snapshot is not None and (
                snapshot.get("run_id") != self.store.run_id
                or snapshot.get("agent_id") != intent.agent_id
                or snapshot.get("world_id")
                != self.context.extras.get("human_behavior_world_id", self.store.run_id)
            ):
                raise HBEError("IDENTITY_MISMATCH", "observation belongs to a different actor or run")
            changes, _ = self._prepare_start(
                intent,
                observation_hash=snapshot.get("observation_id") if snapshot is not None else None,
                read=read,
                reservations_only=snapshot is not None and bool(snapshot.get("observation_id")),
            )
            requirements = []
            for key, value in changes.items():
                if key.startswith("account:"):
                    before = read(key)
                    amount = value["reserved_minor"] - before["reserved_minor"]
                    if amount > 0:
                        requirements.append({"resource_id": key, "quantity": amount})
            if intent.activity == "commute":
                requirements.append({"resource_id": f"location:{intent.location_id}", "quantity": 1})
            return {
                "valid": True,
                "reason_codes": [],
                "checked_versions": dict(intent.expected_versions),
                "retryable": False,
                "reservation_requirements": requirements,
            }
        except HBEError as exc:
            return {
                "valid": False,
                "reason_codes": [exc.code],
                "checked_versions": dict(intent.expected_versions),
                "retryable": exc.code
                in {"STALE_OBSERVATION", "BUDGET_EXHAUSTED", "CAPACITY_EXCEEDED", "ROUTE_CLOSED"},
                "reservation_requirements": [],
            }
        except Exception as exc:
            raise HBEError("VALIDATION_ERROR", "unexpected validator failure") from exc

    def _prepare_start(
        self,
        intent: ActionIntent,
        *,
        observation_hash: str | None = None,
        read: Callable[[str], dict] | None = None,
        reservations_only: bool = False,
    ) -> tuple[dict, dict]:
        read = read or self.store.get
        now = self.clock.sim_time_s
        agent_key = f"agent:{intent.agent_id}"
        agent = read(agent_key)
        if agent.get("active_action_id"):
            raise HBEError("BUSY", intent.agent_id)
        for key, version in intent.expected_versions.items():
            if read(key)["version"] != version:
                raise HBEError("STALE_OBSERVATION", key)
        location_key = f"location:{intent.location_id}"
        destination = read(location_key)
        rules = read("meta:rules")
        origin = agent["location_id"]
        if destination["type"] == "home" and agent.get("home_id", intent.location_id) != intent.location_id:
            raise HBEError("PERMISSION_DENIED", "private home requires membership")
        if intent.activity == "work_or_study" and agent.get("occupation", "worker") != "worker":
            raise HBEError("ROLE_FORBIDDEN", "work activity requires worker role")
        changes: dict[str, dict | None] = {}
        if intent.resume_of is not None:
            original = read(f"action:{intent.resume_of}")
            if (
                original["status"] != "interrupted"
                or original.get("resumed_by")
                or original["agent_id"] != intent.agent_id
            ):
                raise HBEError("INTENT_INVALID", "continuation already used or not resumable")
            if (
                intent.activity != original["activity"]
                or intent.duration_s != original["remaining_s"]
                or intent.location_id != original["destination"]
            ):
                raise HBEError("INTENT_INVALID", "continuation must preserve remaining work and location")
            original["resumed_by"] = intent.intent_id
            changes[f"action:{intent.resume_of}"] = original
        if intent.activity == "commute":
            edge = read(f"edge:{intent.route_id}")
            if edge["from_id"] != origin or edge["to_id"] != intent.location_id:
                raise HBEError("LOCATION_INVALID", "route endpoints")
            if not edge["open"]:
                raise HBEError("ROUTE_CLOSED", intent.route_id or "")
            if edge["duration_s"] != intent.duration_s:
                raise HBEError("INTENT_INVALID", "travel duration")
            load = len(destination["occupants"]) + len(destination["incoming"])
            if load >= destination["capacity"]:
                raise HBEError("CAPACITY_EXCEEDED", intent.location_id)
            definition = {"cost_minor": edge["fare_minor"]}
            origin_key = f"location:{origin}"
            source = read(origin_key)
            source["occupants"].remove(intent.agent_id)
            destination["incoming"][intent.intent_id] = intent.agent_id
            changes[origin_key] = source
            changes[location_key] = destination
            agent["location_id"] = f"edge:{intent.route_id}"
        else:
            if origin != intent.location_id:
                raise HBEError("LOCATION_INVALID", "travel required")
            definition = rules["activities"].get(intent.activity)
            if definition is None:
                raise HBEError("UNSUPPORTED_FEATURE", intent.activity)
            if destination["type"] not in definition["locations"]:
                raise HBEError("LOCATION_INVALID", intent.activity)
        windows = destination.get("opening_windows", [[0, 86400]])
        local_time = self.clock.time_str or "00:00:00"
        parts = [int(v) for v in local_time.split(":")]
        day_second = parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) == 3 else 0)
        if (
            intent.activity not in {"commute", "wait"}
            and destination["type"] != "home"
            and not any(
                start <= day_second and day_second + intent.duration_s <= end for start, end in windows
            )
        ):
            raise HBEError("VENUE_CLOSED", intent.location_id)
        start_cost = definition.get("cost_minor", 0)
        rate = definition.get("cost_per_hour_minor", 0)
        wage = definition.get("wage_per_hour_minor", 0)
        reward = definition.get("reward_minor", 0)
        # The world supplies money rules. An intent cannot invent rewards/prices.
        if intent.cost_minor != start_cost or intent.reward_minor != reward:
            raise HBEError("INTENT_INVALID", "price mismatch")
        total_cost = start_cost + rate * intent.duration_s // 3600
        total_reward = reward + wage * intent.duration_s // 3600
        account_key = f"account:{agent['account_id']}"
        external_key = f"account:{rules['external_account_id']}"
        if account_key == external_key:
            raise HBEError("CONFIG_INVALID", "agent and counterparty must differ")
        account = read(account_key)
        external = read(external_key)
        for item, amount in ((account, total_cost), (external, total_reward)):
            if item["balance_minor"] + item["credit_limit_minor"] - item["reserved_minor"] < amount:
                raise HBEError("BUDGET_EXHAUSTED", "insufficient available funds")
            item["reserved_minor"] += amount
        # Explicit start fee is earned at departure/start; completion benefits wait.
        account["balance_minor"] -= start_cost
        account["reserved_minor"] -= start_cost
        external["balance_minor"] += start_cost
        if reservations_only:
            # All preconditions have been checked. A dry run needs only the
            # balances to report reservations, including the fee paid at start.
            return {account_key: account, external_key: external}, {}
        action = {
            "action_id": intent.intent_id,
            "agent_id": intent.agent_id,
            "activity": intent.activity,
            "start_s": now,
            "end_s": now + intent.duration_s,
            "origin": origin,
            "destination": intent.location_id,
            "route_id": intent.route_id,
            "status": "started",
            "settled_until_s": now,
            "cost_paid": start_cost,
            "reward_paid": 0,
            "total_cost": total_cost,
            "total_reward": total_reward,
            "start_cost": start_cost,
            "cost_per_hour_minor": rate,
            "wage_per_hour_minor": wage,
            "completion_reward": reward,
            "account_key": account_key,
            "external_key": external_key,
        }
        if intent.deferred_for is not None:
            action["deferred_for"] = intent.deferred_for
        if intent.resume_of is not None:
            action["resume_of"] = intent.resume_of
        agent["active_action_id"] = intent.intent_id
        if intent.activity == "wait" and intent.decision_mode == "fallback":
            if agent.get("waiting_since_s") is None:
                agent["waiting_since_s"] = now
        else:
            agent["waiting_since_s"] = None
        changes.update(
            {
                agent_key: agent,
                account_key: account,
                external_key: external,
                f"action:{intent.intent_id}": action,
                f"queue:complete:{intent.intent_id}": {
                    "time_s": action["end_s"],
                    "microstep": 0,
                    "phase": 0,
                    "sequence": now,
                    "kind": "complete",
                    "action_id": intent.intent_id,
                },
            }
        )
        decision_key = f"queue:decision:{intent.agent_id}"
        if self.store.contains(decision_key):
            changes[decision_key] = None
        changes[f"decision:{intent.intent_id}"] = {
            "intent": intent.record(),
            "sim_time_s": now,
            "observation_hash": observation_hash or self.observe(intent.agent_id)["observation_id"],
        }
        return changes, {
            "intent": intent.record(),
            "action_id": intent.intent_id,
            "intent_id": intent.intent_id,
            "reservations": reservation_records(action),
            "start_location": origin,
            "planned_end_s": action["end_s"],
        }

    def settle(self, action_id: str) -> dict | None:
        return self._finish(action_id, "ongoing")

    def complete(self, action_id: str) -> dict | None:
        return self._finish(action_id, "completed")

    def interrupt(self, action_id: str, cause: str) -> dict | None:
        return self._finish(action_id, "interrupted", cause)

    def refund(self, action_id: str, amount_minor: int, request_id: str) -> dict:
        from .contracts import identifier, integer

        integer(amount_minor, "refund_minor", 1)
        identifier(request_id, "refund request")
        key = f"refund:{request_id}"
        request = {"action_id": action_id, "amount_minor": amount_minor}
        prior = self.store.receipt(key)
        if prior:
            if prior["payload"].get("refund") != request:
                raise HBEError("IDEMPOTENCY_CONFLICT", request_id)
            return prior
        action = self.store.get(f"action:{action_id}")
        refunded = action.get("refunded_minor", 0)
        if amount_minor > action["cost_paid"] - refunded:
            raise HBEError("INTENT_INVALID", "refund exceeds collected amount")
        account, external = self.store.get(action["account_key"]), self.store.get(action["external_key"])
        if (
            external["balance_minor"] + external["credit_limit_minor"] - external["reserved_minor"]
            < amount_minor
        ):
            raise HBEError("BUDGET_EXHAUSTED", "refund counterparty cannot pay")
        account["balance_minor"] += amount_minor
        external["balance_minor"] -= amount_minor
        action["refunded_minor"] = refunded + amount_minor
        return self._commit(
            key,
            "RefundIssued",
            {f"action:{action_id}": action, action["account_key"]: account, action["external_key"]: external},
            {"action_id": action_id, "refund": request},
        )

    def recover(
        self,
        action_id: str,
        choice: str,
        request_id: str,
        *,
        resume_at_s: int | None = None,
        replacement: ActionIntent | None = None,
    ) -> dict:
        from .recovery import recover

        return recover(self, action_id, choice, request_id, resume_at_s=resume_at_s, replacement=replacement)

    def _finish(
        self,
        action_id: str,
        status: str,
        cause: str = "",
        *,
        extra_changes: dict | None = None,
        extra_payload: dict | None = None,
        transaction_key: str | None = None,
    ) -> dict | None:
        action_key = f"action:{action_id}"
        action = self.store.get(action_key)
        if action["status"] != "started":
            return self.store.receipt(action["terminal_key"])
        now = self.clock.sim_time_s
        if not action["settled_until_s"] <= now <= action["end_s"]:
            raise HBEError("TIME_INVALID", action_id)
        if status == "completed" and now != action["end_s"]:
            raise HBEError("TIME_INVALID", "completion before due time")
        if status in {"interrupted", "cancelled"} and action["activity"] == "commute":
            # This mode explicitly continues to the safe endpoint; never teleport.
            raise HBEError("IN_TRANSIT", "continue to next safe node before replanning")
        if status == "ongoing" and now == action["settled_until_s"]:
            return None
        elapsed = now - action["start_s"]
        cost = action["start_cost"] + elapsed * action["cost_per_hour_minor"] // 3600
        reward = elapsed * action["wage_per_hour_minor"] // 3600
        if status == "completed":
            reward += action["completion_reward"]
        cost_delta = cost - action["cost_paid"]
        reward_delta = reward - action["reward_paid"]
        account = self.store.get(action["account_key"])
        external = self.store.get(action["external_key"])
        account["balance_minor"] += reward_delta - cost_delta
        external["balance_minor"] += cost_delta - reward_delta
        account["reserved_minor"] -= cost_delta
        external["reserved_minor"] -= reward_delta
        changes: dict[str, dict | None] = {action["account_key"]: account, action["external_key"]: external}
        if now > action["settled_until_s"]:
            fragment = f"{action_id}:{action['settled_until_s']}:{now}"
            changes[f"episode:{fragment}"] = {
                "episode_id": fragment,
                "agent_id": action["agent_id"],
                "action_id": action_id,
                "activity": action["activity"],
                "start_s": action["settled_until_s"],
                "end_s": now,
                "primary": True,
                "status": status,
                "location": action["origin"],
                "route_id": action["route_id"],
            }
        action["settled_until_s"] = now
        action["cost_paid"], action["reward_paid"] = cost, reward
        key = transaction_key or f"{status}:{action_id}:{now}"
        if status != "ongoing":
            account["reserved_minor"] -= action["total_cost"] - cost
            external["reserved_minor"] -= action["total_reward"] - reward
            agent_key = f"agent:{action['agent_id']}"
            agent = self.store.get(agent_key)
            agent["active_action_id"] = None
            action.update(status=status, remaining_s=action["end_s"] - now, terminal_key=key)
            if action["activity"] == "commute":
                destination_key = f"location:{action['destination']}"
                destination = self.store.get(destination_key)
                destination["incoming"].pop(action_id)
                destination["occupants"].append(action["agent_id"])
                changes[destination_key] = destination
                agent["location_id"] = action["destination"]
            changes[agent_key] = agent
            changes[f"queue:complete:{action_id}"] = None
            changes[f"queue:decision:{action['agent_id']}"] = {
                "time_s": now,
                "microstep": 0,
                "phase": 2,
                "sequence": now,
                "kind": "decision",
                "agent_id": action["agent_id"],
            }
        if status in {"interrupted", "cancelled"} and action.get("deferred_for"):
            deferred = f"queue:resume:{action['deferred_for']}"
            if self.store.contains(deferred):
                changes[deferred] = None
        changes[action_key] = action
        for entity, value in (extra_changes or {}).items():
            if value is None and not self.store.contains(entity):
                changes.pop(entity, None)
            else:
                changes[entity] = value
        event_type = {
            "ongoing": "ActionSettled",
            "completed": "ActionCompleted",
            "interrupted": "ActionInterrupted",
            "cancelled": "ActionCancelled",
        }[status]
        return self._commit(
            key,
            event_type,
            changes,
            {
                "action_id": action_id,
                "cause": cause,
                "cost_minor": cost_delta,
                "reward_minor": reward_delta,
                "actual_interval": [action["start_s"], now],
                "elapsed_s": elapsed,
                "remaining_s": action["end_s"] - now,
                "partial_settlements": {"cost_minor": cost_delta, "reward_minor": reward_delta},
                "physical_location": action["destination"] if status == "completed" else action["origin"],
                "end_location": action["destination"] if status == "completed" else action["origin"],
                "settlements": {"cost_minor": cost_delta, "reward_minor": reward_delta},
                "resume_token": action_id if status == "interrupted" else None,
                "interruption_id": cause if status == "interrupted" else None,
                "completion_effects": {
                    "reward_minor": action["completion_reward"] if status == "completed" else 0
                },
                **(extra_payload or {}),
            },
        )


def reservation_records(action: dict) -> list[dict]:
    records = []
    for key, quantity in (
        (action["account_key"], action["total_cost"] - action["cost_paid"]),
        (action["external_key"], action["total_reward"] - action["reward_paid"]),
    ):
        if quantity:
            records.append(
                {
                    "reservation_id": action["action_id"] + ":" + key,
                    "intent_id": action["action_id"],
                    "resource_id": key,
                    "quantity": quantity,
                    "start_s": action["start_s"],
                    "end_s": action["end_s"],
                    "expires_at_s": action["end_s"],
                    "status": "reserved",
                    "version": action.get("version", 1),
                }
            )
    if action["activity"] == "commute":
        records.append(
            {
                "reservation_id": action["action_id"] + ":destination",
                "intent_id": action["action_id"],
                "resource_id": "location:" + action["destination"],
                "quantity": 1,
                "start_s": action["start_s"],
                "end_s": action["end_s"],
                "expires_at_s": action["end_s"],
                "status": "reserved",
                "version": action.get("version", 1),
            }
        )
    return records
