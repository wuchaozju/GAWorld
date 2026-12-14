"""Short-term event and policy deltas for the serial, intra-day cognition pipeline."""

from __future__ import annotations

import hashlib
import math
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

import numpy as np

from gaworld.core.text import stable_json_marker
from gaworld.kernel import Plugin, SimContext
from gaworld.llm import providers
from gaworld.llm.parsing import first_json_object
from gaworld.personality import personality_line
from gaworld.sim._action import _parse_policy_effect
from gaworld.sim._cache_keys import check_hit, primary_reply, route_key
from gaworld.sim.action_cache import ActionCache
from gaworld.sim.longrun import long_run_enabled

# Both branches use the existing event_effect request route. Only the cache
# namespaces and on/off switches distinguish a policy from an environment event.
_TASK = "event_effect"
_POLICY = "policy_effect"


def _prompt(agent: dict, event_desc: str, event_type: str) -> str:
    profile_text = "\n".join(
        [
            f"姓名：{agent.get('name', '')}",
            f"年龄：{agent.get('age', '')}",
            f"职业：{agent.get('job', '')}",
            personality_line(agent, "news"),
            f"日常生活与习惯：{agent.get('daily_life', '')}",
            f"价值观与公共事务态度：{agent.get('values', '')}",
        ]
    )
    return f"""
你是城市生活模拟器的影响评估器。请基于事件描述与角色资料，推断该事件对角色状态的短期影响。
角色资料：
{profile_text}
事件类型：{event_type}
事件描述：{event_desc}
要求：
1) 仅输出 JSON 对象，键为 emotion、stress、econ_security、city_identity、policy_sensitivity、
   platform_dependence、risk_preference、voice_propensity、mobility_intent 的子集。
2) 值为 -0.2 到 0.2 的小幅浮点数，正值为提升，负值为下降。
3) 不要输出其他文字。
"""


def _request(llm: Callable, prompt: str, agent_id: Any) -> tuple[str, dict[str, float]]:
    response = llm(prompt, task=_TASK, agent_id=agent_id, on_failure="empty")
    effect = _parse_policy_effect(response)
    return response, {key: float(np.clip(value, -0.2, 0.2)) for key, value in effect.items()}


def _valid_reply(response: str, effect: dict[str, float]) -> bool:
    # The tolerant parser can salvage a subset or clip an outlier. Such a
    # result may be used once, but should never be replayed on later ticks.
    raw = first_json_object(response)
    return bool(effect) and raw == effect and all(type(v) in (int, float) for v in raw.values())


class EffectCache:
    """A bounded LRU for one world run. Only the current simulated day is retained."""

    def __init__(self, config: dict, capacity: int):
        self.capacity = capacity
        self.enabled = {task for task in (_TASK, _POLICY) if config.get(task, True)}
        self._entries: OrderedDict[bytes, dict[str, float]] = OrderedDict()
        self._day: int | None = None
        self._counts = {task: {"hits": 0, "misses": 0, "rejected": 0} for task in (_TASK, _POLICY)}
        self._evictions = 0

    def begin_day(self, day: int) -> None:
        if day != self._day:
            self._entries.clear()
            self._day = day

    def snapshot(self) -> dict:
        """Run totals, just like the containing performance report."""
        counts = {task: stats.copy() for task, stats in self._counts.items()}
        totals = {key: sum(row[key] for row in counts.values()) for key in ("hits", "misses", "rejected")}
        return {
            **totals,
            "hit_rate": totals["hits"] / max(1, totals["hits"] + totals["misses"]),
            "by_task": counts,
            "evictions": self._evictions,
            "entries": len(self._entries),
            "max_entries": self.capacity,
        }

    def assess(
        self, *, day: int, kind: str, source: dict, agent_id: Any, prompt: str, llm: Callable
    ) -> dict[str, float]:
        self.begin_day(day)
        router = providers.LLM_ROUTER
        route = route_key(router, agent_id, _TASK)
        if kind == _POLICY:
            # TickLoop selects policy_events by their delivery slot. The same
            # policy can be announced again later that day with a new time.
            source = {k: v for k, v in source.items() if k not in ("day", "time")}
        marker = stable_json_marker((kind, agent_id, source, prompt, route, id(llm)))
        key = hashlib.sha256(marker.encode("utf-8")).digest()
        stats = self._counts[kind]
        if key in self._entries:
            # Skipping the paid request must not bypass a research stop.
            check_hit()
            stats["hits"] += 1
            self._entries.move_to_end(key)
            return self._entries[key].copy()

        stats["misses"] += 1
        before = router.last_call
        response, effect = _request(llm, prompt, agent_id)
        if not primary_reply(router, before) or not _valid_reply(response, effect):
            stats["rejected"] += 1
            return {k: v for k, v in effect.items() if math.isfinite(v)}
        self._entries[key] = effect.copy()
        if len(self._entries) > self.capacity:
            self._entries.popitem(last=False)
            self._evictions += 1
        return effect


def infer_event_effect(
    agent: dict,
    event_desc: str,
    event_type: str = "event",
    *,
    llm: Callable,
    cache: EffectCache | None = None,
    day: int | None = None,
    source: dict | None = None,
    policy: bool = False,
) -> dict[str, float]:
    prompt = _prompt(agent, event_desc, event_type)
    kind = _POLICY if policy else _TASK
    if cache is None or kind not in cache.enabled or day is None or not source:
        return _request(llm, prompt, agent["id"])[1]
    return cache.assess(day=day, kind=kind, source=source, agent_id=agent["id"], prompt=prompt, llm=llm)


class CognitionCachePlugin(Plugin):
    id = "cognition_cache"

    def setup(self, ctx: SimContext) -> None:
        config = ctx.config.get(self.id) or {}
        if not config.get("enabled") or long_run_enabled(ctx.config):
            return
        if config.get("action_space") or config.get("location_bias"):
            ctx.extras["action_cache"] = ActionCache(ctx.config)
        capacity = int(config.get("max_entries", 50_000))
        if capacity > 0:
            # extras is run-local and excluded from persisted plugin checkpoints.
            ctx.extras[self.id] = EffectCache(config, capacity)
            ctx.bus.on("on_day_start", self._begin_day)

    def _begin_day(self, hook: dict) -> None:
        hook["sim"].extras[self.id].begin_day(hook["day"])

    def teardown(self, ctx: SimContext) -> None:
        ctx.extras.pop("action_cache", None)
        ctx.extras.pop(self.id, None)
