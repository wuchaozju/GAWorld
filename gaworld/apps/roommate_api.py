"""Dashboard backend for 同居模式 (Roommate Mode), the playground's tenth game.

Pick 2–6 residents, give them a one-line apartment vibe (the player writes it,
the game does not), and watch them live together. The game is the playground's
first *long-lived* one: the others answer in a few seconds, finish, and yield a
result. A roommate session keeps running: every "tick" of virtual time the
residents continue or finish activities, bump into each other in rooms, and (sometimes)
talk — the play observes rather than plays, and the model is only called when
something interesting actually happens, so the cost stays bounded.

Five things worth knowing before reading the code:

* **Apartment is fixed; residents are the variable.** The floor plan is a
  constant — kitchen, living room, master bedroom, second bedroom, study,
  bathroom, balcony — so the player can draw it once and read it every time.
  Residents take the five bedrooms in move-in order and share common areas.
* **Activity drives co-presence.** Each resident has an ``activity`` and a
  room. Meeting in a shared room can spark an interaction, as can an
  invitation to discuss chores. Cooking raises the chance of conversation,
  while studying alone lowers it. Idle ticks cost no model calls.
* **One model call per interaction, structured JSON.** The prompt asks for a
  short dialogue line, an inner thought, a mood delta, and a relationship
  delta with whoever triggered it. ``first_json_object`` and a tiny
  post-processor turn whatever the model says into a row in the event log;
  no judge call is needed because every dial is what the model reports.
* **Time is virtual.** The clock starts at the chosen hour (08:00 by
  default). Each tick advances it by ``tick_minutes`` (default 5), capped
  at the deadline. Reading a session leaves its clock unchanged.
* **Everything stays in memory.** A roommate session lives in a dict, like a
  persuasion session, and the city bundle is never written back. Sessions
  can be reopened after a page reload until evicted or the service restarts.

Conventions follow :mod:`gaworld.apps.games_api` and
:mod:`gaworld.apps.competence_api`: a long-lived in-memory session, an
``ownership`` stamp for accounts mode, and every LLM entry point injectable
(``reaction_fn=``) so tests never touch a provider. Nothing here writes to a
city bundle — a game is a sandbox, not a simulation run.
"""

from __future__ import annotations

import contextvars
import random
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from gaworld.accounts import ownership
from gaworld.apps import roommate_dishes, roommate_engagement
from gaworld.apps.games_api import first_json_object, load_persona, persona_block
from gaworld.apps.roommate_context import context_block, contradiction, remember
from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.dashboard.roommate_api")

#: A small pool for the *interaction* model calls. Interactions can take
#: several seconds each, and the front-end ticks every 250 ms — running
#: them synchronously would block ``tick()`` and stall the dashboard. Each
#: pending call is dispatched here; the worker thread appends the resulting
#: :class:`Event` to the session's event log when the model replies (or
#: silently drops it on failure).
_INTERACTION_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="roommate")

#: How long a single model call may hang before we cut it off and surface
#: a placeholder event. Most providers return in under 30 s; we give 90 s
#: of slack for slow local models, but never wait longer — a hung call
#: would otherwise stall the event log indefinitely (the player sees no
#: bubbles, no relationship updates, just endless movement).
_INTERACTION_TIMEOUT = 90.0

#: Residents in one session. Two is "roommates", six is "a share house".
MIN_AGENTS = 2
MAX_AGENTS = 6

#: Hour of the first frame when the player leaves the clock at its default.
DEFAULT_START_HOUR = 8

#: Virtual minutes per tick. 5 minutes keeps dialogue density believable
#: (you don't talk to your roommate every five minutes of real time, but you
#: do talk to them every five minutes of *interesting* time).
DEFAULT_TICK_MINUTES = 5

#: A session goes on for this many virtual hours before it stops generating
#: new events on its own. The player can end it sooner; the budget is here so
#: a forgotten session doesn't leak forever. ``24`` is one full day — long
#: enough to see the night-cycle (lights dim, residents head home) without
#: leaving a runaway session on the dashboard.
DEFAULT_MAX_HOURS = 24

#: Wall-clock hour at which residents get nudged towards their bedrooms
#: and the apartment's lights dim. ``22`` is the natural "good night" beat.
NIGHT_HOUR = 22
#: Wall-clock hour at which the apartment wakes up again. ``6`` is a soft
# dawn — light returns, residents start moving.
DAWN_HOUR = 6

#: How many ticks the simulation may advance on a single ``tick`` call from
#: the front-end. Larger values let the player fast-forward without
#: flooding the page; smaller values let them see a per-tick board.
MAX_TICKS_PER_REQUEST = 6

#: Resident activity vocabulary. An activity is always paired with a room.
ACTIVITIES: tuple[str, ...] = (
    "做早餐",
    "吃早餐",
    "看书",
    "写日记",
    "处理工作邮件",
    "打电话",
    "刷短视频",
    "打扫房间",
    "做午餐",
    "吃午餐",
    "午睡",
    "健身",
    "练琴",
    "画一会儿画",
    "发呆",
    "下楼散步",
    "打电话给家人",
    "洗衣服",
    "晾衣服",
    "做晚餐",
    "吃晚餐",
    "追剧",
    "看窗外",
    "跟宠物玩",
    "泡茶",
    "洗澡",
    "睡前阅读",
)

#: Room catalogue. The floor plan is the same in every session so the SVG on
#: the front-end can be hand-drawn once.
ROOMS: tuple[dict[str, Any], ...] = (
    {"id": "kitchen", "label": "厨房", "x": 60, "y": 60, "w": 160, "h": 110},
    {"id": "living", "label": "客厅", "x": 230, "y": 60, "w": 200, "h": 140},
    # Five single-occupancy bedrooms stacked on the right side. The
    # names follow the original "master / second" for backwards
    # compatibility, but ``third`` / ``fourth`` / ``fifth`` were added
    # so a 3–6 person session still gives every resident a private room.
    # The front-end draws the matching sprite for each label.
    {"id": "master", "label": "主卧", "x": 440, "y": 60, "w": 90, "h": 70},
    {"id": "second", "label": "次卧①", "x": 540, "y": 60, "w": 90, "h": 70},
    {"id": "third", "label": "次卧②", "x": 640, "y": 60, "w": 90, "h": 70},
    {"id": "fourth", "label": "次卧③", "x": 440, "y": 140, "w": 90, "h": 70},
    {"id": "fifth", "label": "次卧④", "x": 540, "y": 140, "w": 90, "h": 70},
    {"id": "study", "label": "书房", "x": 60, "y": 190, "w": 130, "h": 120},
    {"id": "bath", "label": "卫生间", "x": 200, "y": 190, "w": 110, "h": 90},
    {"id": "balcony", "label": "阳台", "x": 320, "y": 210, "w": 110, "h": 100},
    {"id": "hallway", "label": "走廊", "x": 440, "y": 220, "w": 290, "h": 90},
)

#: Rooms a resident can be assigned to sleep in. The first picked gets
#: the master; the rest get the next free bedroom in the list. With 5
#: bedrooms the simulation supports up to 5 residents each with a
#: private room (and one extra gets shared — which is still less weird
#: than stacking three people in the same ``second`` cell).
SLEEP_ROOMS: tuple[str, ...] = ("master", "second", "third", "fourth", "fifth")

#: Activity → room mapping. The simulation picks an activity first, then
#: routes it to the matching room. Activities not in this dict fall back to
#: the living room so the resident is never "nowhere".
ACTIVITY_ROOM: dict[str, str] = {
    "做早餐": "kitchen",
    "吃早餐": "kitchen",
    "做午餐": "kitchen",
    "吃午餐": "kitchen",
    "做晚餐": "kitchen",
    "帮忙备菜": "kitchen",
    "拿饮料": "kitchen",
    "洗手": "kitchen",
    "洗碗": "kitchen",
    "吃晚餐": "kitchen",
    "看书": "study",
    "写日记": "study",
    "处理工作邮件": "study",
    "练琴": "study",
    "画一会儿画": "study",
    "刷短视频": "living",
    "打电话": "living",
    "看电视": "living",
    "追剧": "living",
    "健身": "living",
    "跟宠物玩": "living",
    "打电话给家人": "living",
    # "Personal" activities don't have a single room — residents fall
    # back to their own bedroom (see ``_activity_to_room``). The bare
    # ``master`` here is kept for backwards-compatibility (the model
    # still emits these activity names); the resolver below picks the
    # resident's actual bedroom when the activity is private.
    "洗澡": "bath",
    "洗衣服": "bath",
    "晾衣服": "balcony",
    "下楼散步": "balcony",
    "泡茶": "kitchen",
    "打扫房间": "living",
}


#: Personal activities — the destination is *this* resident's own bedroom,
#: not a shared one. Listed here so the activity→room resolver can pick
#: the right room per resident instead of a single hard-coded one.
_PERSONAL_ACTIVITIES: frozenset[str] = frozenset(
    {
        "午睡",
        "睡前阅读",
        "发呆",
        "看窗外",
        "睡觉",
    }
)


def _activity_to_room(activity: str, resident: Resident) -> str:
    """Map an activity to a room id, honouring a resident's own bedroom
    for personal activities. The activity is the model-written verb; the
    resident carries the room it should land in (mostly relevant for
    private activities, which the resolver can place in the
    resident's bedroom rather than a shared one)."""
    if activity in _PERSONAL_ACTIVITIES:
        return resident.bedroom or ACTIVITY_ROOM.get(activity, "living")
    return ACTIVITY_ROOM.get(activity, "living")


#: Activities that hint "I am busy / in my own world" — used to dampen
#: the probability of an interaction when two residents meet in a room.
SOLO_ACTIVITIES: frozenset[str] = frozenset(
    {
        "看书",
        "写日记",
        "处理工作邮件",
        "练琴",
        "画一会儿画",
        "午睡",
        "睡前阅读",
        "发呆",
        "洗澡",
    }
)

#: Mood label thresholds. The continuous -1..+1 score is bucketed so the
#: dashboard can show a coloured chip without a chart library.
MOOD_LABELS: tuple[tuple[float, str], ...] = (
    (0.6, "兴高采烈"),
    (0.2, "心情不错"),
    (-0.2, "平平淡淡"),
    (-0.6, "有点低落"),
    (-1.1, "情绪崩溃"),
)

#: A resident's mood drifts toward 0 over time even when nothing happens,
#: so a great first hour doesn't stay great forever.
MOOD_DECAY_PER_TICK = 0.02

#: Relationship score: -100 (actively dislike) .. +100 (best friends). One
#: interaction nudges it by a small amount; the model is asked for a delta.
RELATIONSHIP_DECAY_PER_TICK = 1.0

#: Probability a co-present pair triggers an interaction in a given tick,
#: after activity adjustment. Two busy residents rarely talk; two idle ones
#: in the kitchen usually do.
BASE_INTERACTION_PROB = 0.55

#: Number of recent events available in dashboard snapshots and diary downloads.
MAX_EVENTS = 200

#: How much of the profile goes into the persona block. Big enough for
#: personality + voice + values, small enough that a six-person session
#: still fits two of them in one prompt.
PERSONA_CHARS = 1100

_VOICE_RULES = (
    "用第一人称说话,像真人微信聊天一样。不要扮演助手,不要说「作为一个 AI」,不要罗列要点,不要复述对方的话。"
)


# ---------------------------------------------------------------------------
# LLM entry points
# ---------------------------------------------------------------------------


def _call_llm(prompt: str, *, task: str, temperature: float) -> str:
    from gaworld.llm.providers import call_llm

    return str(call_llm(prompt, task=task, temperature=temperature, allow_fallback=True))


def _default_reaction_llm(prompt: str) -> str:
    return _call_llm(prompt, task="games.roommate", temperature=0.8)


# ---------------------------------------------------------------------------
# Resident + session state
# ---------------------------------------------------------------------------


@dataclass
class Resident:
    """One resident in the apartment."""

    agent_id: int
    name: str
    age: int
    gender: str
    job: str
    profile_md: str
    #: Room id from :data:`ROOMS`. ``None`` until the session starts.
    bedroom: str | None = None
    #: What they are doing *this* tick.
    activity: str = ""
    #: Where they are *this* tick.
    room: str = "living"
    #: -1 (崩溃) .. +1 (兴高采烈), bucketed by :data:`MOOD_LABELS`.
    mood: float = 0.0
    #: Avatar emoji chosen for the dashboard tile.
    emoji: str = "🙂"

    activity_until: int = 0  # absolute virtual minute of the next activity decision
    paused_dinner: int = 0  # minutes of kitchen work still needed
    helping_cook: int | None = None
    dinner_day: int = -1

    def to_dict(self, clock: int) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "name": self.name,
            "age": self.age,
            "gender": self.gender,
            "job": self.job,
            "bedroom": self.bedroom,
            "activity": self.activity,
            "activity_remaining": max(0, self.activity_until - clock),
            "dinner_remaining": (
                max(0, self.activity_until - clock) if self.activity == "做晚餐" else self.paused_dinner
            ),
            "room": self.room,
            "mood": round(self.mood, 2),
            "mood_label": _mood_label(self.mood),
            "emoji": self.emoji,
        }


@dataclass
class Event:
    """One row in the event stream."""

    seq: int
    tick: int
    at: float  # wall clock when it was generated
    kind: str  # "interact" | "alone" | "move" | "scene" | "direct"
    actor_ids: list[int] = field(default_factory=list)
    room: str = ""
    dialogue: str = ""
    thought: str = ""
    #: Ordered list of {"who": name, "text": "..."} so the front-end can
    #: play a turn-by-turn bubble instead of splitting a packed ``dialogue``
    #: string by line. Populated for ``interact`` and ``direct`` events.
    turns: list[dict[str, str]] = field(default_factory=list)
    mood_delta: float = 0.0
    relationship_delta: dict[str, float] = field(default_factory=dict)
    note: str = ""
    virtual_clock: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "tick": self.tick,
            "at": self.at,
            "kind": self.kind,
            "actor_ids": list(self.actor_ids),
            "room": self.room,
            "dialogue": self.dialogue,
            "thought": self.thought,
            "turns": [{"who": t.get("who", ""), "text": t.get("text", "")} for t in (self.turns or [])],
            "mood_delta": round(self.mood_delta, 2),
            # 3-dim relationship deltas on the event; old fixtures that
            # used a scalar value survive via the fallback branch.
            "relationship_delta": {
                str(k): (
                    round(float(v), 2)
                    if not isinstance(v, dict)
                    else {dk: round(float(dv), 2) for dk, dv in v.items() if dk in REL_DIMENSIONS}
                )
                for k, v in self.relationship_delta.items()
            },
            "note": self.note,
            "virtual_clock": self.virtual_clock,
        }


@dataclass
class RoommateSession:
    id: str
    city: str
    vibe: str
    residents: list[Resident]
    tick_minutes: int
    max_hours: int
    tick_index: int = 0
    virtual_clock_minutes: int = DEFAULT_START_HOUR * 60
    #: The clock at which the session was opened — the deadline is anchored
    #: to *this*, not re-derived on every ``tick`` call, so the deadline does
    #: not drift forward each time the front-end advances the simulation.
    opening_clock_minutes: int = DEFAULT_START_HOUR * 60
    events: list[Event] = field(default_factory=list)
    #: ``relationships[a_id][b_id]`` is a dict with three dimension
    #: scores (``affinity``, ``trust``, ``closeness``), a derived
    #: ``stage`` label, and a small ``history`` list of recent events.
    #: The two directions of every pair point at the same record so
    #: ``rel[a][b] is rel[b][a]``.
    relationships: dict[int, dict[int, dict[str, Any]]] = field(default_factory=dict)
    #: ``True`` while the simulation may still advance. The front-end toggles
    #: this for its play/pause control; the server also flips it off when the
    #: virtual clock passes ``max_hours``.
    running: bool = True
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    #: Increments per ``Event`` so the front-end can detect a new row without
    #: diffing lists.
    last_seq: int = 0
    owner_id: int | None = field(default_factory=lambda: ownership.stamp().get("owner_id"))
    conversation_facts: dict[tuple[int, int], dict[str, Any]] = field(default_factory=dict)
    lock: Any = field(default_factory=threading.RLock, repr=False)
    pending_tick: int | None = None
    pending_since: float = 0.0
    pending_actors: list[int] = field(default_factory=list)
    pending_room: str = ""
    dinner_served_at: int | None = None
    dinner_dishes: set[int] = field(default_factory=set)
    dish_promises: dict[int, roommate_dishes.DishPromise] = field(default_factory=dict)
    engagement_last_attempt: int = 0
    pending_future: Future[Any] | None = field(default=None, repr=False)

    @property
    def settled(self) -> bool:
        return self.finished_at is not None

    @property
    def deadline(self) -> int:
        return self.opening_clock_minutes + self.max_hours * 60

    def _overview(self) -> dict[str, Any]:
        """Metadata shared by the session picker and the full apartment view."""
        return {
            "id": self.id,
            "city": self.city,
            "vibe": self.vibe,
            "tick_index": self.tick_index,
            "tick_minutes": self.tick_minutes,
            "max_hours": self.max_hours,
            "start_hour": self.opening_clock_minutes // 60,
            "opening_clock_minutes": self.opening_clock_minutes,
            "virtual_clock_minutes": self.virtual_clock_minutes,
            "virtual_clock": _format_clock(self.virtual_clock_minutes),
            "running": self.running,
            "finished": self.settled,
            "created_at": self.created_at,
        }

    def summary(self) -> dict[str, Any]:
        with self.lock:
            return {**self._overview(), "residents": [r.name for r in self.residents]}

    def to_dict(self) -> dict[str, Any]:
        with self.lock:
            return self._snapshot()

    def _snapshot(self) -> dict[str, Any]:
        clock_hour = (self.virtual_clock_minutes // 60) % 24
        is_night = clock_hour >= NIGHT_HOUR or clock_hour < DAWN_HOUR
        # ``night_progress`` ramps from 0 (no night) to 1 (full night) so
        # the canvas can smoothly fade the apartment between day and night
        # without snapping at the boundary.
        if is_night:
            if clock_hour >= NIGHT_HOUR:
                ramp = (clock_hour - NIGHT_HOUR + self.virtual_clock_minutes % 60 / 60) / 4
            else:
                ramp = ((24 - NIGHT_HOUR) + clock_hour + self.virtual_clock_minutes % 60 / 60) / 4
            night_progress = max(0.0, min(1.0, ramp))
        else:
            night_progress = 0.0
        return {
            **self._overview(),
            "is_night": is_night,
            "night_progress": night_progress,
            "finished_at": self.finished_at,
            "last_seq": self.last_seq,
            "residents": [r.to_dict(self.virtual_clock_minutes) for r in self.residents],
            "events": [e.to_dict() for e in self.events[-MAX_EVENTS:]],
            "dish_promises": [p.snapshot(self.virtual_clock_minutes) for p in self.dish_promises.values()],
            "events_truncated": len(self.events) > MAX_EVENTS,
            "engagement_version": roommate_engagement.VERSION,
            "interaction_status": "generating"
            if self.pending_tick is not None
            else ("failed" if self.events and self.events[-1].note.startswith("fallback") else "waiting"),
            # Each entry is the full record (3 dims + stage + history)
            # so the front-end can render a relationship matrix, a
            # stage badge, and a recent-events tooltip without further
            # server round-trips. The dict is symmetric: rel[a][b] and
            # rel[b][a] are the same record.
            "relationships": {
                str(a): {
                    str(b): {
                        "affinity": round(float(v.get("affinity", 0.0)), 2),
                        "trust": round(float(v.get("trust", 0.0)), 2),
                        "closeness": round(float(v.get("closeness", 0.0)), 2),
                        "stage": v.get("stage", "陌生人"),
                        "history": (v.get("history") or [])[:6],
                    }
                    for b, v in pairs.items()
                }
                for a, pairs in self.relationships.items()
            },
            "day_phase": _day_phase((self.virtual_clock_minutes // 60) % 24),
            "rooms": list(ROOMS),
        }


_SESSIONS: dict[str, RoommateSession] = {}
_SESSIONS_LOCK = threading.Lock()


def reset_sessions() -> None:
    """Drop every session. Used by tests; production code never calls it."""
    with _SESSIONS_LOCK:
        _SESSIONS.clear()


# ---------------------------------------------------------------------------
# Persona loading
# ---------------------------------------------------------------------------


def _avatar_for(agent_id: int, gender: str) -> str:
    """Pick a fixed emoji per resident so the dashboard tile is stable."""
    pool_neutral = ("🙂", "😄", "🧐", "🤓", "😊", "🥰", "😎", "🤔", "🫶", "🌟")
    pool_female = ("👩", "👧", "👩‍🦰", "👩‍🦱", "🧑‍🎤", "👩‍🍳", "👩‍🎓")
    pool_male = ("👨", "👦", "👨‍🦰", "👨‍🦱", "🧑‍🎤", "👨‍🍳", "👨‍🎓")
    g = (gender or "").strip()
    if g in {"女", "F", "female"}:
        pool = pool_female
    elif g in {"男", "M", "male"}:
        pool = pool_male
    else:
        pool = pool_neutral
    return pool[agent_id % len(pool)]


def _load_residents(city: str, agent_ids: list[int]) -> list[Resident]:
    residents: list[Resident] = []
    for agent_id in agent_ids:
        persona = load_persona(city, agent_id)
        residents.append(
            Resident(
                agent_id=int(agent_id),
                name=str(persona.get("name") or f"#{agent_id}"),
                age=int(persona.get("age") or 0),
                gender=str(persona.get("gender") or ""),
                job=str(persona.get("job") or ""),
                profile_md=str(persona.get("profile_md") or ""),
                emoji=_avatar_for(int(agent_id), str(persona.get("gender") or "")),
            )
        )
    return residents


def _assign_bedrooms(residents: list[Resident]) -> None:
    """Hand out bedrooms in :data:`SLEEP_ROOMS` order. Each resident
    gets a unique room until the list runs out; any extras share the
    last (smallest) room. The apartment physically has 5 bedrooms —
    a 6-person session means one pair shares."""
    if not residents:
        return
    for i, r in enumerate(residents):
        if i < len(SLEEP_ROOMS):
            r.bedroom = SLEEP_ROOMS[i]
        else:
            r.bedroom = SLEEP_ROOMS[-1]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mood_label(score: float) -> str:
    for threshold, label in MOOD_LABELS:
        if score >= threshold:
            return label
    return "情绪崩溃"


def _format_clock(total_minutes: int) -> str:
    day_minutes = 24 * 60
    day = total_minutes // day_minutes
    within = total_minutes % day_minutes
    h, m = divmod(within, 60)
    suffix = f" 第{day + 1}天" if day else ""
    return f"{h:02d}:{m:02d}{suffix}"


def _pair_score(session: RoommateSession, a_id: int, b_id: int) -> float:
    """Backwards-compat pair score: returns the ``affinity`` dimension of
    the (a, b) relationship. Used to nudge interaction probability — the
    same role the legacy scalar score served."""
    rel = session.relationships.get(int(a_id), {}).get(int(b_id))
    if not rel:
        return 0.0
    return float(rel.get("affinity", 0.0))


def _bump_relationship(
    session: RoommateSession,
    a_id: int,
    b_id: int,
    deltas: dict[str, float],
    *,
    note: str = "",
    tick: int = 0,
) -> None:
    """Apply a per-interaction update to the (a, b) relationship.

    The relationship is stored as a 4-key record (affinity, trust,
    closeness, stage, history). This function is the single writer —
    interaction events, time-of-day nudges, and player commands all
    route through it so the stage label stays in sync with the
    underlying scores.
    """
    a_id = int(a_id)
    b_id = int(b_id)
    if a_id == b_id:
        return
    pairs = session.relationships.setdefault(a_id, {})
    mirror = session.relationships.setdefault(b_id, {})
    if not isinstance(pairs.get(b_id), dict):
        pairs[b_id] = _empty_rel_record()
    if not isinstance(mirror.get(a_id), dict):
        mirror[a_id] = _empty_rel_record()
    record = pairs[b_id]
    # Apply each dimension's delta, clamped to its absolute range.
    for dim in REL_DIMENSIONS:
        lo_abs, hi_abs = REL_DIMENSION_ABS[dim]
        try:
            d = float(deltas.get(dim) or 0)
        except (TypeError, ValueError):
            d = 0.0
        record[dim] = max(lo_abs, min(hi_abs, float(record.get(dim, 0.0)) + d))
    # Re-derive the stage from the new scores.
    new_stage = _rel_stage_from_scores(record["affinity"], record["trust"], record["closeness"])
    stage_changed = new_stage != record.get("stage")
    record["stage"] = new_stage
    # Push a history entry on stage change OR when the note is non-empty
    # (so the relationship detail panel has something to show even
    # without an explicit stage transition).
    if note or stage_changed:
        record["history"] = (record.get("history") or [])[:5]
        record["history"].insert(
            0,
            {
                "tick": int(tick),
                "stage": new_stage,
                "affinity": round(record["affinity"], 2),
                "trust": round(record["trust"], 2),
                "closeness": round(record["closeness"], 2),
                "note": note,
            },
        )
    # Mirror: both directions point at the same record so the UI sees
    # the same number from either lookup. Symmetric, identical.
    mirror[a_id] = record


def _mood_decay(session: RoommateSession) -> None:
    for r in session.residents:
        # Pull toward 0 by MOOD_DECAY_PER_TICK (a great first hour doesn't
        # stay great forever). Without this, early events dominate forever.
        if r.mood > 0:
            r.mood = max(0.0, r.mood - MOOD_DECAY_PER_TICK)
        elif r.mood < 0:
            r.mood = min(0.0, r.mood + MOOD_DECAY_PER_TICK)


def _relationship_decay(session: RoommateSession) -> None:
    """Pull each of the three relationship dimensions gently toward 0
    every tick — the same role the legacy scalar decay used to play.
    Old fixtures that stored a plain float instead of a record are
    silently upgraded to the new shape on first decay."""
    decay = RELATIONSHIP_DECAY_PER_TICK
    seen: set[int] = set()
    for _a_id, pairs in list(session.relationships.items()):
        for b_id, value in list(pairs.items()):
            if not isinstance(value, dict):
                # Legacy scalar — promote to the new shape and stop; a
                # tiny decay applied to a scalar would corrupt the dict
                # shape the rest of the code now expects.
                pairs[b_id] = _empty_rel_record()
                continue
            if id(value) in seen:
                continue
            seen.add(id(value))
            for dim in REL_DIMENSIONS:
                v = float(value.get(dim, 0.0))
                if abs(v) <= decay:
                    value[dim] = 0.0
                elif v > 0:
                    value[dim] = v - decay
                else:
                    value[dim] = v + decay
            # Re-derive the stage so the label tracks the scores.
            value["stage"] = _rel_stage_from_scores(value["affinity"], value["trust"], value["closeness"])


# ---------------------------------------------------------------------------
# Tick logic
# ---------------------------------------------------------------------------


def _pick_activity(resident: Resident, rng: random.Random) -> str:
    """Pick an activity appropriate for the current clock hour."""
    hour = (session_clock_hour := _current_hour(None)) if False else None  # noqa: F841
    return rng.choice(ACTIVITIES)


def _current_hour(session: RoommateSession | None) -> int:
    """The current virtual hour, used to bias activity selection."""
    if session is None:
        return 12
    return (session.virtual_clock_minutes // 60) % 24


def _activity_for_hour(hour: int, rng: random.Random) -> str:
    """Bias the activity vocabulary by hour so the day reads like a day."""
    if 6 <= hour < 9:
        pool = ("做早餐", "吃早餐", "刷短视频", "看书")
    elif 9 <= hour < 12:
        pool = ("处理工作邮件", "看书", "练琴", "打电话", "画一会儿画")
    elif 12 <= hour < 14:
        pool = ("做午餐", "吃午餐", "午睡", "刷短视频")
    elif 14 <= hour < 18:
        pool = ("处理工作邮件", "看书", "画一会儿画", "健身", "练琴", "打电话给家人")
    elif 18 <= hour < 21:
        pool = ("做晚餐", "吃晚餐", "追剧", "打电话", "下楼散步")
    elif 21 <= hour < 24:
        pool = ("追剧", "泡茶", "看书", "写日记", "看窗外", "打电话给家人")
    else:
        pool = ("睡前阅读", "发呆", "洗澡", "午睡")
    return rng.choice(pool)


def _room_for_activity(activity: str) -> str:
    """Legacy single-arg resolver. The simulation now goes through
    :func:`_activity_to_room` so personal activities can land in the
    resident's own bedroom rather than a shared one."""
    return ACTIVITY_ROOM.get(activity, "living")


#: Per-tick mood nudges for the activity a resident settles on. Positive
#: values lift mood (a warm meal, a relaxing read); negative values
#: drag it down (loneliness, aimless scrolling). The numbers are small
#: enough that one tick is not jarring but cumulative over an hour or
#: two the bar moves in a visible direction.
_ACTIVITY_MOOD_NUDGE: dict[str, float] = {
    "做早餐": +0.04,
    "吃早餐": +0.08,
    "做午餐": +0.04,
    "吃午餐": +0.08,
    "做晚餐": +0.06,
    "吃晚餐": +0.10,
    "泡茶": +0.05,
    "看书": +0.03,
    "写日记": +0.05,
    "画一会儿画": +0.06,
    "练琴": +0.04,
    "看电视": +0.02,
    "追剧": +0.01,
    "刷短视频": -0.02,
    "健身": +0.05,
    "午睡": +0.04,
    "睡前阅读": +0.04,
    "睡觉": +0.02,
    "洗澡": +0.06,
    "看窗外": +0.01,
    "打电话给家人": +0.10,
    "打电话": +0.02,
    "跟宠物玩": +0.08,
    "处理工作邮件": -0.03,
    "发呆": -0.04,
    "下楼散步": +0.03,
    "晾衣服": +0.01,
    "洗衣服": -0.01,
    "打扫房间": +0.02,
}


def _mood_nudge_for_activity(
    resident: Resident,
    activity: str,
    is_night: bool,
    session: RoommateSession,
) -> None:
    """Move ``resident.mood`` by a small amount based on the activity
    they just settled into. The nudge is clamped to ``[-1, +1]`` so
    heavy activity streaks don't blow the bar past the scale."""
    delta = _ACTIVITY_MOOD_NUDGE.get(activity, 0.0)
    # A co-present peer makes even an otherwise lonely activity feel
    # less bleak. A living-room dweller is rarely alone; a bedroom
    # book reader sees nobody until someone else walks in. This rewards
    # co-presence with a tiny positive bias.
    # Going to bed at the right time is mildly pleasant; staying up
    # at 03:00 is a small drag.
    if (
        is_night
        and activity in {"睡前阅读", "睡觉", "午睡"}
        and (_current_hour(session) >= NIGHT_HOUR - 1 or _current_hour(session) < DAWN_HOUR)
    ):
        delta += 0.02
    co_present = sum(
        1 for r in session.residents if r.agent_id != resident.agent_id and r.room == resident.room
    )
    if co_present and activity not in {"做早餐", "做午餐", "做晚餐", "做饭"}:
        # Doing something with company is mildly nicer than alone.
        delta += min(0.03, 0.015 * co_present)
    resident.mood = max(-1.0, min(1.0, resident.mood + delta))


# Durations are game pacing in virtual minutes. A decision is observed on
# the first tick at or after its due time, independently of playback speed.
_ACTIVITY_MINUTES = {
    "做晚餐": 30,
    "做午餐": 25,
    "做早餐": 15,
    "吃晚餐": 20,
    "帮忙备菜": 10,
    "拿饮料": 5,
    "洗手": 5,
    "打电话": 10,
    "看书": 30,
    "追剧": 30,
    "看电视": 30,
    "午睡": 30,
    "处理工作邮件": 30,
}


def _activity_event(
    session: RoommateSession, resident: Resident, note: str, *, kind: str = "activity"
) -> None:
    _append_event(
        session,
        Event(
            seq=0,
            tick=session.tick_index,
            at=time.time(),
            kind=kind,
            actor_ids=[resident.agent_id],
            room=resident.room,
            note=note,
        ),
    )


def _begin_activity(
    session: RoommateSession,
    resident: Resident,
    activity: str,
    room: str,
    *,
    cook: Resident | None = None,
    dishes: roommate_dishes.DishPromise | None = None,
) -> None:
    now = session.virtual_clock_minutes
    old_room = resident.room
    first_activity = not resident.activity
    if resident.activity == "吃晚餐" and now > resident.activity_until - _ACTIVITY_MINUTES["吃晚餐"]:
        session.dinner_dishes.add(resident.dinner_day)
    if resident.activity == "洗碗":
        for promise in session.dish_promises.values():
            if promise.owner_id == resident.agent_id and promise.status == "washing":
                promise.stop_washing(now)
                message = (
                    f"暂停洗碗，约定还差{promise.remaining}分钟。"
                    if promise.remaining
                    else "洗完了晚餐的碗，兑现了约定。"
                )
                _activity_event(session, resident, resident.name + message)
                break
    if resident.activity == "做晚餐" and activity != "做晚餐":
        resident.paused_dinner = max(0, resident.activity_until - now)
        if resident.paused_dinner:
            message = f"{resident.name}关火，暂停做晚餐，还差{resident.paused_dinner}分钟。"
        else:
            session.dinner_served_at = now
            message = f"{resident.name}做好了晚餐，把饭菜端上桌。"
        _activity_event(session, resident, message)
        for helper in session.residents:
            if helper.helping_cook == resident.agent_id:
                _begin_activity(session, helper, "洗手", "kitchen")

    duration = _ACTIVITY_MINUTES.get(activity, 15)
    note = f"{resident.name}开始{activity}"
    if activity == "做晚餐" and resident.paused_dinner:
        duration = resident.paused_dinner
        resident.paused_dinner = 0
        note = f"{resident.name}继续做晚餐，还差{duration}分钟。"
    elif cook is not None:
        note = f"{resident.name}留下给{cook.name}帮忙备菜。"
        duration = min(duration, cook.activity_until - now)
    if dishes is not None:
        action = "继续" if dishes.status == "paused" else "开始"
        duration = dishes.remaining
        dishes.started_at = now
        dishes.status = "washing"
        note = f"{resident.name}到水槽{action}洗碗，还需{duration}分钟。"
    if activity == "吃晚餐":
        resident.dinner_day = now // 1440
    unchanged = (resident.activity, resident.room, resident.helping_cook) == (
        activity,
        room,
        cook.agent_id if cook is not None else None,
    )
    resident.activity = activity
    resident.room = room
    resident.activity_until = now + duration
    resident.helping_cook = cook.agent_id if cook is not None else None
    if first_activity:
        # Initial placement isn't an observed movement or a player command.
        return
    if room != old_room:
        _activity_event(session, resident, f"{resident.name}去{_room_label(room)}{activity}", kind="move")
    if not unchanged and (room == old_room or activity in {"做晚餐", "帮忙备菜", "洗碗"}):
        _activity_event(session, resident, note)


def _available_cook(session: RoommateSession, visitor: Resident) -> Resident | None:
    return next(
        (
            r
            for r in session.residents
            if r is not visitor
            and r.activity == "做晚餐"
            and r.room == "kitchen"
            and r.activity_until > session.virtual_clock_minutes
        ),
        None,
    )


def _update_activity(resident: Resident, session: RoommateSession, rng: random.Random) -> None:
    now = session.virtual_clock_minutes
    hour = _current_hour(session)
    is_night = hour >= NIGHT_HOUR or hour < DAWN_HOUR
    if is_night and resident.bedroom:
        bedtime = "睡前阅读" if hour >= NIGHT_HOUR else "睡觉"
        if resident.activity != bedtime or resident.room != resident.bedroom:
            _begin_activity(session, resident, bedtime, resident.bedroom)
        # Night reading lasts until midnight, then sleep until dawn.
        resident.activity_until = now - now % 1440 + (1440 if hour >= NIGHT_HOUR else DAWN_HOUR * 60)
    elif now >= resident.activity_until or resident.activity == "睡觉":
        cook = None
        dishes = next(
            (
                p
                for day, p in session.dish_promises.items()
                if p.owner_id == resident.agent_id
                and p.status in {"pending", "paused"}
                and day in session.dinner_dishes
                and now >= day * 1440 + 18 * 60
            ),
            None,
        )
        if resident.activity == "做晚餐":
            activity = "吃晚餐"
        elif resident.paused_dinner:
            activity = "做晚餐"
        elif dishes is not None:
            activity = "洗碗"
        else:
            activity = _activity_for_hour(hour, rng)
            if activity in {"做晚餐", "吃晚餐"}:
                other_cook = _available_cook(session, resident)
                if other_cook and activity == "做晚餐":
                    activity, cook = "帮忙备菜", other_cook
                elif resident.dinner_day == now // 1440:
                    activity = "拿饮料"
                elif session.dinner_served_at is not None and now - session.dinner_served_at <= 60:
                    activity = "吃晚餐"
                elif other_cook:
                    activity = "拿饮料"
                else:
                    activity = "做晚餐"
        _begin_activity(
            session,
            resident,
            activity,
            _activity_to_room(activity, resident),
            cook=cook,
            dishes=dishes if activity == "洗碗" else None,
        )


def _step_resident(resident: Resident, session: RoommateSession, rng: random.Random) -> None:
    _update_activity(resident, session, rng)
    hour = _current_hour(session)
    _mood_nudge_for_activity(resident, resident.activity, hour >= NIGHT_HOUR or hour < DAWN_HOUR, session)


def _co_present_pairs(session: RoommateSession) -> list[tuple[Resident, Resident, str]]:
    """Every (a, b, room) where a and b are both in the same non-private room."""
    pairs: list[tuple[Resident, Resident, str]] = []
    by_room: dict[str, list[Resident]] = {}
    for r in session.residents:
        by_room.setdefault(r.room, []).append(r)
    for room, group in by_room.items():
        if len(group) < 2:
            continue
        if room in set(SLEEP_ROOMS):
            # All bedrooms are private — only count co-presence when two
            # residents happen to be in the same one (e.g. one walks in
            # for a chat).  This used to whitelist only ``master`` and
            # ``second``; now any of the 5 bedroom ids is a private room.
            continue
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                pairs.append((a, b, room))
    return pairs


def _interaction_probability(a: Resident, b: Resident, room: str) -> float:
    """How likely are these two to talk this tick?"""
    prob = BASE_INTERACTION_PROB
    # Both busy → unlikely.
    if a.activity in SOLO_ACTIVITIES and b.activity in SOLO_ACTIVITIES:
        prob *= 0.15
    elif a.activity in SOLO_ACTIVITIES or b.activity in SOLO_ACTIVITIES:
        prob *= 0.45
    # Kitchen is a magnet.
    if room == "kitchen":
        prob *= 1.3
    elif room == "balcony":
        prob *= 1.15
    # Hallway is just passing through — short.
    if room == "hallway":
        prob *= 0.6
    return min(0.95, max(0.05, prob))


#: Day phases — coarse labels the LLM can lean on so it does not write
#: "good morning" at 22:00. The mapping is by virtual hour.
_DAY_PHASES: tuple[tuple[tuple[int, int], str], ...] = (
    ((5, 8), "清晨"),  # 5-8
    ((8, 11), "上午"),  # 8-11
    ((11, 14), "中午"),  # 11-14
    ((14, 18), "下午"),  # 14-18
    ((18, 21), "傍晚"),  # 18-21
    ((21, 24), "夜晚"),  # 21-24
    ((0, 5), "深夜"),  # 0-5
)


def _day_phase(hour: int) -> str:
    for (lo, hi), name in _DAY_PHASES:
        if lo <= hour < hi:
            return name
    return "白天"


def _interact_prompt(a: Resident, b: Resident, room: str, vibe: str, session: RoommateSession) -> str:
    persona_a = {"name": a.name, "age": a.age, "gender": a.gender, "job": a.job, "profile_md": ""}
    persona_b = {"name": b.name, "age": b.age, "gender": b.gender, "job": b.job, "profile_md": ""}
    clock_str = _format_clock(session.virtual_clock_minutes) if session else "08:00"
    hour = _current_hour(session)
    phase = _day_phase(hour)
    rel = session.relationships.get(a.agent_id, {}).get(b.agent_id) if session else None
    rel_stage = (rel or {}).get("stage", "初识")
    rel_summary = (
        f"关系感受分数阶段（不代表已确认关系身份）: {rel_stage}"
        + (
            f", 好感 {rel.get('affinity', 0):.0f}, 信任 {rel.get('trust', 0):.0f}, 亲密 {rel.get('closeness', 0):.0f}"
            if rel
            else ""
        )
        if rel
        else "当前关系: 还没说过几次话"
    )
    kitchen_context = ""
    if room == "kitchen" and "做晚餐" in (a.activity, b.activity):
        kitchen_context = "晚餐还在做，可以边做边说。拿饮料的人只是路过。\n"
    dish_context = []
    for day, promise in session.dish_promises.items():
        if promise.owner_id not in (a.agent_id, b.agent_id):
            continue
        if promise.status == "done" and day != session.virtual_clock_minutes // 1440:
            continue
        owner = a if promise.owner_id == a.agent_id else b
        dish_context.append(
            f"第{day + 1}天晚餐的碗：{owner.name}答应了，{roommate_dishes.STATUS_LABELS[promise.status]}。"
        )
    if kitchen_context and session.virtual_clock_minutes // 1440 not in session.dish_promises:
        dish_context.append("可以聊聊饭后谁洗碗。愿意的人可以亲口说“今晚我来洗碗”，也可以婉拒。")
    dish_context_text = "\n".join(dish_context)
    return (
        f"{persona_block(persona_a)}\n\n"
        f"{persona_block(persona_b)}\n\n"
        # Keep the full dossier: the shared games preamble truncates long profiles.
        f"【{a.name}完整档案】\n{a.profile_md}\n【{b.name}完整档案】\n{b.profile_md}\n"
        "年龄、职业、经历以居民档案为准；氛围设定、旧对话不能改写身份。"
        "不得擅自改变就学状态，不要编造未记录的实习、婚育或工作经历。"
        "档案未写明的经历不要当成已发生的自传事实。\n"
        f"现在是虚拟时间 **{clock_str} ({phase})**。{a.name}和{b.name}在公寓的「{_room_label(room)}」碰上了。"
        f"两人此刻各自在：{a.activity} / {b.activity}。"
        f"{kitchen_context}{dish_context_text}\n"
        f"公寓的氛围：{vibe or '几个合得来的朋友住在同一间公寓里。'}\n"
        f"{rel_summary}。\n\n"
        f"{context_block(session, a, b)}\n"
        "请扮演**这场相遇的导演**:以这两人的身份写一段真实、自然、**符合时段**的日常对话"
        "(可以寒暄、可以聊今天的新闻/工作/感情、可以拌嘴、可以沉默),"
        "然后告诉他们各自心里在想什么。\n\n"
        "**时间一致性硬要求**:以本场相遇时间为准。凌晨是深夜，可以聊熬夜、还没休息，"
        "不能当成正常起床吃早餐；早安、早啊、早上好只用于清晨或上午的当面问候。"
        "中午和下午不要互道早安；夜晚可说明天早起，但不能把当前当清晨。"
        "可以回忆早饭或约明天早餐，但要明确过去或未来，不能当成此刻正在发生。\n\n"
        "请严格用以下 JSON 输出(不要解释、不要 Markdown):\n"
        "{\n"
        '  "room": "房间id",\n'
        '  "lines": [\n'
        '    {"who": "a_name", "text": "一句中文对话"},'
        '    {"who": "b_name", "text": "一句中文对话"},\n'
        "    ... 共 2-6 条对话,自然分回合\n"
        "  ],\n"
        '  "thought_a": "a 这时的内心独白,一句话,中文",\n'
        '  "thought_b": "b 这时的内心独白,一句话,中文",\n'
        '  "mood_delta_a": -1 到 1 的小数,\n'
        '  "mood_delta_b": -1 到 1 的小数,\n'
        '  "rel_deltas": {\n'
        '    "affinity": -15 到 15,   // 好感:聊得开心/臭味相投就 +,吵架/互相烦就 -\n'
        '    "trust":    -10 到 10,   // 信任:愿不愿意把心里话/后背交给他\n'
        '    "closeness":-10 到 10    // 亲密:肢体/情感距离的远近\n'
        "  },\n"
        '  "memory_updates": [{"key":"relationship", "value":"partners",'
        ' "evidence_a":"a_name 确认关系的逐字原话", "evidence_b":"b_name 同意的逐字原话"},'
        f' {{"key":"address_{a.agent_id}", "evidence":"称呼约定的逐字原话"}}]\n'
        "}\n\n"
        "要求:\n"
        f"- lines.who 只用真实姓名：{a.name}或{b.name}，不得新增人物\n"
        f"- memory_updates 只记录本轮明确发生的变化，无变化填 []。key 用 relationship、address_{a.agent_id}、"
        f"address_{b.agent_id}（对应居民被称呼的名字）、agreement_1 至 agreement_99。"
        "同一约定沿用旧 key。relationship 的 value 只用 partners（双方确认恋爱）、separated（明确分手）。"
        "必须分别提供两位居民的 evidence_a 和 evidence_b 原话，包含关系提议与明确同意。"
        "其余约定只用 evidence 原话，不要编造摘要。不得仅凭好感分数推断恋爱，不得把单方面表白当成双方确认。"
        "关系变化须双方明确同意；称呼须明确约定；evidence 必须逐字摘录本轮对话。\n"
        "- 对话生活化,符合两人各自的职业、年龄、口吻\n"
        "- 内心独白是「他/她没说出口的话」,反映真实想法而不是客套\n"
        "- 心情和关系的小数请如实反映事件强度:一次普通寒暄 心情 ±0.05, 认真聊天 ±0.2, 冲突 ±0.4\n"
        "- rel_deltas 三项独立:一次深夜谈心 affinity +3 trust +8 closeness +5;一次冷嘲热讽 affinity -5 trust -3 closeness -2"
    )


def _room_label(room_id: str) -> str:
    for r in ROOMS:
        if r["id"] == room_id:
            return str(r["label"])
    return room_id


#: Three relationship dimensions the LLM is asked to update. Each is a
#: continuous score in roughly ``-50..+50``; the absolute range is loose,
#: only the *delta* per interaction is what matters.
REL_DIMENSIONS: tuple[str, ...] = ("affinity", "trust", "closeness")
REL_DIMENSION_RANGES: dict[str, tuple[float, float]] = {
    "affinity": (-15.0, 15.0),
    "trust": (-10.0, 10.0),
    "closeness": (-10.0, 10.0),
}
#: Caps on the absolute scores (the deltas are bounded by the
#: per-dimension range; the totals here keep the bar from drifting
#: past 100 in either direction).
REL_DIMENSION_ABS: dict[str, tuple[float, float]] = {
    "affinity": (-100.0, 100.0),
    "trust": (-100.0, 100.0),
    "closeness": (-100.0, 100.0),
}
#: Discrete stages the relationship can sit in. The stage is derived from
#: the three dimension scores by ``_rel_stage_from_scores`` below. New
#: stages are added as the model and the players both expect them.
REL_STAGES: tuple[str, ...] = (
    "陌生人",
    "初识",
    "熟客",
    "朋友",
    "好友",
    "亲密",
    "恋人",
    "敌对",
)


def _rel_stage_from_scores(affinity: float, trust: float, closeness: float) -> str:
    """Map the three dimension scores to a discrete stage label.

    The state machine is intentionally heuristic — exact thresholds are
    tuned for a 6-person session running a 24h day, where neighbours
    usually hover around "朋友" once they have talked a few times.
    """
    if affinity <= -30 and trust <= -10 and closeness <= -10:
        return "敌对"
    if affinity >= 60 and closeness >= 50 and trust >= 30:
        return "恋人"
    if affinity >= 40 and closeness >= 30:
        return "亲密"
    if affinity >= 25 and trust >= 15:
        return "好友"
    if affinity >= 10 and trust >= 5:
        return "朋友"
    if affinity >= 0 and trust >= 0 and closeness >= 0:
        return "熟客"
    if affinity > -20:
        return "初识"
    return "陌生人"


def _empty_rel_record() -> dict[str, Any]:
    """Initial shape for one (a, b) relationship. Three zero scores, the
    '陌生人' stage, no history. Both directions share a single record —
    ``relationships`` is symmetric: ``rel[a][b] == rel[b][a]``."""
    return {
        "affinity": 0.0,
        "trust": 0.0,
        "closeness": 0.0,
        "stage": "陌生人",
        # Last 6 notable events (most recent first). Used to populate the
        # relationship-detail panel — see ``rel_history`` in the front-end.
        "history": [],
    }


def _parse_interaction(raw: str, default_room: str) -> dict[str, Any]:
    """Pull the structured fields out of the model's reply.

    The model is asked for a JSON object; ``first_json_object`` already walks
    the braces. The post-processing here only enforces shape (clamp numbers,
    drop empty dialogue lines) so the dashboard never crashes on a stray key.

    Relationship deltas live under ``rel_deltas`` (3-dim) and fall back to
    the legacy scalar ``rel_delta`` if the model returns that — every
    field on that scalar is treated as an "affinity" delta so older
    models do not silently lose interaction deltas.
    """
    parsed = first_json_object(raw) if isinstance(raw, str) else {}
    if not parsed:
        return {
            "room": default_room,
            "lines": [],
            "thought_a": "",
            "thought_b": "",
            "mood_delta_a": 0.0,
            "mood_delta_b": 0.0,
            "rel_deltas": {"affinity": 0.0, "trust": 0.0, "closeness": 0.0},
        }
    lines = []
    for item in parsed.get("lines") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        who = str(item.get("who") or "").strip()
        lines.append({"who": who, "text": text})
    try:
        mood_a = max(-1.0, min(1.0, float(parsed.get("mood_delta_a") or 0)))
    except (TypeError, ValueError):
        mood_a = 0.0
    try:
        mood_b = max(-1.0, min(1.0, float(parsed.get("mood_delta_b") or 0)))
    except (TypeError, ValueError):
        mood_b = 0.0
    # 3-dim rel deltas. Accept the new shape and fall back to a single
    # "affinity" delta from the legacy ``rel_delta`` field.
    rel_deltas: dict[str, float] = {}
    rel_block = parsed.get("rel_deltas")
    if isinstance(rel_block, dict):
        for dim in REL_DIMENSIONS:
            lo, hi = REL_DIMENSION_RANGES[dim]
            try:
                v = float(rel_block.get(dim) or 0)
            except (TypeError, ValueError):
                v = 0.0
            rel_deltas[dim] = max(lo, min(hi, v))
    else:
        try:
            legacy = float(parsed.get("rel_delta") or 0)
        except (TypeError, ValueError):
            legacy = 0.0
        legacy = max(-15.0, min(15.0, legacy))
        rel_deltas = {"affinity": legacy, "trust": 0.0, "closeness": 0.0}
    # Backfill any missing dims (model only returned one).
    for dim in REL_DIMENSIONS:
        if dim not in rel_deltas:
            rel_deltas[dim] = 0.0
    return {
        "room": str(parsed.get("room") or default_room),
        "lines": lines,
        "thought_a": str(parsed.get("thought_a") or "").strip(),
        "thought_b": str(parsed.get("thought_b") or "").strip(),
        "mood_delta_a": mood_a,
        "mood_delta_b": mood_b,
        "rel_deltas": rel_deltas,
        # Legacy field, kept for backwards-compat with older test fixtures
        # and the existing ``Event.relationship_delta`` shape.
        "rel_delta": rel_deltas.get("affinity", 0.0),
        "memory_updates": parsed.get("memory_updates", []),
    }


def _format_dialogue(lines: list[dict[str, str]]) -> str:
    return "\n".join(f"{item.get('who', '')}:{item.get('text', '')}" for item in lines if item.get("text"))


# ---------------------------------------------------------------------------
# Public session API
# ---------------------------------------------------------------------------


def start_session(
    *,
    city: str,
    agent_ids: list[int],
    vibe: str = "",
    start_hour: int = DEFAULT_START_HOUR,
    tick_minutes: int = DEFAULT_TICK_MINUTES,
    max_hours: int = DEFAULT_MAX_HOURS,
    reaction_fn: Callable[[str], str] | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Open a new roommate session. No model calls happen here — the front-end
    drives the simulation through :func:`tick` calls."""
    rng = rng or random.Random()
    if not agent_ids:
        raise ValueError("至少选两位居民同居")
    ids = [int(a) for a in agent_ids]
    if len(ids) < MIN_AGENTS:
        raise ValueError(f"同居模式至少需要 {MIN_AGENTS} 位居民")
    if len(ids) > MAX_AGENTS:
        raise ValueError(f"同居模式最多 {MAX_AGENTS} 位居民")
    if len(set(ids)) != len(ids):
        raise ValueError("同一个居民只能选一次")
    if isinstance(start_hour, bool) or not isinstance(start_hour, int) or not 0 <= start_hour <= 23:
        raise ValueError("入住时间必须是 0 至 23 之间的整数小时")
    tick = max(1, min(int(tick_minutes or DEFAULT_TICK_MINUTES), 30))
    hours = max(1, min(int(max_hours or DEFAULT_MAX_HOURS), 999))

    residents = _load_residents(city, ids)
    if len(residents) < len(ids):
        raise ValueError("有居民找不到档案,请换一个城市或重新选人")
    _assign_bedrooms(residents)

    session = RoommateSession(
        id=f"roommate-{uuid.uuid4().hex[:8]}",
        city=str(city or ""),
        vibe=str(vibe or "").strip(),
        residents=residents,
        tick_minutes=tick,
        max_hours=hours,
        opening_clock_minutes=start_hour * 60,
        virtual_clock_minutes=start_hour * 60,
    )
    # Use the same bedtime and shared dinner rules as subsequent ticks,
    # without charging mood, elapsed time or interaction calls at check-in.
    for r in residents:
        _update_activity(r, session, rng)

    # Stash the reaction fn on the session for later ticks; tests inject a
    # fake one here so the loop never talks to a real provider.
    session._reaction_fn = reaction_fn  # type: ignore[attr-defined]
    session._rng = rng  # type: ignore[attr-defined]

    _store(session)
    return session.to_dict()


def get_session(session_id: str) -> dict[str, Any] | None:
    try:
        return _require(session_id).to_dict()
    except KeyError:
        return None


def list_sessions() -> list[dict[str, Any]]:
    with _SESSIONS_LOCK:
        sessions = [s for s in _SESSIONS.values() if ownership.visible({"owner_id": s.owner_id})]
    sessions.sort(key=lambda s: -s.created_at)
    return [s.summary() for s in sessions]


def end_session(session_id: str) -> dict[str, Any] | None:
    """Player stopped watching: mark finished so the session can be evicted."""
    try:
        session = _require(session_id)
    except KeyError:
        return None
    with session.lock:
        session.pending_tick = None
        if session.pending_future is not None:
            session.pending_future.cancel()
        if not session.settled:
            session.finished_at = time.time()
            session.running = False
    return session.to_dict()


#: Activities a player is allowed to *direct* a resident into. These map to
#: the matching room — anything not in this list is rejected at the door so
#: the front-end cannot ask a resident to "drive a car" or anything else
#: the floor plan does not support.
_DIRECT_ACTIVITIES: frozenset[str] = frozenset(
    {
        "做早餐",
        "吃早餐",
        "做午餐",
        "吃午餐",
        "做晚餐",
        "帮忙备菜",
        "拿饮料",
        "吃晚餐",
        "看书",
        "写日记",
        "处理工作邮件",
        "画一会儿画",
        "练琴",
        "刷短视频",
        "追剧",
        "看电视",
        "健身",
        "跟宠物玩",
        "打电话",
        "打电话给家人",
        "午睡",
        "睡前阅读",
        "发呆",
        "看窗外",
        "洗澡",
        "洗衣服",
        "晾衣服",
        "泡茶",
        "下楼散步",
    }
)


def direct_resident(
    session_id: str,
    *,
    agent_id: int,
    activity: str,
    room: str | None = None,
    note: str = "",
    reaction_fn: Callable[[str], str] | None = None,
) -> dict[str, Any] | None:
    """Player-driven override: send a resident to *room* doing *activity*.

    Unlike :func:`tick`, no virtual clock advances. The session simply
    records a ``direct`` event, updates the resident's state so the
    front-end snaps the sprite toward the new room, and (if a
    ``reaction_fn`` is given) lets the model riff a one-liner the
    resident "says" as they go. Without a model call, the event note
    itself becomes the bubble text — the player still sees *something*.

    Returns the updated session dict, or ``None`` when the session is
    gone. Raises :class:`ValueError` when the inputs are bad (unknown
    resident, activity not in the catalogue, room id not in the layout).
    """
    try:
        session = _require(session_id)
    except KeyError:
        return None
    with session.lock:
        if session.settled:
            raise ValueError("同居已结束,不能再指令")
        aid = int(agent_id)
        resident = next((r for r in session.residents if r.agent_id == aid), None)
        if resident is None:
            raise ValueError(f"房间里没有 #{aid} 这位居民")
        activity = str(activity or "").strip()
        if activity not in _DIRECT_ACTIVITIES:
            raise ValueError(f"活动 '{activity}' 没法在这间公寓里做")
        # Use the caller's reaction_fn if given; otherwise fall back to the
        # one stashed on the session at start time (tests inject there).
        if reaction_fn is None:
            reaction_fn = getattr(session, "_reaction_fn", None)
        target_room = (room or _activity_to_room(activity, resident) or "").strip() or resident.room
        if not any(r["id"] == target_room for r in ROOMS):
            raise ValueError(f"房间 '{target_room}' 不存在")
        if activity in {"做晚餐", "帮忙备菜", "拿饮料"} and target_room != "kitchen":
            raise ValueError(f"{activity}需要在厨房进行")
        cook = _available_cook(session, resident) if activity == "帮忙备菜" else None
        if activity == "帮忙备菜" and cook is None:
            raise ValueError("现在没有室友在做晚餐")
        if (resident.activity, resident.room) != (activity, target_room):
            _begin_activity(session, resident, activity, target_room, cook=cook)

        # If a reaction_fn is injected (tests), let the model add a one-liner;
        # otherwise we just write the player's intent back as the bubble.
        turn_text = ""
        thought_text = ""
        if reaction_fn is not None:
            try:
                prompt = (
                    f"{resident.name}正在去公寓的「{_room_label(target_room)}」{activity}。"
                    f"玩家刚刚指令他/她这么做。请用一句话写出他/她会说的话,真实而口语化。\n"
                    "请严格用 JSON 输出(不要解释、不要 Markdown):\n"
                    '{"say":"一句中文","think":"一句中文内心独白"}\n'
                )
                raw = reaction_fn(prompt)
                parsed = first_json_object(raw) if isinstance(raw, str) else {}
                turn_text = str(parsed.get("say") or "").strip()
                thought_text = str(parsed.get("think") or "").strip()
            except Exception as exc:  # pragma: no cover - provider failure
                _LOG.warning("direct_resident reaction failed for %s: %s", aid, exc)
        if not turn_text:
            turn_text = f"{resident.name} 走去{_room_label(target_room)}{activity}"
        if not thought_text:
            thought_text = f"({resident.name}按玩家的意思做了这件事)"
        turns = [{"who": resident.name, "text": turn_text}]
        roommate_dishes.record_promise(
            session.dish_promises, turns, {resident.name: aid}, session.virtual_clock_minutes
        )
        event = Event(
            seq=0,
            tick=session.tick_index,
            at=time.time(),
            kind="direct",
            actor_ids=[aid],
            room=target_room,
            dialogue=f"{resident.name}:{turn_text}",
            thought=f"{resident.name}:{thought_text}",
            turns=turns,
            note=(note or f"玩家让 {resident.name} 去{_room_label(target_room)}{activity}"),
        )
        _append_event(session, event)
        # Bump mood a tiny amount — being directed is mildly annoying
        # (autonomy loss) but doing an activity you chose is mildly pleasant.
        resident.mood = max(-1.0, min(1.0, resident.mood - 0.02))
        # Mark running so the next tick still works after a direct.
        session.running = True
        return session.to_dict()


def tick(session_id: str, *, steps: int = 1) -> dict[str, Any] | None:
    """Advance the simulation by *steps* ticks. The front-end calls this once
    a turn; longer bursts come from the fast-forward button."""
    try:
        session = _require(session_id)
    except KeyError:
        return None
    if session.settled:
        return session.to_dict()
    # ``running`` is a player pause flag — flipping it off does not freeze
    # the simulation, it only stops it advancing on a tick. Re-tick flips
    # it back on so the player can resume after the night/day cycle ends.
    session.running = True
    steps = max(1, min(int(steps or 1), MAX_TICKS_PER_REQUEST))
    reaction_fn: Callable[[str], str] | None = getattr(session, "_reaction_fn", None)
    rng: random.Random = getattr(session, "_rng", None) or random.Random()
    for _ in range(steps):
        with session.lock:
            if session.settled:
                break
            _advance_one_tick(session, rng=rng, reaction_fn=reaction_fn)
            if session.virtual_clock_minutes >= session.deadline:
                session.running = False
                session.finished_at = time.time()
                session.pending_tick = None
                if session.pending_future is not None:
                    session.pending_future.cancel()
                break
    return session.to_dict()


def _advance_one_tick(
    session: RoommateSession,
    *,
    rng: random.Random,
    reaction_fn: Callable[[str], str] | None,
) -> None:
    session.tick_index += 1
    # A duration need not be an exact multiple of the selected tick size.
    session.virtual_clock_minutes = min(
        session.virtual_clock_minutes + session.tick_minutes, session.deadline
    )

    # Collect dishes from finished dinners before any roommate picks their next activity.
    for resident in session.residents:
        if resident.activity == "吃晚餐" and resident.activity_until <= session.virtual_clock_minutes:
            session.dinner_dishes.add(resident.dinner_day)
    # Settle cooks first so the meal is available to everyone deciding on this tick.
    for resident in sorted(session.residents, key=lambda r: r.activity != "做晚餐"):
        _step_resident(resident, session, rng)

    # 2) mood / relationships drift toward neutral
    _mood_decay(session)
    _relationship_decay(session)

    # 3) every co-present pair *may* spark an interaction — dispatched
    # to a worker pool so a slow LLM does not block the front-end tick.
    if session.virtual_clock_minutes >= session.deadline:
        return
    if session.pending_tick is not None:
        if time.monotonic() - session.pending_since <= _INTERACTION_TIMEOUT:
            return
        _append_event(
            session,
            Event(
                seq=0,
                tick=session.pending_tick,
                at=time.time(),
                kind="interact",
                actor_ids=session.pending_actors,
                room=session.pending_room,
                note="fallback: 对话生成超时",
            ),
        )
        session.pending_tick = None
        if session.pending_future is not None:
            session.pending_future.cancel()
    invitation = roommate_engagement.invite(session)
    encounters = [invitation] if invitation else _co_present_pairs(session)
    for a, b, room in encounters:
        prob = _interaction_probability(a, b, room)
        # Nudge probability up when they already like each other.
        rel = _pair_score(session, a.agent_id, b.agent_id)
        prob = min(0.95, prob + max(-0.2, min(0.2, rel / 200.0)))
        if not invitation and rng.random() > prob:
            continue
        if reaction_fn is not None:
            _trigger_interaction(session, a, b, room, reaction_fn=reaction_fn)
            continue
        session.pending_tick = session.tick_index
        session.pending_since = time.monotonic()
        session.pending_actors = [a.agent_id, b.agent_id]
        session.pending_room = room
        # Capture locals now — the worker cannot reach the live session
        # object safely without the session lock.
        fn = reaction_fn or _default_reaction_llm
        prompt = _interact_prompt(a, b, room, session.vibe, session)
        if invitation:
            prompt += "\n【共同事务邀请】两人不必在同一房间：通过合租群或隔房呼唤，邀请商量公共空间清洁。可拒绝或稍后回应；不得默认答应，不虚构已经碰面或达成安排。"
        a_id, b_id = a.agent_id, b.agent_id
        tick_idx = session.tick_index
        vibe = session.vibe
        future = _INTERACTION_EXECUTOR.submit(
            contextvars.copy_context().run,
            _run_interaction_worker,
            session.id,
            a_id,
            b_id,
            room,
            prompt,
            fn,
            tick_idx,
            vibe,
            True,
            session.virtual_clock_minutes,
        )
        session.pending_future = future
        break  # Next encounter must read the completed conversation state.


def _run_interaction_worker(
    session_id: str,
    a_id: int,
    b_id: int,
    room: str,
    prompt: str,
    fn: Callable[[str], str],
    tick_idx: int,
    vibe: str,
    managed: bool = False,
    clock_minutes: int | None = None,
) -> None:
    """Run one interaction end-to-end in a worker thread, then write the
    result back into the session under its lock."""
    try:
        raw = fn(prompt)
    except Exception as exc:  # pragma: no cover - provider failure
        _LOG.warning("roommate reaction failed for %s/%s: %s", a_id, b_id, exc)
        raw = ""
    try:
        session = _require(session_id)
    except KeyError:
        return
    with session.lock:
        if session.settled or (managed and session.pending_tick != tick_idx):
            return  # Timed out, ended or replaced: a late reply cannot mutate memory.
        a = next((r for r in session.residents if r.agent_id == a_id), None)
        b = next((r for r in session.residents if r.agent_id == b_id), None)
        if a is None or b is None:
            return
        clock = (
            clock_minutes
            if clock_minutes is not None
            else (session.opening_clock_minutes + tick_idx * session.tick_minutes)
        )
        try:
            _apply_interaction(session, a, b, room, raw, tick_idx, clock)
        finally:
            if managed:
                session.pending_tick = None


def _apply_interaction(
    session: RoommateSession,
    a: Resident,
    b: Resident,
    room: str,
    raw: str,
    tick_idx: int,
    clock: int,
) -> None:
    """Commit dialogue, mood, relationship and durable facts as one state change."""
    parsed = _parse_interaction(raw, default_room=room)
    lines = parsed.get("lines") or []
    # Older model outputs use the schema's a_name / b_name placeholders.
    aliases = {"a": a.name, "a_name": a.name, "b": b.name, "b_name": b.name}
    for line in lines:
        line["who"] = aliases.get(line.get("who", ""), line.get("who", ""))
    reason = contradiction(lines, a, b, clock)
    if not lines or reason:
        _append_event(
            session,
            Event(
                seq=0,
                tick=tick_idx,
                at=time.time(),
                kind="interact",
                actor_ids=[a.agent_id, b.agent_id],
                room=room,
                note="fallback: " + (reason or "未生成有效对话"),
                virtual_clock=_format_clock(clock),
            ),
        )
        return
    a.mood = max(-1.0, min(1.0, a.mood + parsed["mood_delta_a"]))
    b.mood = max(-1.0, min(1.0, b.mood + parsed["mood_delta_b"]))
    rel_deltas = parsed["rel_deltas"]
    _bump_relationship(
        session,
        a.agent_id,
        b.agent_id,
        rel_deltas,
        note=_format_dialogue(lines)[:80],
        tick=tick_idx,
    )
    remember(session, a, b, parsed, tick_idx)
    if a.name != b.name:
        roommate_dishes.record_promise(
            session.dish_promises, lines, {a.name: a.agent_id, b.name: b.agent_id}, clock
        )
    _append_event(
        session,
        Event(
            seq=0,
            tick=tick_idx,
            at=time.time(),
            kind="interact",
            actor_ids=[a.agent_id, b.agent_id],
            room=room,
            dialogue=_format_dialogue(lines),
            thought=f"{a.name}:{parsed['thought_a']} | {b.name}:{parsed['thought_b']}",
            turns=lines,
            mood_delta=(parsed["mood_delta_a"] + parsed["mood_delta_b"]) / 2,
            relationship_delta={str(b.agent_id): rel_deltas, str(a.agent_id): rel_deltas},
            virtual_clock=_format_clock(clock),
        ),
    )


def _trigger_interaction(
    session: RoommateSession,
    a: Resident,
    b: Resident,
    room: str,
    *,
    reaction_fn: Callable[[str], str] | None,
) -> None:
    """Synchronous injected reactions use the same commit path as workers."""
    fn = reaction_fn or _default_reaction_llm
    with session.lock:
        clock, tick_idx = session.virtual_clock_minutes, session.tick_index
        try:
            raw = fn(_interact_prompt(a, b, room, session.vibe, session))
        except Exception as exc:  # pragma: no cover - provider failure
            _LOG.warning("roommate reaction failed for %s/%s: %s", a.agent_id, b.agent_id, exc)
            return
        _apply_interaction(session, a, b, room, raw, tick_idx, clock)


def _append_event(session: RoommateSession, event: Event) -> None:
    if not event.virtual_clock:
        # Older interactions use their original tick. The final tick can be shorter.
        clock = session.opening_clock_minutes + event.tick * session.tick_minutes
        event.virtual_clock = _format_clock(min(clock, session.deadline))
    session.last_seq += 1
    event.seq = session.last_seq
    session.events.append(event)


# ---------------------------------------------------------------------------
# Store helpers
# ---------------------------------------------------------------------------


_MAX_SESSIONS = 30


def _store(session: RoommateSession) -> None:
    with _SESSIONS_LOCK:
        _SESSIONS[session.id] = session
        finished = [(s.created_at, key) for key, s in _SESSIONS.items() if s.settled]
        while len(_SESSIONS) > _MAX_SESSIONS and finished:
            finished.sort()
            _, oldest = finished.pop(0)
            _SESSIONS.pop(oldest, None)


def _require(session_id: str) -> RoommateSession:
    with _SESSIONS_LOCK:
        session = _SESSIONS.get(str(session_id))
    if session is None or not ownership.visible({"owner_id": session.owner_id}):
        raise KeyError(session_id)
    return session


# ---------------------------------------------------------------------------
# HTTP delegation — reached via games_api's /api/games/roommate/ branch.
# ---------------------------------------------------------------------------


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    query = query or {}
    try:
        if path == "/api/games/roommate/catalogue":
            return {
                "max_agents": MAX_AGENTS,
                "min_agents": MIN_AGENTS,
                "supports_start_hour": True,
                "default_start_hour": DEFAULT_START_HOUR,
                "default_tick_minutes": DEFAULT_TICK_MINUTES,
                "default_max_hours": DEFAULT_MAX_HOURS,
                "max_ticks_per_request": MAX_TICKS_PER_REQUEST,
                "rooms": list(ROOMS),
                "activities": list(ACTIVITIES),
                "mood_labels": [{"threshold": threshold, "label": label} for threshold, label in MOOD_LABELS],
            }, 200
        if path == "/api/games/roommate/sessions":
            return {"sessions": list_sessions()}, 200
        if path.startswith("/api/games/roommate/sessions/"):
            session_id = path.rsplit("/", 1)[-1]
            record = get_session(session_id)
            if record is None:
                return {"error": "Unknown session"}, 404
            return record, 200
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except Exception as exc:  # pragma: no cover - defensive
        _LOG.warning("roommate GET %s failed: %s", path, exc)
        return {"error": str(exc)}, 500
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    payload = payload if isinstance(payload, dict) else {}
    try:
        if path == "/api/games/roommate/start":
            return start_session(
                city=str(payload.get("city") or ""),
                agent_ids=[int(i) for i in (payload.get("agent_ids") or [])],
                vibe=str(payload.get("vibe") or ""),
                start_hour=payload.get("start_hour", DEFAULT_START_HOUR),
                tick_minutes=int(payload.get("tick_minutes") or DEFAULT_TICK_MINUTES),
                max_hours=int(payload.get("max_hours") or DEFAULT_MAX_HOURS),
            ), 200
        if path == "/api/games/roommate/tick":
            session_id = str(payload.get("session_id") or "")
            steps = int(payload.get("steps") or 1)
            record = tick(session_id, steps=steps)
            if record is None:
                return {"error": "Unknown session"}, 404
            return record, 200
        if path == "/api/games/roommate/end":
            session_id = str(payload.get("session_id") or "")
            record = end_session(session_id)
            if record is None:
                return {"error": "Unknown session"}, 404
            return record, 200
        if path.startswith("/api/games/roommate/sessions/") and path.endswith("/direct"):
            # POST /api/games/roommate/sessions/{id}/direct
            # body: {agent_id, activity, room?, note?}
            session_id = path.rsplit("/", 2)[-2]
            record = direct_resident(
                session_id,
                agent_id=int(payload.get("agent_id") or 0),
                activity=str(payload.get("activity") or ""),
                room=str(payload.get("room") or "") or None,
                note=str(payload.get("note") or ""),
            )
            if record is None:
                return {"error": "Unknown session"}, 404
            return record, 200
    except KeyError:
        return {"error": "Unknown session"}, 404
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except Exception as exc:  # pragma: no cover - defensive
        _LOG.warning("roommate POST %s failed: %s", path, exc)
        return {"error": str(exc)}, 500
    return {"error": "Unknown endpoint"}, 404


__all__ = [
    "DEFAULT_MAX_HOURS",
    "DEFAULT_START_HOUR",
    "DEFAULT_TICK_MINUTES",
    "MAX_AGENTS",
    "MAX_TICKS_PER_REQUEST",
    "MIN_AGENTS",
    "MOOD_LABELS",
    "ROOMS",
    "Resident",
    "RoommateSession",
    "direct_resident",
    "end_session",
    "get_session",
    "handle_get",
    "handle_post",
    "list_sessions",
    "reset_sessions",
    "start_session",
    "tick",
]
