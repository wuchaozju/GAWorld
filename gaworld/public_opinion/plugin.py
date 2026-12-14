"""PublicOpinionPlugin — what the residents make of the government in office.

Inert unless ``public_sector.modules.opinion`` is on. While on:

- each resident's **first perception of a day** refreshes their support
  for the government in office (and their trust in the institution). The
  first perception only — the rest of the day reads what already happened.
- the direction comes from what actually happened to that resident; the
  model explains and colours it. When the model is unavailable the
  deterministic conclusion stands unchanged.
- a change of government resets **support** but not **trust**: nobody has
  an opinion about a government they have not lived with yet, but the
  habit of distrusting the institution survives.
- the day's opinion is aggregated into ``public_sector.opinion``.
- a resident whose attitude moved a lot gets a memory, so the next
  decision sees it.
"""

from __future__ import annotations

from gaworld.kernel import Plugin

#: How fast the trust in the institution follows the current support.
TRUST_PULL = 0.05


class PublicOpinionPlugin(Plugin):
    id = "public_opinion"

    def setup(self, ctx):
        from gaworld.public_opinion import model

        self._model = model
        section = ctx.config.get("public_sector") or {}
        modules = section.get("modules") if isinstance(section, dict) else None
        options = section.get("options") if isinstance(section, dict) else None
        options = options if isinstance(options, dict) else {}
        self._source = str(options.get("opinion_source") or "llm")
        self._enabled = bool((modules or {}).get("opinion"))
        if not self._enabled:
            return
        ctx.bus.on("perception.compose", self._update, priority=3)
        # The long-horizon pipeline never emits `perception.compose`; it
        # collects `fast_forward.perception.sections` instead.
        ctx.bus.on("fast_forward.perception.sections", self._update, priority=3)
        ctx.bus.on("on_day_end", self._record, priority=-48)

    # -- the daily update -----------------------------------------------------

    def _update(self, hook_ctx):
        """Refresh one resident's attitude, once a day."""
        ctx = hook_ctx["sim"]
        agent = hook_ctx.get("agent")
        if not isinstance(agent, dict):
            return None
        day = hook_ctx.get("day")
        ext = ctx.agent_ext(agent, self.id)
        # A change of government is noticed first: the new one gets no
        # opinion yet, and the distrust of the institution survives it.
        if self._reset_after_change(ctx, ext):
            ext["opinion_day"] = None
        if ext.get("opinion_day") == day:
            return None
        ext["opinion_day"] = day

        from gaworld.public_sector import state as ps_state

        government = ps_state.current(ctx)
        dossier = ps_state.resident_dossier(ctx, agent)
        facts = self._model.facts_for(agent, dossier)
        current = float(ext.get("support", self._model.NEUTRAL) or 0.0)
        baseline = self._model.deterministic_update(current, facts)
        support, say = baseline, ""
        if self._source == "llm":
            support, say = self._ask(ctx, agent, facts, baseline, government)
        ext["support"] = support
        ext["trust"] = self._trust(ext, support)
        ext["facts"] = list(facts)
        if say:
            ext["reason"] = say
        ext["updated_day"] = day
        if abs(support - current) >= 0.05:
            self._remember(ctx, agent, support, say)
        return None

    def _reset_after_change(self, ctx, ext) -> bool:
        """Whether the government in office changed since the last look.

        Support resets to neutral — nobody has an opinion about a
        government they have not lived with yet — but trust does not: the
        habit of distrusting the institution survives a change of office.
        """
        from gaworld.public_sector import state as ps_state

        seq = ps_state._state(ctx).get("announce_seq")
        if seq is None or ext.get("gov_seq") == seq:
            return False
        ext["gov_seq"] = seq
        ext["support"] = self._model.NEUTRAL
        return True

    def _trust(self, ext, support) -> float:
        """The trust in the institution follows the support, slowly."""
        current = float(ext.get("trust", self._model.NEUTRAL) or 0.0)
        return round(current + (float(support) - current) * TRUST_PULL, 4)

    def _ask(self, ctx, agent, facts, baseline, government) -> tuple[float, str]:
        """Ask the model, and fall back to the deterministic conclusion."""
        if ctx.llm is None:
            return baseline, ""
        from gaworld.public_sector import state as ps_state

        prompt = self._model.prompt_for(
            agent,
            facts,
            baseline,
            government.get("name") or "本市现任政府",
            ps_state.target_policies(ctx),
        )
        try:
            raw = ctx.llm(prompt, task="public_opinion", agent_id=agent.get("id"), on_failure="empty")
        except Exception:
            return baseline, ""
        if not raw:
            return baseline, ""
        return self._model.parse_support(raw, baseline)

    def _remember(self, ctx, agent, support, say) -> None:
        """Write the attitude into the resident's memory.

        ``append_memory_record`` is the sanctioned entry point: it appends to
        the agent's long-term memory, persists it and indexes it for recall,
        so **do not** touch ``agent["memory"]`` directly.
        """
        from gaworld.memory.store import append_memory_record

        mood = "支持" if support >= 0.5 else "不太支持"
        text = f"我对市政府的态度有点变化，现在{mood}。"
        if say:
            text = f"我对市政府：{say}"
        append_memory_record(agent, text, entry_type="opinion", day=ctx.clock.day, time_str=None)

    # -- the day's record -----------------------------------------------------

    def _record(self, hook_ctx):
        ctx = hook_ctx["sim"]
        if ctx.recorder is None:
            return
        from gaworld.public_sector import state as ps_state

        def read(agent):
            ext = ctx.agent_ext(agent, self.id)
            if ext.get("support") is None:
                return None
            return {
                "support": ext.get("support"),
                "trust": ext.get("trust"),
                "grievance": ext.get("grievance", ""),
            }

        row = self._model.aggregate(hook_ctx.get("agents") or [], read)
        row.update(
            {
                "run": ps_state._state(ctx).get("run"),
                "day": hook_ctx.get("day"),
                "government": ps_state.current(ctx).get("id"),
            }
        )
        ctx.recorder.record("public_sector.opinion", row)


__all__ = ["PublicOpinionPlugin"]
