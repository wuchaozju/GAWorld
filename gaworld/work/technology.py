"""Timed work on the city clock, with an optional workplace technology rollout."""

from __future__ import annotations

import math
import random
from decimal import Decimal

from gaworld.core.clock import minutes_to_time_str, time_str_to_minutes
from gaworld.economy.finance import EMPLOYED_STATUS, employment_status
from gaworld.kernel import Plugin
from gaworld.settings.work_technology import technology_config
from gaworld.work.router import activity_is_work


def _employed(agent):
    # Older seed CSVs have empty employment cells. The roster loader can
    # pass pandas' missing marker through as the literal string "nan".
    if str(agent.get("employment", "")).strip().lower() in {"nan", "<na>"}:
        return employment_status({"job": agent.get("job")}) == EMPLOYED_STATUS
    return employment_status(agent) == EMPLOYED_STATUS


class WorkTechnologyPlugin(Plugin):
    id = "work_technology"

    def setup(self, ctx):
        self.cfg = ctx.config.get(self.id) or {}
        if not self.cfg.get("enabled"):
            return
        self.seed = ctx.config.get("random_seed", 42)
        ctx.bus.on("on_day_start", self._start_day, critical=True)
        ctx.bus.on("perception.compose", self._perception)
        ctx.bus.on("action.selected", self._continue)
        ctx.bus.on("action.outcome", self._advance, priority=-20, critical=True)
        ctx.bus.on("on_day_end", self._close_day, critical=True)

    def _access(self, agent, day):
        if day < self.cfg["launch_day"] or not _employed(agent):
            return False
        industry = self.cfg.get("industry")
        if industry and agent.get("industry") != industry:
            return False
        workplace = (agent.get("locations") or {}).get("workplace") or f"resident-{agent['id']}"
        draw = random.Random(f"{self.seed}|coverage|{workplace}").random()
        return draw < self.cfg["workplace_coverage"]

    def _start_day(self, ctx):
        self.cfg = technology_config(self.cfg)
        if ctx["coarse"]:
            return
        sim = ctx["sim"]
        for agent in ctx["agents"]:
            state = sim.agent_ext(agent, self.id)
            state["day"] = ctx["day"]
            state["eligible"] = self._access(agent, ctx["day"])
            state["used"] = False
            state["started"] = state["completed"] = state["work_minutes"] = state["completed_minutes"] = 0

    def _perception(self, ctx):
        state = ctx["sim"].agent_ext(ctx["agent"], self.id)
        if state.get("eligible"):
            return f"工作场所可使用{self.cfg['name']}。"

    def _continue(self, action, ctx):
        state = ctx["sim"].agent_ext(ctx["agent"], self.id)
        if state.get("task") and _employed(ctx["agent"]) and activity_is_work(ctx["activity"]):
            return state["task"]["action"]

    def _advance(self, outcome, ctx):
        agent, day = ctx["agent"], ctx["day"]
        if not activity_is_work(ctx["activity"]) or not _employed(agent):
            return None
        sim = ctx["sim"]
        state = sim.agent_ext(agent, self.id)
        start = time_str_to_minutes(ctx["time_str"])
        if start is None or state.get("day") != day:
            return None
        budget = min(ctx["step_minutes"], 1440 - start)
        if budget <= 0:
            return None
        task = state.get("task")
        if task is None:
            # A fresh choice each working day. The same resident sees the same
            # draw in both worlds regardless of iteration order or other RNG use.
            draw = random.Random(f"{self.seed}|adopt|{agent['id']}|{day}").random()
            adopted = state["eligible"] and draw < self.cfg["adoption_probability"]
            base = self.cfg["task_minutes"]
            duration = (
                max(1, math.ceil(base * (1 - Decimal(str(self.cfg["time_saving"]))))) if adopted else base
            )
            task = {
                "agent_id": agent["id"],
                "start_day": day,
                "start_time": ctx["time_str"],
                "action": ctx["action"],
                "adopted": adopted,
                "base_minutes": base,
                "required_minutes": duration,
                "remaining": duration,
            }
            state["task"] = task
            state["started"] += 1
        spent = min(budget, task["remaining"])
        task["remaining"] -= spent
        state["work_minutes"] += spent
        state["used"] |= task["adopted"]
        done = task["remaining"] == 0
        sim.recorder.record(
            "technology.tasks",
            {
                **task,
                "day": day,
                "time": ctx["time_str"],
                "spent_minutes": spent,
                "status": "completed" if done else "in_progress",
                "finish_minute": start + spent if done else None,
            },
        )
        if done:
            state["completed"] += 1
            state["completed_minutes"] += task["required_minutes"]
            state.pop("task")
            finish = minutes_to_time_str(start + spent) if start + spent < 1440 else "24:00"
            return f"{outcome}｜{finish} 完成「{task['action']}」，共用 {task['required_minutes']} 个工作分钟"
        return f"{outcome}｜「{task['action']}」剩余 {task['remaining']} 个工作分钟"

    def _close_day(self, ctx):
        sim = ctx["sim"]
        if ctx["coarse"]:
            sim.recorder.record("technology.daily", {"day": ctx["day"], "observed": False})
            return
        states = [sim.agent_ext(agent, self.id) for agent in ctx["agents"]]
        states = [state for state in states if state.get("day") == ctx["day"]]
        totals = {
            key: sum(state[key] for state in states)
            for key in ("started", "completed", "completed_minutes", "work_minutes")
        }
        eligible = sum(state["eligible"] for state in states)
        adopters = sum(state["used"] and state["eligible"] for state in states)
        sim.recorder.record(
            "technology.daily",
            {
                "day": ctx["day"],
                "observed": True,
                "residents": len(states),
                "eligible": eligible,
                "adopters": adopters,
                "adoption_rate": adopters / eligible if eligible else None,
                "unfinished": sum(bool(state.get("task")) for state in states),
                **totals,
            },
        )
