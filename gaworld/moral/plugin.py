"""MoralPlugin — the dark side, as a resident trait with consequences.

One seeding hook, several observers:

``agents.built``
    Draws the moral character once. Moral character is a trait, not a state:
    the realistic timescale of adult change is a decade, a run is days, so a
    per-day drift term would be noise dressed as psychology.
``action.candidates``
    Puts morally-charged options on the resident's menu. Without this the
    scorer has nothing to select — the action space the LLM generates has
    four types and none of them is an unfair share.
``action.selected``
    Accounts for what the resident actually did: prosocial acts bank moral
    credit, opportunistic acts spend it, and an opportunistic act that gets
    noticed spends it *hard*, which is what makes the next good deed
    attractive again.
``on_day_end``
    Decays moral credit slowly and reports the day's tally.

**And the reputation it costs.** A resident who is caught is punished twice:
once against themselves (the credit that licensed the next bad deed is gone)
and once against their standing (the people who saw it trust them less). The
second half is layer D of the design proposal and it lands on the
*relationship* — trust down, friction up, a betrayal recorded on the tie —
because the decision loop already reads those scalars off every tie. No new
scoring term, no new prompt segment: the neighbours withdraw from the actor
through the machinery that already made neighbours drift apart.

**Why the accounting lives on ``action.selected`` and not on a state update.**
The credit has to be attached to a *behaviour*, not to a mood, or it becomes
one more scalar that drifts. Credit that comes from having actually done
something is also credit that can be spent by having done something else,
which is the whole of the licensing effect.

**Moral credit and what one variable buys.** ``moral_credit`` accumulates when
a resident acts prosocially and is spent when they act opportunistically.
It is not a virtue score: it is a store of self-justification, and the
literature is unusually consistent about what that store does.

* **Satiation.** Banked credit *lowers* the pull of the next good deed. Good
  deeds are not infinitely appetising.
* **Licensing.** Banked credit *raises* the pull of the next bad deed (Gino &
  Ariely, 2010): people who have just been generous feel entitled to a small
  lapse.
* **Self-regulatory replenishment.** A lapse *lowers* the credit, so the next
  good deed pulls harder (Grandey & Coan, 2006 on self-regulation: people who
  fall short of their own standard feel the discomfort and behave more
  conformingly afterwards).

One variable, three documented effects, and the sign of each is set by which
mechanism moved it. Exposure intensifies the third: when hypocrisy is caught,
the rest of the standing is spent too, which is the second-order result
Freedman & Gino (2012) found — people who had been caught hypocritical went
on to behave *more* generously afterwards.

**What this plugin does not do yet.** The news travels at most two hops and
each retelling is weaker than the original, so a betrayal is contained rather
than total: in a dense city the actor does not lose every tie at once. It
also does not reach the actor's own memory — the resident knows they were
caught, and their neighbours know they were caught, but neither has written
it into what they *remember*.
"""

from __future__ import annotations

import csv
import math
import os
import random
from typing import Any

from gaworld.kernel import Plugin
from gaworld.logging_setup import get_logger
from gaworld.moral.candidates import candidates_for
from gaworld.moral.reputation import (
    REPUTATION_DEFAULTS,
    SOURCE_DIRECT,
    SOURCE_HEARSAY,
    apply_betrayal,
    decay_betrayal,
    signature_for,
    witness_candidates,
)
from gaworld.moral.traits import (
    ALL_CHANNELS,
    DARK_DIMENSIONS,
    DARK_WEIGHTS,
    DIMENSION_NAMES_ZH,
    DIMENSIONS,
    Z_CLIP,
    apply_credit,
    communal_of,
    darkness_of,
    moral_context,
    moral_credit_of,
    moral_tags,
    uniform,
)

_LOG = get_logger("gaworld.moral.plugin")

#: Population prior. The means are not zero on purpose.
#:
#: Psychopathy is a rare construct and the prior keeps it that way: a mean of
#: -0.40 with a sd of 0.60 puts roughly a quarter of the population above
#: +0.5 and very few above +1.0. Communal orientation is the other side of
#: the same coin — most people are somewhat other-oriented, so its mean is
#: positive. This prior is deliberately *not* rescaled to mean 0 / sd 1 the
#: way the Big Five prior is: rescaling would flatten the skew that is the
#: whole point of these constructs.
PRIOR_MEAN: dict[str, float] = {
    "mach": -0.10,
    "narc": -0.05,
    "psych": -0.40,
    "communal": 0.30,
}
PRIOR_SD: dict[str, float] = {
    "mach": 0.85,
    "narc": 0.90,
    "psych": 0.60,
    "communal": 1.00,
}

#: Off-diagonal correlations, in the ``DIMENSIONS`` order.
PRIOR_CORRELATIONS: dict[str, float] = {
    "machnarc": 0.45,
    "machpsych": 0.35,
    "narcpsych": 0.25,
    "machcommunal": -0.20,
    "narccommunal": -0.05,
    "psychcommunal": -0.30,
}

#: How likely an opportunistic act is to be noticed, given how many people
#: could see it. A private opportunity is worth about a third of a public
#: one, and the literature's "nobody is watching" effects are large in
#: exactly that direction.
NOTICE_BASE = 0.15
NOTICE_WITNESS = 0.55

#: How much of the banked credit survives an exposure. The rest is spent:
#: the resident can no longer claim the moral high ground, which is what
#: pushes the next good deed up.
EXPOSURE_CREDIT_SPENT = 0.60

#: How many of a witness's own ties the witness may tell. Small on purpose:
#: a witness is a person with a social life, not a broadcast tower.
GOSSIP_FANOUT = 2


def agent_name(agent: Any) -> str:
    """The display name of a resident, or an empty string."""
    if not isinstance(agent, dict):
        return ""
    return str(agent.get("name", "") or "")


def _cholesky(matrix: list[list[float]]) -> list[list[float]]:
    """Lower-triangular Cholesky factor, or a diagonal fallback.

    Hand-rolled rather than via numpy so the plugin has no hard numeric
    dependency. A correlation matrix assembled from independently-chosen
    pairwise values is not guaranteed positive definite, so a non-positive
    pivot falls back to zero — which degrades the draw towards independence
    instead of raising.
    """
    size = len(matrix)
    lower = [[0.0] * size for _ in range(size)]
    for i in range(size):
        for j in range(i + 1):
            total = sum(lower[i][k] * lower[j][k] for k in range(j))
            if i == j:
                pivot = matrix[i][i] - total
                lower[i][j] = math.sqrt(pivot) if pivot > 1e-9 else 0.0
            else:
                lower[i][j] = (matrix[i][j] - total) / lower[j][j] if lower[j][j] else 0.0
    return lower


def _covariance() -> list[list[float]]:
    size = len(DIMENSIONS)
    corr = [[1.0 if i == j else 0.0 for j in range(size)] for i in range(size)]
    for i in range(size):
        for j in range(i + 1, size):
            key = f"{DIMENSIONS[i]}{DIMENSIONS[j]}"
            value = PRIOR_CORRELATIONS.get(
                key, PRIOR_CORRELATIONS.get(f"{DIMENSIONS[j]}{DIMENSIONS[i]}", 0.0)
            )
            corr[i][j] = corr[j][i] = max(-0.95, min(0.95, float(value)))
    return [
        [corr[i][j] * PRIOR_SD[DIMENSIONS[i]] * PRIOR_SD[DIMENSIONS[j]] for j in range(size)]
        for i in range(size)
    ]


def _clip_score(value: Any) -> float:
    """Clip a score to the population's +-2.5 SD.

    Clipped **at write time**, not only on read, so the audit CSV shows the
    number that was actually in force rather than a raw draw that the read
    side would have quietly clipped anyway. Past +-2.5 SD the anchor sentences
    stop being describable, and a resident at the tail of the distribution
    should not be the one carrying an uninterpretable score into the record.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(-Z_CLIP, min(Z_CLIP, number))


def sample_prior(agent_ids: list[int], seed: int) -> dict[int, dict[str, float]]:
    """``agent id -> scores`` drawn from the population prior.

    Keyed by **agent id**, not by position in a list, and each id gets its
    **own** random stream rather than a share of one. The draw is therefore a
    pure function of ``(seed, agent id)``: a resident keeps the same moral
    character whether they are simulated alone or as part of a hundred, and
    whether they are the first or the fortieth name on the roster.

    Sharing one stream would make the character depend on who else is in the
    run — running agents ``[4, 5, 6]`` and then ``[4, 6]`` would give
    resident 6 a different moral character the second time, and the whole
    point of a trait is that it is decided before the run, not by it.
    """
    factor = _cholesky(_covariance())
    drawn: dict[int, dict[str, float]] = {}
    for agent_id in agent_ids:
        rng = random.Random(f"{seed}|{agent_id}")
        standard = [rng.gauss(0.0, 1.0) for _ in DIMENSIONS]
        values: dict[str, float] = {}
        for i, dim in enumerate(DIMENSIONS):
            total = sum(factor[i][k] * standard[k] for k in range(i + 1))
            values[dim] = total + PRIOR_MEAN[dim]
        drawn[agent_id] = values
    return drawn


def load_profiles(path: str) -> dict[int, dict[str, float]]:
    """Read calibrated scores from a CSV; ``{}`` when the file is absent.

    Same escape hatch the personality subsystem has: a calibrated file makes
    the scores reproducible and independent of the prior, and a fresh clone
    still runs without one.
    """
    if not path or not os.path.exists(path):
        return {}
    profiles: dict[int, dict[str, float]] = {}
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                try:
                    agent_id = int(row.get("id", ""))
                except (TypeError, ValueError):
                    continue
                values: dict[str, float] = {}
                for dim in DIMENSIONS:
                    try:
                        values[dim] = float(row.get(dim, ""))
                    except (TypeError, ValueError):
                        continue
                if len(values) == len(DIMENSIONS):
                    profiles[agent_id] = values
    except OSError as exc:
        _LOG.warning("moral: profile read failed: %s", exc)
    return profiles


class MoralPlugin(Plugin):
    id = "moral"

    # Moral character reads the agent state and the action space; it needs
    # neither the economy nor the LLM to be present.
    requires = ()

    def setup(self, ctx: Any) -> None:
        cfg = (getattr(ctx, "config", None) or {}).get("moral", {}) or {}
        self._cfg = cfg
        self.ctx = ctx
        self._rep = self._reputation_cfg()
        self._agents_by_id: dict[Any, Any] = {}
        self._reputation_rows: list[dict[str, Any]] = []
        if not cfg.get("enabled", False):
            return
        channels = self._channels()
        if not channels:
            _LOG.warning("moral: every channel is off; the subsystem is inert")
            return
        ctx.bus.on("agents.built", self._seed)
        ctx.bus.on("action.candidates", self._candidates)
        ctx.bus.on("action.selected", self._selected)
        ctx.bus.on("on_day_end", self._day_end, priority=5)

    # -- configuration ------------------------------------------------------

    def _reputation_cfg(self) -> dict[str, float]:
        """The reputation knobs, merged over the module defaults.

        The reputation layer is part of the ``rules`` channel: it is
        deterministic bookkeeping over ties, not prose. Turning the moral
        subsystem off therefore turns it off with it.
        """
        cfg = self._cfg.get("reputation", {}) or {}
        knobs = dict(REPUTATION_DEFAULTS)
        for key in REPUTATION_DEFAULTS:
            if key in cfg:
                knobs[key] = cfg[key]
        return knobs

    def _reputation_enabled(self) -> bool:
        cfg = self._cfg.get("reputation", {}) or {}
        if not cfg.get("enabled", True):
            return False
        return "rules" in self._channels()

    def _channels(self) -> list[str]:
        raw = self._cfg.get("channels", {}) or {}
        return [name for name in ALL_CHANNELS if raw.get(name, False)]

    def _tuning(self) -> dict[str, float]:
        from gaworld.moral.traits import TUNING_DEFAULTS

        cfg = self._cfg
        tuning = dict(TUNING_DEFAULTS)
        tuning.update(
            {
                "strength": float(cfg.get("strength", TUNING_DEFAULTS["strength"])),
                "amplitude": float(cfg.get("amplitude", TUNING_DEFAULTS["amplitude"])),
                "band": float(cfg.get("modifier_band", TUNING_DEFAULTS["band"])),
                "residual_ratio": float(cfg.get("residual_ratio", TUNING_DEFAULTS["residual_ratio"])),
                "licensing_discount": float(
                    cfg.get("licensing_discount", TUNING_DEFAULTS["licensing_discount"])
                ),
                "licensing_bonus": float(cfg.get("licensing_bonus", TUNING_DEFAULTS["licensing_bonus"])),
                "scarcity_damping": float(cfg.get("scarcity_damping", TUNING_DEFAULTS["scarcity_damping"])),
                "witness_damping": float(cfg.get("witness_damping", TUNING_DEFAULTS["witness_damping"])),
                "gain_weight": float(cfg.get("gain_weight", TUNING_DEFAULTS["gain_weight"])),
                "cost_weight": float(cfg.get("cost_weight", TUNING_DEFAULTS["cost_weight"])),
            }
        )
        return tuning

    def _prompt_knobs(self) -> dict[str, float]:
        from gaworld.moral.anchors import PROMPT_DEFAULTS

        cfg = self._cfg.get("prompt", {}) or {}
        knobs = dict(PROMPT_DEFAULTS)
        knobs.update(
            {
                "midpoint": float(cfg.get("render_midpoint", PROMPT_DEFAULTS["midpoint"])),
                "spread": float(cfg.get("render_spread", PROMPT_DEFAULTS["spread"])),
                "strong_z": float(cfg.get("strong_z", PROMPT_DEFAULTS["strong_z"])),
                "max_dims": float(cfg.get("max_dims", PROMPT_DEFAULTS["max_dims"])),
                "floor_z": float(cfg.get("floor_z", PROMPT_DEFAULTS["floor_z"])),
            }
        )
        return knobs

    # -- seeding ------------------------------------------------------------

    def _seed(self, hook_ctx: dict[str, Any]) -> None:
        ctx = hook_ctx["sim"]
        agents = hook_ctx.get("agents") or []
        if not agents:
            return
        cfg = self._cfg
        profiles = load_profiles(str(cfg.get("profile_path", "") or ""))

        roster: list[tuple[Any, int]] = []
        for agent in agents:
            try:
                roster.append((agent, int(agent["id"])))
            except (KeyError, TypeError, ValueError):
                continue
        # The reputation layer needs to reach the *other* residents: who
        # witnessed an act, and who they told. Index them once here.
        self._agents_by_id = {agent_id: agent for agent, agent_id in roster}
        prior = sample_prior(
            [agent_id for _agent, agent_id in roster],
            int(cfg.get("sampling", {}).get("seed", 20261122)),
        )

        channels = self._channels()
        tuning = self._tuning()
        knobs = self._prompt_knobs()

        assigned: list[tuple[Any, dict[str, float], str]] = []
        for agent, agent_id in roster:
            profile = profiles.get(agent_id)
            if profile:
                values = dict(profile)
                source = "calibrated"
            else:
                values = prior.get(agent_id, {})
                source = "prior_sampled"
            if not values:
                continue
            assigned.append((agent, values, source))

        for agent, values, source in assigned:
            record = ctx.agent_ext(agent, self.id)
            record.update(
                {
                    "v": 1,
                    "channels": list(channels),
                    "tuning": dict(tuning),
                    "prompt": dict(knobs),
                    "source": source,
                }
            )
            record.update({dim: round(_clip_score(values.get(dim, 0.0)), 4) for dim in DIMENSIONS})
            state = agent.setdefault("state", {})
            state.setdefault("moral_credit", 0.0)
            state.setdefault("moral_exposure", 0)
            state.setdefault("moral_transgression", 0)

        self._dump(ctx, assigned, channels)
        self._report(assigned, channels)
        self._record(
            ctx,
            "moral.seeded",
            {
                "agents": len(assigned),
                "channels": list(channels),
                "sources": sorted({source for _, _, source in assigned}),
                "tuning": dict(tuning),
            },
        )

    # -- the menu -----------------------------------------------------------

    def _candidates(self, context: dict[str, Any]) -> list[str]:
        """Contribute morally-charged options for this activity.

        The collect semantics of ``action.candidates`` merge every plugin's
        contribution, so this returns only the moral ones and lets the
        scorer decide.
        """
        if "rules" not in self._channels():
            return []
        agent = context.get("agent")
        if not isinstance(agent, dict):
            return []
        return candidates_for(
            agent,
            context.get("activity", ""),
            location=context.get("location", ""),
            day=context.get("day", 0),
        )

    # -- the accounting -----------------------------------------------------

    def _selected(self, value: Any, context: dict[str, Any]) -> None:
        """Account for the action the resident actually took.

        Returns ``None`` so the pipeline keeps the value: this is an
        observer, not a filter.
        """
        agent = context.get("agent")
        if not isinstance(agent, dict):
            return None
        action = str(value or "")
        if not action:
            return None
        tags = moral_tags(action)
        if not tags:
            return None

        situation = moral_context(agent, context.get("activity", ""), context.get("location", ""))
        state = agent.setdefault("state", {})
        day = context.get("day", 0)

        if "prosocial" in tags:
            gain = self._cfg.get("credit_gain", 0.12)
            cost = self._action_cost(action)
            # A good deed that cost the actor banks more standing than one
            # that was free.
            delta = float(gain) * (0.5 + 0.5 * cost)
            apply_credit(agent, delta)
            state["moral_prosocial"] = int(state.get("moral_prosocial", 0)) + 1
            self._record(
                self.ctx,
                "moral.prosocial",
                {
                    "agent": agent.get("id"),
                    "day": day,
                    "action": action,
                    "credit": moral_credit_of(agent),
                },
            )
            return None

        # An opportunistic act spends the standing it was paid for, whether or
        # not anybody saw it. Self-justification is consumed by the act
        # itself; being caught is what makes the bill larger.
        apply_credit(agent, -self._cfg.get("transgression_penalty", 0.15))
        state["moral_transgression"] = int(state.get("moral_transgression", 0)) + 1
        noticed = uniform(agent, f"moral:notice:{day}:{context.get('activity', '')}:{action}") < (
            NOTICE_BASE + NOTICE_WITNESS * situation["witness"]
        )
        if noticed:
            state["moral_exposure"] = int(state.get("moral_exposure", 0)) + 1
            # Being caught costs the rest of the standing. This is the
            # mechanism behind Freedman & Gino (2012): the resident can no
            # longer claim the moral high ground, and a resident whose
            # standing was just spent is measurably *more* likely to do the
            # next good deed.
            apply_credit(agent, -moral_credit_of(agent) * EXPOSURE_CREDIT_SPENT)
            self._record(
                self.ctx,
                "moral.exposure",
                {
                    "agent": agent.get("id"),
                    "day": day,
                    "action": action,
                    "witness": round(situation["witness"], 3),
                    "credit": moral_credit_of(agent),
                },
            )
        self._record(
            self.ctx,
            "moral.transgression",
            {
                "agent": agent.get("id"),
                "day": day,
                "action": action,
                "noticed": noticed,
                "darkness": round(darkness_of(agent), 3),
                "communal": round(communal_of(agent), 3),
            },
        )
        if noticed:
            self._spread_reputation(agent, action, day, situation["witness"])
        return None

    # -- the reputation -----------------------------------------------------

    def _spread_reputation(
        self,
        actor: Any,
        action: str,
        day: int,
        witness_level: float,
    ) -> list[dict[str, Any]]:
        """Hand the news to whoever saw it, and to whoever they tell.

        The effect lands on the *tie*: trust falls, friction rises, and the
        betrayal is recorded on the relationship. That is deliberate — the
        decision loop already reads those scalars off every tie and turns
        them into ``relation_pull`` and ``relation_friction``, so the
        neighbours withdraw from the actor through machinery that is already
        there. No new scoring term, no new prompt segment.

        Being *noticed* and being *seen* are different. An act can be noticed
        with nobody close enough to say what they saw — a camera, a
        complaint, a colleague who found out later. The news only travels
        when somebody actually witnessed it, and then it travels through the
        social graph: a witness may pass it on, and a secondhand report costs
        the actor's standing less than seeing it yourself.
        """
        if not self._reputation_enabled():
            return []
        rep = self._rep
        max_witnesses = int(rep["max_witnesses"])
        if max_witnesses <= 0:
            return []
        actor_id = actor.get("id")
        severity = self._severity_of(action)
        if severity <= 0:
            return []

        candidates = witness_candidates(actor, max_witnesses=max_witnesses)
        witnesses: list[tuple[Any, str]] = []
        for key, _closeness in candidates:
            other = self._other_agent(key)
            if other is None:
                continue
            # The same situational ``witness`` that damps the exploitative
            # pull decides who was in a position to see it: a private
            # opportunity is one nobody was around for.
            if uniform(actor, f"moral:witness:{day}:{action}:{key}") >= float(witness_level):
                continue
            witnesses.append((other, key))

        arrivals: list[dict[str, Any]] = []
        signature = signature_for(actor_id, day, action)
        max_hops = int(rep["max_hops"])
        gossip_p = float(rep["gossip_probability"])
        hearsay = float(rep["hearsay_factor"])

        seen: set[str] = {str(actor_id)}
        frontier: list[tuple[Any, int]] = []
        for other, key in witnesses:
            seen.add(key)
            record = self._bank(
                other,
                actor,
                day=day,
                action=action,
                severity=severity,
                source=SOURCE_DIRECT,
                signature=signature,
            )
            if record is not None:
                arrivals.append(record)
            frontier.append((other, 1))

        # The spread. Bounded on two axes: how far the news travels (hops)
        # and how reliably it travels at all (per-node probability). Without
        # both, one bad act in a dense city would cost the actor every tie
        # they had — a different and much more violent world than this one.
        while frontier:
            holder, hop = frontier.pop(0)
            if hop >= max_hops:
                continue
            for key, _closeness in witness_candidates(holder, max_witnesses=GOSSIP_FANOUT):
                if key in seen:
                    continue
                target = self._other_agent(key)
                if target is None:
                    continue
                if uniform(holder, f"moral:gossip:{day}:{action}:{key}") >= gossip_p:
                    # This holder kept it to themselves. The target has not
                    # heard anything, so it must stay reachable for whoever
                    # else might tell them — marking it seen here would
                    # silently close off every other path to them.
                    continue
                seen.add(key)
                record = self._bank(
                    target,
                    actor,
                    day=day,
                    action=action,
                    severity=severity * (hearsay**hop),
                    source=SOURCE_HEARSAY,
                    signature=signature,
                )
                if record is not None:
                    arrivals.append(record)
                frontier.append((target, hop + 1))

        if arrivals:
            self._record(
                self.ctx,
                "moral.reputation",
                {
                    "agent": actor_id,
                    "day": day,
                    "action": action,
                    "witnesses": len(witnesses),
                    "arrivals": len(arrivals),
                    "direct": sum(1 for row in arrivals if row.get("source") == SOURCE_DIRECT),
                    "hearsay": sum(1 for row in arrivals if row.get("source") == SOURCE_HEARSAY),
                },
            )
            self._reputation_rows.extend(arrivals)
        return arrivals

    def _bank(
        self,
        holder: Any,
        actor: Any,
        *,
        day: int,
        action: str,
        severity: float,
        source: str,
        signature: str,
    ) -> dict[str, Any] | None:
        """Write one betrayal onto the tie between ``holder`` and the actor."""
        if not isinstance(holder, dict) or not isinstance(actor, dict):
            return None
        actor_id = actor.get("id")
        relationships = holder.get("relationships")
        if not isinstance(relationships, dict):
            return None
        item = relationships.get(str(actor_id))
        if not isinstance(item, dict):
            return None
        rep = self._rep
        record = apply_betrayal(
            item,
            day=day,
            action=action,
            severity=severity,
            source=source,
            from_id=actor_id,
            signature=signature,
            trust_hit=float(rep["trust_hit"]),
            friction_rise=float(rep["friction_rise"]),
            closeness_hit=float(rep["closeness_hit"]),
            max_history=int(rep["max_history"]),
        )
        if record is None:
            return None
        return {
            "day": int(day),
            "actor": actor_id,
            "actor_name": agent_name(actor),
            "target": holder.get("id"),
            "target_name": agent_name(holder),
            "source": source,
            "severity": record["severity"],
            "trust": record["trust"],
            "friction": record["friction"],
            "closeness": record["closeness"],
            "action": action,
        }

    def _other_agent(self, key: str) -> Any:
        """The resident behind a tie key, or None when they are not on file."""
        try:
            agent_id = int(key)
        except (TypeError, ValueError):
            agent_id = key
        return self._agents_by_id.get(agent_id)

    def _severity_of(self, action: str) -> float:
        """How much the act costs the actor's standing.

        The size of the unfair share is what makes the betrayal bigger: a
        resident who took a small advantage is not remembered the way one
        who took a large one is.
        """
        from gaworld.moral.catalog import cost_gain

        _cost, gain = cost_gain(action)
        return max(0.0, min(1.0, float(gain)))

    def _action_cost(self, action: str) -> float:
        from gaworld.moral.catalog import cost_gain

        cost, _gain = cost_gain(action)
        return cost

    # -- day end ------------------------------------------------------------

    def _day_end(self, context: dict[str, Any]) -> None:
        """Let the two moral scores fade, so last week does not license today.

        The credit fade is **proportional**, not a flat subtraction: a flat one
        would reach zero after a fixed number of days and turn the credit
        into a hard cutoff rather than a fade. It is also scaled by the
        length of the period, because in long-horizon fast-forward one
        day-end emission can cover a month or a year, and a year-old good
        deed should not be licensing anything today.

        The betrayal fade works the same way, and for the same reason: what
        happened happened — the history stays — but how hot it is cools, so a
        betrayal from last spring is not still costing the actor their ties.
        """
        days = int(context.get("period_days", 1) or 1)
        agents = context.get("agents") or getattr(self.ctx, "agents", None) or []
        self._decay_credit(agents, days)
        self._decay_reputation(agents, days)
        self._flush_reputation()

    def _decay_credit(self, agents: list[Any], days: int) -> None:
        rate = float(self._cfg.get("credit_decay", 0.06))
        if rate <= 0:
            return
        factor = max(0.0, 1.0 - rate) ** max(1, days)
        for agent in agents:
            if not isinstance(agent, dict):
                continue
            credit = moral_credit_of(agent)
            if credit <= 0:
                continue
            apply_credit(agent, credit * (factor - 1.0))

    def _decay_reputation(self, agents: list[Any], days: int) -> None:
        """Cool the betrayal score on every tie that carries one."""
        if not self._reputation_enabled():
            return
        rate = float(self._rep.get("betrayal_decay", 0.03))
        if rate <= 0:
            return
        for agent in agents:
            if not isinstance(agent, dict):
                continue
            relationships = agent.get("relationships")
            if not isinstance(relationships, dict):
                continue
            for item in relationships.values():
                if not isinstance(item, dict):
                    continue
                if "betrayal" not in item:
                    continue
                decay_betrayal(item, rate, days)

    def _flush_reputation(self) -> None:
        """Append the day's reputation arrivals to the audit CSV.

        Appended rather than rewritten, because the interesting object is the
        *flow* of news — who saw it, who was told, how far it travelled — and
        a file that only holds the last day cannot show that.
        """
        rows = self._reputation_rows
        if not rows:
            return
        out_dir = str(self._cfg.get("output_dir", "output/moral") or "output/moral")
        path = os.path.join(out_dir, "reputation.csv")
        try:
            os.makedirs(out_dir, exist_ok=True)
            exists = os.path.exists(path) and os.path.getsize(path) > 0
            with open(path, "a", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                if not exists:
                    writer.writerow(
                        [
                            "day",
                            "actor",
                            "actor_name",
                            "target",
                            "target_name",
                            "source",
                            "severity",
                            "trust",
                            "friction",
                            "closeness",
                            "action",
                        ]
                    )
                for row in rows:
                    writer.writerow(
                        [
                            row.get("day"),
                            row.get("actor"),
                            row.get("actor_name"),
                            row.get("target"),
                            row.get("target_name"),
                            row.get("source"),
                            row.get("severity"),
                            row.get("trust"),
                            row.get("friction"),
                            row.get("closeness"),
                            row.get("action"),
                        ]
                    )
        except OSError as exc:
            _LOG.warning("moral: reputation dump failed: %s", exc)
        finally:
            self._reputation_rows = []

    # -- what the operator is told -------------------------------------------

    def _report(
        self,
        assigned: list[tuple[Any, dict[str, float], str]],
        channels: list[str],
    ) -> None:
        total = len(assigned)
        if not total:
            return
        dark = communal = 0
        for _agent, values, _source in assigned:
            darkness = sum(DARK_WEIGHTS[dim] * float(values.get(dim, 0.0)) for dim in DARK_DIMENSIONS)
            if darkness > 0.75:
                dark += 1
            if float(values.get("communal", 0.0)) > 0.75:
                communal += 1
        print(
            "🌒 道德取向已就绪："
            f"{total} 人（阴暗倾向明显 {dark} / 共同体导向明显 {communal}），"
            f"启用通道 {'+'.join(channels) if channels else '无'}"
        )
        print(
            "   ℹ️  阴暗倾向只提高特定处境下的概率，不会取消利他行为；"
            "记录在 output/moral/agent_moral.csv，事件见 moral.* 记录"
        )

    def _dump(
        self,
        ctx: Any,
        assigned: list[tuple[Any, dict[str, float], str]],
        channels: list[str],
    ) -> None:
        """Write the scores actually in force, so a run cannot be misread."""
        out_dir = str(self._cfg.get("output_dir", "output/moral") or "output/moral")
        try:
            os.makedirs(out_dir, exist_ok=True)
            path = os.path.join(out_dir, "agent_moral.csv")
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["id", "name", *DIMENSIONS, "source", "channels"])
                for agent, values, source in assigned:
                    writer.writerow(
                        [
                            agent.get("id"),
                            agent.get("name", ""),
                            *[round(float(values.get(dim, 0.0)), 4) for dim in DIMENSIONS],
                            source,
                            "|".join(channels),
                        ]
                    )
        except OSError as exc:
            _LOG.warning("moral: score dump failed: %s", exc)

    def _record(self, ctx: Any, event: str, payload: dict[str, Any]) -> None:
        try:
            ctx.recorder.record(event, payload)
        except Exception as exc:  # pragma: no cover - recorder is best-effort
            _LOG.warning("moral: recording %s failed: %s", event, exc)


__all__ = [
    "DARK_DIMENSIONS",
    "DIMENSION_NAMES_ZH",
    "PRIOR_CORRELATIONS",
    "PRIOR_MEAN",
    "PRIOR_SD",
    "MoralPlugin",
    "load_profiles",
    "sample_prior",
]
