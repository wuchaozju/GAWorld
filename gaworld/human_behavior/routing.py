"""Inspectable rule-first routing over bounded, executable public candidates."""

from __future__ import annotations

import math
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
from typing import Any

from .contracts import ActionIntent, HBEError
from .observations import candidates
from .routine import propose

VERSION = "hbe-routing-synthetic-v1"
FEATURES = ("novelty", "goal_conflict", "stakes", "uncertainty", "social_complexity")
DEFAULT_DECISION = {
    "enabled": False,
    "threshold": 0.65,
    "cooldown_s": 3600,
    "weights": {
        "novelty": 0.3,
        "goal_conflict": 0.3,
        "stakes": 0.2,
        "uncertainty": 0.2,
        "social_complexity": 0.0,
    },
}


def gate(features: dict, config: dict, *, emergency: bool, cooldown: bool, budget: bool) -> dict:
    if set(features) != set(FEATURES) or any(
        type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in features.values()
    ):
        raise HBEError("CONFIG_INVALID", "gate features must be finite unit scales")
    score = sum(config["weights"][key] * features[key] for key in FEATURES)
    requested = score >= config["threshold"]
    reason = (
        "NEED"
        if emergency
        else "COOLDOWN"
        if requested and not cooldown
        else "BUDGET"
        if requested and not budget
        else "DELIBERATION"
        if requested
        else "ROUTINE"
    )
    return {
        "features": features,
        "weights": dict(config["weights"]),
        "score": score,
        "threshold": config["threshold"],
        "expected_mode": "heuristic"
        if emergency
        else "llm"
        if requested and cooldown and budget
        else "habit",
        "reason": reason,
        "cooldown_passed": cooldown,
        "budget_available": budget,
        "version": VERSION,
    }


def candidate_intent(
    observation: Mapping, candidate: dict, duration: int, *, mode: str, reason: str, urgency: int = 1
) -> ActionIntent:
    agent_id = observation["agent_id"]
    activity = candidate["activity_code"]
    definition = observation["activity_rules"].get(activity, {})
    expected = {f"agent:{agent_id}": observation["self"]["version"]}
    route_id = candidate["route_id"]
    if route_id:
        expected[f"edge:{route_id}"] = observation["routes"][f"edge:{route_id}"]["version"]
    return ActionIntent(
        f"{agent_id}-{observation['sim_time_s']}",
        agent_id,
        activity,
        candidate["location_id"],
        duration,
        cost_minor=candidate["estimated_cost_minor"],
        reward_minor=definition.get("reward_minor", 0),
        route_id=route_id,
        expected_versions=expected,
        decision_mode=mode,
        reason_code=reason,
        urgency=urgency,
    )


def feasible_candidates(executor: Any, observation: Mapping, habit: ActionIntent | None) -> list[dict]:
    rows = []
    prepared = []
    for original in candidates(observation):
        row = dict(original)
        activity = row["activity_code"]
        matches = habit is not None and (activity, row["location_id"], row["route_id"]) == (
            habit.activity,
            habit.location_id,
            habit.route_id,
        )
        duration = (
            habit.duration_s
            if matches and habit is not None
            else row["duration_bounds_s"][0]
            if activity == "commute"
            else 60
            if activity == "wait"
            else 1800
        )
        row["duration_bounds_s"] = [duration, duration]
        row["preferred"] = matches
        prepared.append(row)
    intents = [
        candidate_intent(observation, row, row["duration_bounds_s"][0], mode="heuristic", reason="ADAPTATION")
        for row in prepared
    ]
    for row, result in zip(prepared, executor.validate_batch(intents, observation), strict=True):
        if result["valid"]:
            rows.append(row)
        elif row["activity_code"] != "commute" and row["duration_bounds_s"][0] > 60:
            # Near closing time or a tight budget, a shorter legal activity is
            # still an available solution. Do not silently erase it.
            row["duration_bounds_s"] = [60, 60]
            row["preferred"] = False
            if executor.validate(
                candidate_intent(observation, row, 60, mode="heuristic", reason="ADAPTATION"), observation
            )["valid"]:
                rows.append(row)
    return rows


def feature_values(
    observation: Mapping, rows: list[dict], habit: ActionIntent | None, seen: list[str]
) -> dict:
    known = set(observation.get("visible_event_ids", ()))
    agent = observation["self"]
    relevant_closure = any(
        not edge["open"] and edge["from_id"] in {agent["location_id"], agent["home_id"]}
        for edge in observation["routes"].values()
    )
    needs = observation.get("needs", {})
    pressure = max(needs.get("hunger", 0.0), needs.get("fatigue", 0.0))
    role = habit is not None and habit.activity in {"work_or_study", "care", "commute"}
    available = (
        observation["own_account"]["balance_minor"]
        + observation["own_account"]["credit_limit_minor"]
        - observation["own_account"]["reserved_minor"]
    )
    cost_pressure = min(1.0, (habit.cost_minor if habit else 0) / max(1, available))
    return {
        "novelty": float(bool(known - set(seen)) and relevant_closure),
        "goal_conflict": max(pressure if role else 0.0, float(relevant_closure and role)),
        "stakes": max(0.8 if role else 0.0, cost_pressure),
        "uncertainty": min(1.0, max(0, len(rows) - 1) / 8),
        "social_complexity": 0.0,
    }


class RoutingPolicy:
    def __init__(self, executor: Any, config: dict, model: Any = None):
        self.executor = executor
        self.config = config
        self.model = model
        self._evidence: dict = {}
        self.state_changes: dict = {}

    def evidence(self) -> dict:
        return deepcopy(self._evidence)

    def __call__(self, observation: Mapping, seed: int) -> ActionIntent:
        self._evidence = {}
        self.state_changes = {}
        if self.config["routine"]["model"] == "needs_first" and not observation.get("needs", {}).get(
            "urgent"
        ):
            return propose(observation, seed)
        try:
            habit = propose(observation, seed)
        except HBEError as exc:
            if exc.code != "NO_FEASIBLE_ACTION":
                raise
            habit = None
        rows = feasible_candidates(self.executor, observation, habit)
        now, agent_id = observation["sim_time_s"], observation["agent_id"]
        state_key = f"meta:router:{agent_id}"
        state: dict[str, Any] = (
            self.executor.store.get(state_key)
            if self.executor.store.contains(state_key)
            else {"seen_event_ids": [], "last_llm_s": -86400}
        )
        needs = observation.get("needs", {})
        emergency = bool(needs.get("urgent"))
        eligible = self.model is not None and (
            self.model.has_record(observation, rows) or self.model.available(agent_id, now)
        )
        trace = gate(
            feature_values(observation, rows, habit, state["seen_event_ids"]),
            self.config["decision"],
            emergency=emergency,
            cooldown=now - state["last_llm_s"] >= self.config["decision"]["cooldown_s"],
            budget=eligible,
        )
        trace["provider"] = self.config["llm"]["provider"]
        chosen = next((row for row in rows if row["preferred"]), None)
        reason = "HABIT"
        mode = habit.decision_mode if habit is not None else "heuristic"
        if chosen is None and habit is not None:
            alternatives = [
                row
                for row in rows
                if row["activity_code"] == habit.activity and row["location_id"] == habit.location_id
            ]
            if alternatives:
                chosen = min(
                    alternatives,
                    key=lambda row: (
                        row["estimated_cost_minor"],
                        row["duration_bounds_s"][0],
                        row["candidate_id"],
                    ),
                )
                mode, reason = "heuristic", "ADAPTATION"
        model_refs = []
        selected_duration = None
        if emergency:
            need = max(needs["urgent"], key=lambda name: (needs[name], name))
            target = "sleep" if need == "fatigue" else "meal"
            options = [row for row in rows if row["activity_code"] == target]
            options += sorted(
                (
                    row
                    for row in rows
                    if row["activity_code"] == "commute"
                    and row["location_id"] == observation["self"]["home_id"]
                ),
                key=lambda row: (
                    row["duration_bounds_s"][0],
                    row["estimated_cost_minor"],
                    row["candidate_id"],
                ),
            )
            chosen = (
                options[0] if options else next((row for row in rows if row["activity_code"] == "wait"), None)
            )
            mode, reason = "heuristic", "NEED"
            trace["unmet_need"] = need if not options else None
        elif trace["expected_mode"] == "llm":
            if self.model is not None:
                result = self.model.choose(observation, rows)
                model_refs = result["model_call_refs"]
                if model_refs:
                    state["last_llm_s"] = now
                if result.get("choice"):
                    choice = result["choice"]
                    chosen = next(row for row in rows if row["candidate_id"] == choice["candidate_id"])
                    selected_duration = choice["duration_s"]
                    mode, reason = "llm", choice["reason_code"]
                else:
                    mode, reason = "fallback", "ADAPTATION"
                    trace["fallback_reason"] = result["reason"]
            else:
                mode, reason = "fallback", "ADAPTATION"
                trace["fallback_reason"] = "PROVIDER_NONE"
        if chosen is None:
            chosen = next((row for row in rows if row["activity_code"] == "wait"), None)
            mode, reason = "fallback", "ADAPTATION"
        if chosen is None:
            raise HBEError("NO_FEASIBLE_ACTION", "no legal wait")
        intent = candidate_intent(
            observation,
            chosen,
            selected_duration if selected_duration is not None else chosen["duration_bounds_s"][0],
            mode=mode,
            reason=reason,
            urgency=0 if emergency else 1,
        )
        if not emergency and mode == "habit" and habit is not None:
            intent = replace(intent, reason_code=habit.reason_code)
        state["seen_event_ids"] = list(observation.get("visible_event_ids", ()))
        self.state_changes = {state_key: state}
        trace["actual_mode"] = mode
        self._evidence = {
            "routing": trace,
            "candidates": rows,
            "policy_version": VERSION,
            "model_call_refs": model_refs,
        }
        return intent
