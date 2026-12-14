"""One step of the world, whichever pipeline drives it.

Two pipelines advance the simulation, and before this module they did not
agree on what a step *is*:

* the **tick pipeline** (``runner_tick_loop.TickLoop``) runs a real intra-day
  timeline and closes the day once;
* the **coarse pipeline** (``longrun`` + ``_run_fast_forward_step``) runs no
  ticks at all — it asks each agent for one period digest and settles it.

Both fire ``on_day_start`` / ``on_day_end``, both apply state deltas, both
write memory rows, both decay relationships. The two implementations were
kept in separate files and drifted: the tick path emitted the day-boundary
hooks with no ``period_days`` / ``coarse`` / ``period_end`` at all, so every
plugin had to guess with ``hook_ctx.get("period_days") or 1``; and the
"apply a digest to an agent" sequence was written out three times (fast
forward, cohort day, travel).

This module is the single definition of those two things:

:class:`DayBoundary`
    Where a step begins and ends, in sim days, and whether it ran any ticks.
    Constructed by the pipeline, never inferred by a handler.

:func:`emit_day_start` / :func:`emit_day_end`
    The only place the day-boundary hooks are emitted, so both pipelines hand
    plugins the same key set.

:func:`settle_digest`
    Apply one period digest to one agent: clamped state deltas, volatility
    jitter, social signals, relationship trajectories, new ties, intentions,
    goal progress, memory rows, relationship decay and Dunbar pruning. Every
    caller that has a digest and an agent goes through here.

Deliberately **not** merged: the diary. The tick path makes a full LLM diary
call, the coarse path writes a deterministic one; that difference is a cost
decision, not an accident, so it stays with the caller.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from gaworld.cognition.realism import relationship_update
from gaworld.goals import apply_goal_progress, save_agent_goals
from gaworld.memory.experience import save_agent_intentions, save_agent_relationships
from gaworld.sim._diary import _append_memory_record
from gaworld.sim.longrun import (
    _REL_DELTA_CAP,
    apply_random_jitter,
    apply_state_changes,
    jitter_scale_for,
    max_state_delta_for,
    randomness_level,
)
from gaworld.social.friendships import connect_pair, record_encounter
from gaworld.social.friendships import enabled as friendships_enabled
from gaworld.social.network import (
    apply_closeness_delta,
    decay_relationships,
    enforce_dunbar,
    form_tie,
)

# ---------------------------------------------------------------------------
# The boundary of a step
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DayBoundary:
    """The sim-day span one step covers.

    ``day`` is the day the hook is told about. Note the convention the coarse
    pipeline already relied on and this class now spells out: the *start* hook
    is told the chunk's first day and the *end* hook its last day, so
    ``opening().day != day`` whenever ``span_days > 1``. Both carry
    ``span_days``, which is how a handler knows how much time passed without
    diffing the two.

    ``coarse`` means "no intra-day ticks were run for this span" — true for
    every fast-forward step including the one-day unit, because that unit also
    compresses the day into a single digest. Subsystems that normally accrue
    per tick (wage income) use it to book an approximate amount instead of
    silently earning nothing.

    ``period_end`` marks the last chunk of the caller's step, for work that
    should happen once per step rather than once per chunk (goal reviews).
    """

    start_day: int
    end_day: int
    coarse: bool
    period_end: bool
    timeline: tuple[str, ...] = field(default=())
    #: Which day the hook is told about. ``None`` means ``end_day``; a
    #: start-of-span emission sets it to ``start_day`` (see :meth:`opening`).
    as_of: int | None = None

    def __post_init__(self) -> None:
        if self.end_day < self.start_day:
            raise ValueError(f"end_day {self.end_day} precedes start_day {self.start_day}")
        if self.as_of is not None and not (self.start_day <= self.as_of <= self.end_day):
            raise ValueError(f"as_of {self.as_of} is outside the span {self.start_day}..{self.end_day}")

    @property
    def span_days(self) -> int:
        return self.end_day - self.start_day + 1

    @property
    def day(self) -> int:
        """The day number a handler receives as ``day``."""
        return self.end_day if self.as_of is None else self.as_of

    @classmethod
    def intra_day(cls, day: int, timeline: Any = ()) -> DayBoundary:
        """A single day whose intra-day ticks actually ran."""
        return cls(
            start_day=int(day),
            end_day=int(day),
            coarse=False,
            period_end=True,
            timeline=tuple(str(t) for t in (timeline or ())),
        )

    @classmethod
    def coarse_chunk(cls, *, chunk_end: int, chunk_days: int, period_end: bool) -> DayBoundary:
        """One replayed chunk of a coarse step: ``chunk_days`` days ending at ``chunk_end``."""
        days = max(1, int(chunk_days))
        end = int(chunk_end)
        return cls(
            start_day=end - days + 1,
            end_day=end,
            coarse=True,
            period_end=bool(period_end),
        )

    @classmethod
    def coarse_period(cls, period: Any, *, period_end: bool = True) -> DayBoundary:
        """A whole coarse period at once, tags included (travel's absent days)."""
        days = max(1, int(period.days))
        end = int(period.end_day)
        return cls(
            start_day=end - days + 1,
            end_day=end,
            coarse=True,
            period_end=bool(period_end),
        )

    def opening(self) -> DayBoundary:
        """The same span, reported as of its first day (what ``on_day_start`` gets).

        The coarse pipeline has always told ``on_day_start`` where the chunk
        begins and ``on_day_end`` where it ends — for a 30-day chunk those are
        different days. Keeping both on one object makes that visible: the
        span is the same, only ``day`` moves.
        """
        return replace(self, as_of=self.start_day, timeline=())

    def hook_kwargs(self) -> dict[str, Any]:
        """The boundary fields every day-boundary handler can count on."""
        return {
            "day": self.day,
            "period_days": self.span_days,
            "coarse": self.coarse,
            "period_end": self.period_end,
            "timeline": list(self.timeline),
        }


def _emit(bus: Any, event: str, boundary: DayBoundary, context: dict[str, Any]) -> None:
    payload = dict(context)
    payload.update(boundary.hook_kwargs())
    bus.emit(event, **payload)


def emit_day_start(bus: Any, boundary: DayBoundary, **context: Any) -> None:
    """Fire ``on_day_start`` for ``boundary`` with the uniform key set."""
    _emit(bus, "on_day_start", boundary, context)


def emit_day_end(bus: Any, boundary: DayBoundary, **context: Any) -> None:
    """Fire ``on_day_end`` for ``boundary`` with the uniform key set."""
    _emit(bus, "on_day_end", boundary, context)


# ---------------------------------------------------------------------------
# Settling one digest onto one agent
# ---------------------------------------------------------------------------


@dataclass
class Settlement:
    """What :func:`settle_digest` actually changed, for logs and callers."""

    state_applied: dict[str, float] = field(default_factory=dict)
    jitter_applied: dict[str, float] = field(default_factory=dict)
    relationship_notes: list[str] = field(default_factory=list)
    memory_lines: list[str] = field(default_factory=list)
    goal_notes: list[str] = field(default_factory=list)


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def settle_digest(
    agent: dict[str, Any],
    digest: dict[str, Any],
    *,
    boundary: DayBoundary,
    unit: str,
    config: dict[str, Any] | None = None,
    realism_cfg: dict[str, Any] | None = None,
    goals_cfg: dict[str, Any] | None = None,
    agents_by_id: dict[int, dict] | None = None,
    tie_origin: str = "fast_forward",
    memory_time: str = "fast_forward",
    jitter: bool = True,
    decay: bool = True,
    stateful: bool = False,
    persist_memory: bool = True,
    state_history: dict[Any, dict[str, list]] | None = None,
    rng: Any = None,
) -> Settlement:
    """Apply ``digest`` to ``agent`` in place; return what changed.

    ``boundary`` says *when* this lands (the day memory rows are stamped with);
    ``unit`` says *how coarse* it is, which is what scales the delta cap and
    the jitter amplitude. They are not interchangeable: a ``unit="day"`` step
    can still be coarse (that is exactly what the one-day fast-forward is).

    ``realism_cfg`` is the human-realism block: social signals and
    relationship moves are meaningless without it, so ``None`` skips those
    stages entirely rather than half-applying them. ``goals_cfg=None`` skips
    goal progress (goals disabled). ``decay=False`` is for callers that run
    inside the day (travel), where the day-end pass will decay anyway.
    """
    day = boundary.day
    out = Settlement()

    # 1) State deltas, capped for the unit, then volatility jitter. Order
    #    matters: the jitter is a *volatility* term around the moved value, so
    #    applying it first would let the delta cap clip the noise, not the
    #    signal.
    out.state_applied = apply_state_changes(
        agent, digest.get("state_changes", {}), max_delta=max_state_delta_for(unit, config)
    )
    if jitter:
        out.jitter_applied = apply_random_jitter(
            agent,
            randomness=randomness_level(config),
            burst=bool(digest.get("burst")),
            rng=rng,
            scale=jitter_scale_for(unit),
        )

    # 2) Social signals → one interaction's worth of relationship nudge, then
    #    2b) relationship trajectories. A ping (`social`) is one interaction —
    #    the right unit for a tick, noise over a year. Over a long step what
    #    matters is the net drift, and whether the circle reorganised. Both are
    #    relationship work, so both switch on ``realism_cfg``.
    mutual = agents_by_id is not None and friendships_enabled(config or {})
    if realism_cfg is not None:
        for item in digest.get("social", []) or []:
            if not isinstance(item, dict):
                continue
            neighbor_id = _as_int(item.get("neighbor"))
            if neighbor_id is None:
                continue
            if mutual:
                if neighbor_id not in agents_by_id or neighbor_id not in agent.get("social_neighbors", []):
                    continue
                peer = agents_by_id[neighbor_id]
                change = record_encounter(agent, peer, day, item.get("signal", "neutral"))
                if change:
                    out.relationship_notes.append(f"#{neighbor_id} {change}")
                if stateful:
                    save_agent_relationships(neighbor_id, peer["relationships"], cfg=config)
                continue
            relationship_update(agent, neighbor_id, item.get("signal", "neutral"), realism_cfg)

        for move in digest.get("relationships", []) or []:
            if not isinstance(move, dict):
                continue
            applied = apply_closeness_delta(
                agent,
                move.get("neighbor"),
                move.get("closeness_delta", 0.0),
                current_day=day,
                max_delta=_REL_DELTA_CAP,
            )
            if applied:
                out.relationship_notes.append(
                    f"#{applied['key']} {applied['before']:.2f}→{applied['after']:.2f}"
                )
        for tie in digest.get("new_ties", []) or []:
            if not isinstance(tie, dict):
                continue
            if mutual:
                peer = agents_by_id.get(_as_int(tie.get("neighbor")))
                role = "acquaintance" if unit == "day" else tie.get("role", "acquaintance")
                if peer is not None and connect_pair(agent, peer, day, role=role, origin=tie_origin):
                    out.relationship_notes.append(f"+#{peer['id']}({role})")
                    if stateful:
                        save_agent_relationships(peer["id"], peer["relationships"], cfg=config)
                continue
            formed = form_tie(
                agent,
                tie.get("neighbor"),
                role=tie.get("role", "acquaintance"),
                current_day=day,
                tie_origin=tie_origin,
            )
            if formed is not None:
                out.relationship_notes.append(f"+#{tie.get('neighbor')}({tie.get('role')})")

    # 3) Next step's intentions.
    intentions = digest.get("intentions") or {}
    if isinstance(intentions, dict) and intentions:
        intentions = dict(intentions)
        intentions["day"] = day
        agent["intentions"] = intentions

    # 4) Goal progress.
    if goals_cfg is not None and isinstance(agent.get("goals"), dict) and agent["goals"]:
        agent["goals"], out.goal_notes = apply_goal_progress(
            agent["goals"], digest.get("goal_progress", []), day, config=goals_cfg
        )

    # 5) Memory rows. A day yields one; a month/year yields the milestone
    #    list, so memory density per simulated month stays comparable.
    raw = digest.get("memories") or [digest.get("memory", "")]
    for line in raw:
        text = str(line or "").strip()
        if not text:
            continue
        # A private runner commits memory_lines to its own store with the day.
        if persist_memory:
            _append_memory_record(agent, text, entry_type="memory", day=day, time_str=memory_time)
        out.memory_lines.append(text)

    # 6) Relationship decay + Dunbar prune. Decay is driven by the day gap
    #    since last contact, so a month/year step decays a month/year's worth
    #    in one call instead of needing the days replayed.
    if decay and realism_cfg is not None:
        decay_relationships(agent, current_day=day, cfg=realism_cfg)
        enforce_dunbar(agent)

    # 7) Persist the mutated pieces, when the run is stateful.
    if stateful:
        agent_id = agent.get("id")
        save_agent_intentions(agent_id, agent.get("intentions", {}), cfg=config)
        save_agent_relationships(agent_id, agent.get("relationships", {}), cfg=config)
        if goals_cfg is not None and isinstance(agent.get("goals"), dict) and agent["goals"]:
            save_agent_goals(agent_id, agent["goals"], (config or {}).get("memory_dir", "output/memory"))

    # 8) State history, one sample per step.
    if state_history is not None:
        agent_id = agent.get("id")
        for metric in state_history.get(agent_id, {}):
            if metric in agent.get("state", {}):
                state_history[agent_id][metric].append(agent["state"][metric])

    return out


__all__ = [
    "DayBoundary",
    "Settlement",
    "emit_day_end",
    "emit_day_start",
    "settle_digest",
]
