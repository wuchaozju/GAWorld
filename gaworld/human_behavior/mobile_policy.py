"""Speculate only on routine decisions. Commit them in the ordinary event loop."""

from __future__ import annotations

import sqlite3

from .contracts import ActionIntent, HBEError, digest
from .mobile_compute import Desk, project
from .routine import propose


def _intent(obs, answer):
    aid, now = obs["agent_id"], obs["sim_time_s"]
    key = f"{aid}-{now}"
    if set(answer) != {"activity", "location_id", "duration_s", "route_id"}:
        raise ValueError("incomplete mobile intent")
    activity, location, seconds, route = (
        answer[k] for k in ("activity", "location_id", "duration_s", "route_id")
    )
    if type(seconds) is not int or not 0 < seconds <= 86400:
        raise ValueError("invalid duration")
    if activity == "commute":
        edge = obs["routes"].get(f"edge:{route}")
        if (
            not isinstance(route, str)
            or not edge
            or not edge["open"]
            or (edge["from_id"], edge["to_id"], edge["duration_s"])
            != (obs["self"]["location_id"], location, seconds)
            or location not in (obs["self"]["home_id"], "work")
        ):
            raise ValueError("invalid route")
        return ActionIntent(
            key,
            aid,
            activity,
            location,
            seconds,
            cost_minor=edge["fare_minor"],
            route_id=route,
            decision_mode="heuristic",
            reason_code="ADAPTATION" if "alternative" in route else "ROLE",
        )
    if (
        route is not None
        or location != obs["self"]["location_id"]
        or activity not in ("leisure", "housework", "personal_care", "meal", "work_or_study", "care", "sleep")
    ):
        raise ValueError("invalid activity")
    return ActionIntent(key, aid, activity, location, seconds, cost_minor=500 if activity == "meal" else 0)


class MobilePolicy:
    def __init__(self, desk: Desk, executor, seed, horizon):
        self.desk = desk
        self.executor = executor
        self.seed = seed
        self.horizon = horizon
        self.finished = None
        self.available = True

    def offer(self, aid, when, destination=None):
        obs = self.executor.observe(aid)
        if destination:
            obs = {**obs, "self": {**obs["self"], "location_id": destination}}
        return aid, f"{aid}-{when}", project(obs, self.seed, when)

    def initialize(self):
        # Already queued at run creation; no wall-clock barrier at any time.
        events = self.executor.store.snapshot("queue:decision:").values()
        self.desk.publish([self.offer(e["agent_id"], e["time_s"]) for e in events])

    def __call__(self, obs, seed):
        key = f"{obs['agent_id']}-{obs['sim_time_s']}"
        self.finished = (key, "fallback")
        try:
            answer = self.desk.take(key, digest(project(obs, seed, obs["sim_time_s"])))
            if answer is not None:
                try:
                    candidate = _intent(obs, answer)
                except (ValueError, TypeError):
                    candidate = None
                if (
                    candidate
                    and self.desk.mode == "trusted"
                    and not self.executor.validate(candidate, obs)["valid"]
                ):
                    candidate = None
                verdict = "accepted"
                if self.desk.mode == "shadow" or candidate is None:
                    try:
                        reference = propose(obs, seed)
                    except HBEError as exc:
                        verdict = "matched" if answer == {"error": exc.code} else "mismatch"
                        self.desk.stage_receipt(key, f"propose:{key}-wait", verdict)
                        self.finished = (key, verdict)
                        raise
                    verdict = "matched" if candidate == reference else "mismatch"
                    candidate = reference
                self.desk.stage_receipt(key, f"propose:{candidate.intent_id}", verdict)
                self.finished = (key, verdict)
                return candidate
        except sqlite3.Error:
            self.available = False
        return propose(obs, seed)

    def after(self, event):
        if self.finished:
            key, verdict = self.finished
            self.desk.settle(key, verdict)
            self.finished = None
        if event["kind"] == "start":
            intent = event["intent"]
            queue_key = "queue:complete:" + intent["intent_id"]
            # A committed action may later be interrupted. Fresh input is checked
            # when the decision actually reaches the head of the event queue.
            if self.executor.store.contains(queue_key):
                when = self.executor.store.get(queue_key)["time_s"]
                if when < self.horizon:
                    self.desk.publish([self.offer(intent["agent_id"], when, intent["location_id"])])
