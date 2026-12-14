"""Apply completed in-city meetings and settle inactive contacts on the simulation clock."""

from __future__ import annotations

from gaworld.behavior.dynamic import detect_co_located_agents
from gaworld.cognition.realism import infer_interaction_signal
from gaworld.kernel import Plugin
from gaworld.memory.experience import save_agent_relationships
from gaworld.population.lifecycle import needs_caregiver
from gaworld.social.friendships import (
    enabled,
    merge_persisted_agent_edges,
    record_encounter,
    retire_inactive_pairs,
)


def completed_encounter(agent: dict, step: dict, agents_by_id: dict) -> dict | None:
    """Return the person actually met, for both episodic memory and relationship credit."""
    if step.get("_sleeping"):
        return None
    result = (step.get("_transient_thought") or {}).get("dynamic_result") or {}
    interrupt = result.get("interrupt") or {}
    if (
        interrupt.get("kind") != "encounter"
        or interrupt.get("source") != "social"
        or not interrupt.get("activity")
        or interrupt["activity"] != step.get("_effective_activity")
    ):
        return None
    peer = agents_by_id.get((interrupt.get("extra") or {}).get("other_agent_id"))
    if peer is None or needs_caregiver(peer) or not detect_co_located_agents(agent, [peer], agents_by_id):
        return None
    return peer


class DynamicFriendshipsPlugin(Plugin):
    id = "dynamic_friendships"

    def setup(self, ctx):
        if enabled(ctx.config):
            ctx.bus.on("on_simulation_start", self._restore)
            ctx.bus.on("on_agent_post_step", self._meeting)
            ctx.bus.on("on_day_end", self._day_end)

    @staticmethod
    def _restore(hook):
        merge_persisted_agent_edges(hook["agents"], start_day=hook.get("day", 0))

    @staticmethod
    def _meeting(hook):
        step = hook.get("step", {})
        agent = hook["agent"]
        peer = completed_encounter(agent, step, hook.get("agents_by_id", {}))
        if peer is None:
            return
        signal = infer_interaction_signal(step.get("_refl_text", ""))
        change = record_encounter(agent, peer, hook["day"], signal)
        if change:
            _note(hook, agent, peer, change)

    @staticmethod
    def _day_end(hook):
        changed = {}
        for left, right in retire_inactive_pairs(hook["agents"], hook["day"]):
            changed[left["id"]] = left
            changed[right["id"]] = right
            _note(hook, left, right, "久未联系，退出活跃联系人")
        config = hook["sim"].config
        if config.get("stateful"):
            for aid, agent in changed.items():
                save_agent_relationships(aid, agent["relationships"], cfg=config)


def _note(hook, left, right, change):
    logs = hook.get("daily_logs")
    if logs is not None:
        for agent, peer in ((left, right), (right, left)):
            aid = agent["id"]
            logs[aid] = (
                logs.get(aid, "") + f"[社交 Day {hook['day']}] 与{peer.get('name', peer['id'])}{change}。\n"
            )
