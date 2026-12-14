"""ElectionsPlugin — who governs, decided by the residents.

Inert unless ``public_sector.modules.elections`` is on. While on:

- ``options.elections_mode`` decides how an election happens: ``off``,
  ``scheduled`` (every ``term_days``) or ``event`` (only when the
  intervention asks for one).
- the ballot is **private first, public second**: every resident is asked
  on their own, and only then are the counts published. Asking once and
  calling it a vote would measure the room's mood, not the city's.
- the winner takes office through the public sector's own
  ``set_government`` intervention, so a change of government goes through
  exactly one door.
- the winner's promises become commitments, so they can be tracked and
  broken.
"""

from __future__ import annotations

from typing import Any

from gaworld.kernel import Plugin


def choices_of(options: list[str], names: dict[str, str]) -> list[str]:
    """The words a resident may answer with: a candidate's name or its key."""
    choices: list[str] = []
    for gid in options:
        choices.append(names.get(gid, gid))
        choices.append(gid)
    return choices


class ElectionsPlugin(Plugin):
    id = "elections"

    def setup(self, ctx):
        from gaworld.elections import model

        self._model = model
        section = ctx.config.get("public_sector") or {}
        modules = section.get("modules") if isinstance(section, dict) else None
        options = section.get("options") if isinstance(section, dict) else None
        options = options if isinstance(options, dict) else {}
        self._mode = str(options.get("elections_mode") or "off")
        self._enabled = bool((modules or {}).get("elections")) and self._mode != "off"
        if not self._enabled:
            return
        ctx.bus.on("on_day_start", self._maybe_elect, priority=45)
        ctx.controller.register_intervention("public_sector.hold_election", self.hold_election)

    # -- the schedule ---------------------------------------------------------

    def _maybe_elect(self, hook_ctx):
        """Hold the election that the term is due for."""
        if self._mode != "scheduled":
            return
        ctx = hook_ctx["sim"]
        from gaworld.public_sector import state as ps_state

        current = ps_state.current(ctx)
        term = int(current.get("term_days") or 365)
        since = int(current.get("since_day") or 0)
        day = int(hook_ctx.get("day") or 0)
        if day - since < term:
            return
        self.hold_election(ctx, note="任期届满")

    # -- the ballot -----------------------------------------------------------

    def hold_election(self, ctx, note: str = "") -> dict[str, Any]:
        """Run one election and queue the winner to take office."""
        from gaworld.core import ballot
        from gaworld.public_sector import state as ps_state

        current = ps_state.current(ctx)
        incumbent = str(current.get("id") or "")
        options = self._model.candidates(ctx.config, incumbent)
        names = self._model.names_of(ctx.config, options)
        # The model may answer with a name or with a key; both count.
        choices: list[str] = []
        key_by_choice: dict[str, str] = {}
        for gid in options:
            choices.append(names.get(gid, gid))
            key_by_choice[names.get(gid, gid)] = gid
            choices.append(gid)
            key_by_choice[gid] = gid

        votes: list[dict[str, Any]] = []
        for agent in ctx.agents or []:
            if not isinstance(agent, dict):
                continue
            support = self._support_of(ctx, agent)
            weight = self._model.weight_for(agent)
            if weight <= 0:
                continue
            vote = self._ask(ctx, agent, options, names, key_by_choice, support, incumbent)
            vote["weight"] = weight
            votes.append(vote)

        tally = ballot.tally_ballots(
            [
                {
                    "choice": vote.get("choice"),
                    "strength": int(float(vote.get("strength", 0) or 0) * float(vote.get("weight", 0) or 0)),
                }
                for vote in votes
            ],
            options,
        )
        won = ballot.winner(tally, options)
        row = {
            "run": ps_state._state(ctx).get("run"),
            "day": ctx.clock.day,
            "incumbent": incumbent,
            "candidates": options,
            "names": names,
            "counts": tally.get("counts"),
            "weighted": tally.get("weighted"),
            "cast": tally.get("cast"),
            "winner": won,
            "note": str(note or "")[:200],
        }
        if ctx.recorder is not None:
            ctx.recorder.record("public_sector.election", row)
        if won:
            if won != incumbent:
                ctx.controller.intervene(
                    "public_sector.set_government",
                    ctx,
                    government=won,
                    note="选举",
                    source="election",
                )
            # A re-elected incumbent made the same promises again; they are
            # still promises.
            self._adopt_promises(ctx, won)
        return row

    def _support_of(self, ctx, agent) -> float:
        """The resident's support for the government in office."""
        record = ctx.agent_ext(agent, "public_opinion")
        try:
            return float(record.get("support", 0.5) or 0.0)
        except (TypeError, ValueError):
            return 0.5

    def _preference(self, ctx, agent, options) -> dict[str, float]:
        """What each candidate would pay this resident, by their own needs."""
        from gaworld.public_sector import policy

        groups = self._groups_of(ctx, agent)
        table = policy.governments(ctx.config)
        preference: dict[str, float] = {}
        for gid in options:
            amounts = policy.transfer_amounts(policy.policies_of(table.get(gid) or {}))
            preference[gid] = sum(
                float(value or 0.0) for key, value in amounts.items() if policy.TRANSFERS[key][0] in groups
            )
        return preference

    def _groups_of(self, ctx, agent) -> set[str]:
        """The groups a resident belongs to for the transfer programs."""
        from gaworld.economy import finance

        groups = {"everyone"}
        status = finance.employment_status(agent)
        if status == finance.UNEMPLOYED_STATUS:
            groups.add("unemployed")
        if status == "retired":
            groups.add("retired")
        return groups

    def _ask(self, ctx, agent, options, names, key_by_choice, support, incumbent) -> dict[str, Any]:
        """One resident's private ballot, with a deterministic fallback."""
        from gaworld.core import ballot

        preference = self._preference(ctx, agent, options)
        choice, strength = self._model.deterministic_ballot(support, options, incumbent, preference)
        say = ""
        if ctx.llm is not None:
            prompt = self._model.prompt_for(agent, options, names, support, incumbent)
            try:
                raw = ctx.llm(prompt, task="election", agent_id=agent.get("id"), on_failure="empty")
            except Exception:
                raw = ""
            if raw:
                vote = ballot.parse_ballot(raw, choices_of(options, names))
                picked = key_by_choice.get(str(vote.get("choice") or ""))
                if picked:
                    choice = picked
                    strength = int(vote.get("strength", strength) or strength)
                    say = str(vote.get("say") or "")
        return {"choice": choice, "strength": strength, "say": say}

    def _adopt_promises(self, ctx, winner) -> None:
        """The winner's promises become commitments."""
        from gaworld.public_sector import policy

        candidate = policy.governments(ctx.config).get(winner) or {}
        rows = self._model.promises_to_commitments(candidate, ctx.clock.day)
        state = ctx.plugin_state("public_sector")
        existing = state.setdefault("commitments", [])
        for row in rows:
            if any(
                str(other.get("lever")) == row["lever"] and not other.get("breached") for other in existing
            ):
                continue
            existing.append(row)
            if ctx.recorder is not None:
                ctx.recorder.record(
                    "public_sector.commitment",
                    {"run": state.get("run"), "day": ctx.clock.day, "event": "promised", **row},
                )


__all__ = ["ElectionsPlugin"]
