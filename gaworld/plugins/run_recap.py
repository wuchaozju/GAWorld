"""A dashboard child's observations for this invocation only, including resumed simulations."""

from __future__ import annotations

import math
import os
from collections import Counter
from dataclasses import dataclass, field
from time import monotonic
from typing import Any

from gaworld.core.text import compact_text
from gaworld.kernel import Plugin, SimContext
from gaworld.logging_setup import get_logger
from gaworld.worlds.paths import atomic_write_json

_LOG = get_logger("gaworld.run_recap")
_METRICS = ("emotion", "stress", "energy")
_MAX_EVENTS = 6
_PARTIAL_INTERVAL = 3.0
Row = dict[str, Any]


def _states(agents: list[Row]) -> dict[int, dict[str, float]]:
    result = {}
    for agent in agents:
        if not isinstance(agent, dict) or agent.get("id") is None:
            continue
        state = agent.get("state")
        if not isinstance(state, dict):
            state = {}
        result[agent["id"]] = {
            key: float(value)
            for key in _METRICS
            if isinstance(value := state.get(key), (float, int)) and math.isfinite(value)
        }
    return result


@dataclass
class _Highlight:
    day: int
    order: int
    kind: str
    title: str
    detail: str
    severity: float
    affected: set[int] = field(default_factory=set)
    people: list[str] = field(default_factory=list)

    def involve(self, agent: Row) -> None:
        aid = agent.get("id")
        if aid is not None and aid not in self.affected:
            self.affected.add(aid)
            if len(self.people) < 3 and agent.get("name"):
                self.people.append(compact_text(agent["name"], 30))

    def summary(self) -> Row:
        return {
            "day": self.day,
            "kind": self.kind,
            "title": self.title,
            "detail": self.detail,
            "people": self.people,
            "affected": len(self.affected),
        }


class RunRecapPlugin(Plugin):
    id = "run_recap"

    def setup(self, ctx: SimContext) -> None:
        target = os.environ.get("GAWORLD_RECAP_PATH")
        if not target:
            return
        self.path = os.path.abspath(target)
        self.first_day = self.last_day = self.days = 0
        self.coarse = False
        self.period_start = 0
        self.next_partial = 0.0
        self.agents: list[Row] = []
        self.before: dict[int, dict[str, float]] = {}
        self.residents: set[int] = set()
        self.activities: Counter[str] = Counter()
        self.counts: Counter[str] = Counter()
        self.seen: set[tuple[Any, ...]] = set()
        self.best: dict[str, dict[tuple[Any, ...], _Highlight]] = {"life": {}, "environment": {}}
        ctx.bus.on("agents.built", self._start, priority=-1000)
        # The actual starting roster and state may be restored after agents.built.
        ctx.bus.on("on_simulation_start", self._start)
        ctx.bus.on("on_day_start", self._day_start)
        ctx.bus.on("on_time_tick", self._environment)
        ctx.bus.on("life.event.applied", self._life)
        ctx.bus.on("on_agent_post_step", self._activity)
        ctx.bus.on("on_day_end", self._day_end, priority=-1000)
        ctx.bus.on("on_simulation_end", self._finish, priority=-1000)

    def _start(self, hook: Row) -> None:
        if "agents" in hook:
            self.agents = hook["agents"] or []
            self.before = _states(self.agents)
            self.residents = set(self.before)

    def _day_start(self, hook: Row) -> None:
        self.coarse |= bool(hook.get("coarse"))
        # A month or year can replay the same environment in several chunks,
        # including anonymous events from an external provider.
        self.period_start = self.period_start or int(hook.get("day") or 0)
        self.agents = hook.get("agents", self.agents) or []
        self.residents.update(
            agent["id"] for agent in self.agents if isinstance(agent, dict) and agent.get("id") is not None
        )
        self._environment(hook)

    def _environment(self, hook: Row) -> None:
        for event in hook.get("env_events") or []:
            if isinstance(event, dict) and not event.get("life_event") and event.get("type") != "life_event":
                self._observe("environment", int(hook.get("day") or 0), event, {})

    def _life(self, hook: Row) -> None:
        event = hook.get("life_event")
        if isinstance(event, dict):
            self._observe("life", int(hook.get("day") or 0), event, hook.get("agent") or {})

    def _observe(self, kind: str, day: int, event: Row, agent: Row) -> None:
        title = event.get("title") or event.get("name") or event.get("topic")
        detail = event.get("description") or event.get("summary") or ""
        if not title and not detail:
            return
        # The same city event can be announced at day open and every tick.
        # Life events arrive once per actual recipient, including digest moves.
        identity = event.get("id")
        fallback_day = self.period_start if self.coarse and kind == "environment" else day
        key = (kind, str(identity)) if identity else (kind, fallback_day, str(title), str(detail))
        sample = self.best[kind]
        if key in self.seen:
            if key in sample:
                sample[key].involve(agent)
            return
        self.seen.add(key)
        self.counts[kind] += 1
        try:
            severity = float(event.get("severity") or 0)
        except (TypeError, ValueError):
            severity = 0.0
        if not math.isfinite(severity):
            severity = 0.0
        # Keep at most six candidates per kind even on multi-year simulations.
        if len(sample) == _MAX_EVENTS:
            weakest = min(sample, key=lambda k: (sample[k].severity, -sample[k].order))
            if severity <= sample[weakest].severity:
                return
            del sample[weakest]
        item = _Highlight(
            day,
            len(self.seen),
            kind,
            compact_text(title or detail, 64),
            compact_text(detail, 140) if title and title != detail else "",
            severity,
        )
        item.involve(agent)
        sample[key] = item

    def _highlights(self) -> list[Row]:
        # Reserve a slot for each kind before filling by severity. Within a
        # simulated day retain observation order, independent of ranking.
        chosen, others = [], []
        for sample in self.best.values():
            if sample:
                ranked = sorted(sample.values(), key=lambda e: (-e.severity, e.order))
                chosen.append(ranked[0])
                others.extend(ranked[1:])
        chosen.extend(sorted(others, key=lambda e: (-e.severity, e.order))[: _MAX_EVENTS - len(chosen)])
        return [e.summary() for e in sorted(chosen, key=lambda e: (e.day, e.order))]

    def _activity(self, hook: Row) -> None:
        activity = compact_text((hook.get("step") or {}).get("activity"), 48)
        if activity:
            self.activities[activity] += 1

    def _changes(self) -> list[Row]:
        after = _states(self.agents)
        changes = []
        for key in _METRICS:
            # Match the same residents for both means, even when a roster or
            # an individual resident's state fields change during the run.
            ids = [aid for aid, old in self.before.items() if key in old and key in after.get(aid, {})]
            if ids:
                changes.append(
                    {
                        "key": key,
                        "before": round(sum(self.before[aid][key] for aid in ids) / len(ids), 4),
                        "after": round(sum(after[aid][key] for aid in ids) / len(ids), 4),
                    }
                )
        return changes

    def _day_end(self, hook: Row) -> None:
        day = int(hook.get("day") or 0)
        if day <= self.last_day:
            return
        span = int(hook.get("period_days") or 1)
        self.first_day = self.first_day or day - span + 1
        self.last_day = day
        self.days += span
        self.coarse |= bool(hook.get("coarse"))
        self.agents = hook.get("agents", self.agents) or []
        # A coarse month/year can settle in several chunks. Publish only a
        # settled period and throttle checkpoints for very fast simulations.
        if not hook.get("period_end", True):
            return
        self.period_start = 0
        if not self.coarse or monotonic() >= self.next_partial:
            self._publish(complete=False)
            self.next_partial = monotonic() + _PARTIAL_INTERVAL

    def _finish(self, hook: Row) -> None:
        self.agents = hook.get("agents", self.agents) or []
        self._publish(complete=True)

    def _publish(self, *, complete: bool) -> None:
        payload = {
            "days": self.days,
            "first_day": self.first_day,
            "last_day": self.last_day,
            "residents": len(self.residents),
            "coarse": self.coarse,
            "events_total": self.counts.total(),
            "life_count": self.counts["life"],
            "environment_count": self.counts["environment"],
            "events": self._highlights(),
            "activities": [{"name": name, "count": n} for name, n in self.activities.most_common(3)],
            "changes": self._changes(),
            "complete": complete,
        }
        try:
            atomic_write_json(self.path, payload)
        except (OSError, UnicodeError) as exc:
            _LOG.warning("Cannot write dashboard run recap: %s", exc)
