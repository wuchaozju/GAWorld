"""Who sees a published message, and what it does to them.

Two questions, one module:

**Reach** — will this resident come across this message? Three factors, all
read off the resident the simulation already has:

``habit``
    Do they normally use this medium at all? A 70-year-old reads the paper;
    a 22-year-old scrolls a local forum. Job, age, education and
    ``platform_dependence`` decide it.
``attention``
    Will they notice it if it crosses their path? Driven by the message's
    ``importance``, whether its topic matches their interests, and whether it
    is a city-wide broadcast.
``reach``
    The medium's own ceiling — how far one of its messages can travel at all.

The product is the exposure probability. It is **not** a hard filter: a
resident who never reads the paper still reads it when the headline is big
enough and the paper's reach is wide enough. Randomness is bounded rather
than excluded, which is the house rule for behavioural realism here.

**Effect** — what does the message do to the reader? It moves the nine state
variables the decision loop already reads, and nothing else:

* negative news raises ``stress`` (a resident who tolerates risk less feels
  it more);
* positive news lifts ``emotion``;
* bad economic news lowers ``econ_security``;
* good local news lifts ``city_identity``;
* a policy bulletin is scaled by the reader's ``policy_sensitivity``.

Every delta is capped, per message and per day, so no single headline can
wreck a resident's week. The magnitudes below are **modelling guesses**
(mechanism class (c)): they set the size of a nudge, not the shape of any
mechanism, and every one of them is configuration.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from typing import Any

from gaworld.media.schema import LOCAL_TOPICS, POLICY_TOPICS, Message, Outlet

#: Reach tuning. ``attention_floor`` is the share of the exposure that comes
#: from the medium alone; a message nobody is interested in still gets that
#: much, because public media does not only reach the interested.
DEFAULT_REACH_CONFIG: dict[str, Any] = {
    "attention_floor": 0.55,
    "attention_weight": 0.45,
    "interest_bonus": 0.12,
    "broadcast_bonus": 0.20,
    "habit_floor": 0.05,
    "habit_ceiling": 0.98,
}

#: Effect tuning: the base scale of a reaction, the per-message caps that
#: catch the extremes, and the per-day ceiling that stops four headlines in
#: one day from compounding.
DEFAULT_EFFECT_CONFIG: dict[str, Any] = {
    "enabled": True,
    # A headline read at full force (importance 1, tone 1) moves a reader by
    # this much on a 0..1 state. Ordinary news lands well below it, so the
    # per-message caps only bite on the extremes.
    "base_scale": 0.05,
    "stress_cap": 0.06,
    "emotion_cap": 0.05,
    "econ_cap": 0.04,
    "identity_cap": 0.03,
    "daily_stress_cap": 0.08,
    "daily_emotion_cap": 0.06,
    "credibility_floor": 0.60,
    "credibility_weight": 0.80,
}

#: Words that mark a resident as someone who works in the media. They read
#: more of everything, which is a labour-market fact, not a personality one.
_MEDIA_JOBS: tuple[str, ...] = ("记者", "编辑", "主播", "传媒", "新闻", "出版", "编导", "评论员")
_TEACHING_JOBS: tuple[str, ...] = ("教师", "老师", "教授", "讲师", "教育")
_MEDICAL_JOBS: tuple[str, ...] = ("医生", "护士", "医师", "药师", "心理")


def _clip(value: Any, low: float, high: float, default: float = 0.0) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN
        return default
    return max(low, min(high, num))


def _age(agent: dict[str, Any]) -> int:
    try:
        return int(float(agent.get("age", 30)))
    except (TypeError, ValueError):
        return 30


def _state(agent: dict[str, Any]) -> dict[str, Any]:
    state = agent.get("state")
    return state if isinstance(state, dict) else {}


def _text_of(agent: dict[str, Any], key: str) -> str:
    value = agent.get(key)
    return str(value or "")


def habit_score(agent: dict[str, Any], outlet: Outlet) -> float:
    """How likely this resident is to use this medium at all (0…1)."""
    cfg = DEFAULT_REACH_CONFIG
    age = _age(agent)
    state = _state(agent)
    platform = _clip(state.get("platform_dependence", 0.5), 0.0, 1.0, 0.5)
    job = _text_of(agent, "job")
    education = _text_of(agent, "education")
    employment = _text_of(agent, "employment").lower()
    profile = f"{job}{education}"

    if outlet.kind == "tv":
        score = 0.85
        if age >= 65:
            score += 0.08
        elif age < 25:
            score -= 0.08
        if employment == "not_in_labor_force":
            score += 0.06  # at home more often
        if any(word in job for word in _MEDIA_JOBS + _TEACHING_JOBS):
            score += 0.06
    elif outlet.kind == "newspaper":
        score = 0.62
        if age >= 50:
            score += 0.12
        elif age < 30:
            score -= 0.10
        if any(word in education for word in ("本科", "硕士", "博士", "大专")):
            score += 0.08
        if any(word in job for word in _MEDIA_JOBS + _TEACHING_JOBS + _MEDICAL_JOBS):
            score += 0.06
    elif outlet.kind == "radio":
        score = 0.50
        if employment == "employed":
            score += 0.18  # the commute is when radio is on
        if age < 30:
            score += 0.08
        if any(word in job for word in _MEDIA_JOBS):
            score += 0.08
    else:  # online
        score = 0.30 + 0.55 * platform
        if age < 30:
            score += 0.08
        elif age >= 65:
            score -= 0.10

    return _clip(score, cfg["habit_floor"], cfg["habit_ceiling"], 0.5)


def attention_score(
    agent: dict[str, Any],
    message: Message,
    *,
    interests: Iterable[str] = (),
) -> float:
    """Whether this resident would notice the message if it crossed their path."""
    cfg = DEFAULT_REACH_CONFIG
    attention = 0.35 + cfg["attention_weight"] * _clip(message.importance, 0.0, 1.0, 0.5)
    topic = str(message.topic or "")
    tokens = [str(i).strip() for i in interests if str(i).strip()]
    if tokens and any(token in topic or topic in token for token in tokens):
        attention += cfg["interest_bonus"]
    if message.broadcast:
        attention += cfg["broadcast_bonus"]
    return _clip(attention, 0.0, 1.0, 0.5)


def exposure_probability(
    agent: dict[str, Any],
    outlet: Outlet,
    message: Message,
    *,
    config: dict[str, Any] | None = None,
    interests: Iterable[str] = (),
) -> float:
    """The probability that this resident comes across this message."""
    cfg = {**DEFAULT_REACH_CONFIG, **(config or {})}
    if message.broadcast:
        # A city-wide broadcast reaches everybody. What differs between
        # readers is how hard it lands, not whether they see it.
        return 1.0
    habit = habit_score(agent, outlet)
    attention = attention_score(agent, message, interests=interests)
    floor = _clip(cfg["attention_floor"], 0.0, 1.0, 0.55)
    # The medium's own floor carries a message nobody asked for; attention
    # adds the rest on top of it.
    shape = _clip(floor + (1.0 - floor) * attention, 0.0, 1.0, 0.6)
    return _clip(_clip(outlet.reach, 0.0, 1.0, 0.6) * habit * shape, 0.0, 1.0, 0.0)


def is_exposed(
    agent: dict[str, Any],
    outlet: Outlet,
    message: Message,
    *,
    config: dict[str, Any] | None = None,
    seed: Any = 0,
    interests: Iterable[str] = (),
) -> bool:
    """The exposure draw.

    Seeded by ``(seed, outlet, message, resident)`` so the answer does not
    depend on the order residents are processed in, and does not change when
    the same run is replayed. Without this, "how many people saw it" would
    depend on iteration order, which makes the measurement meaningless.
    """
    probability = exposure_probability(agent, outlet, message, config=config, interests=interests)
    if probability >= 1.0:
        return True
    if probability <= 0.0:
        return False
    agent_id = agent.get("id", 0)
    rng = random.Random(f"media:{seed}:{outlet.id}:{message.id}:{agent_id}")
    return rng.random() < probability


def state_deltas(
    agent: dict[str, Any],
    message: Message,
    outlet: Outlet,
    *,
    config: dict[str, Any] | None = None,
) -> dict[str, float]:
    """The state changes this message causes in this reader (may be empty)."""
    cfg = {**DEFAULT_EFFECT_CONFIG, **(config or {})}
    if not cfg.get("enabled", True):
        return {}
    state = _state(agent)
    tone = _clip(message.tone, -1.0, 1.0, 0.0)
    importance = _clip(message.importance, 0.0, 1.0, 0.5)
    if abs(tone) < 0.05:
        return {}
    topic = str(message.topic or "")

    credibility = _clip(outlet.credibility, 0.0, 1.0, 0.6)
    strength = cfg["credibility_floor"] + cfg["credibility_weight"] * credibility
    scale = _clip(cfg.get("base_scale", 0.05), 0.0, 1.0, 0.05)
    magnitude = importance * abs(tone) * strength * scale

    # A policy bulletin lands harder on someone who watches policy closely.
    if topic in POLICY_TOPICS:
        sensitivity = _clip(state.get("policy_sensitivity", 0.5), 0.0, 1.0, 0.5)
        magnitude *= 0.6 + 0.8 * sensitivity

    deltas: dict[str, float] = {}
    if tone < 0:
        # Risk tolerance damps the alarm: a resident who tolerates risk
        # absorbs the same headline with less strain.
        risk = _clip(state.get("risk_preference", 0.45), 0.0, 1.0, 0.45)
        deltas["stress"] = magnitude * (1.2 - 0.4 * risk)
        deltas["emotion"] = -magnitude * 0.5
        if topic == "经济":
            deltas["econ_security"] = -magnitude
    else:
        deltas["emotion"] = magnitude
        deltas["stress"] = -magnitude * 0.35
        if topic in LOCAL_TOPICS:
            deltas["city_identity"] = magnitude

    caps = {
        "stress": cfg["stress_cap"],
        "emotion": cfg["emotion_cap"],
        "econ_security": cfg["econ_cap"],
        "city_identity": cfg["identity_cap"],
    }
    return {key: _clip(value, -caps[key], caps[key], 0.0) for key, value in deltas.items() if value}


__all__ = [
    "DEFAULT_EFFECT_CONFIG",
    "DEFAULT_REACH_CONFIG",
    "attention_score",
    "exposure_probability",
    "habit_score",
    "is_exposed",
    "state_deltas",
]
