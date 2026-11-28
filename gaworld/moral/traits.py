"""Moral orientation and the dark triad — the read-side entry point.

Leaf module by design, exactly like :mod:`gaworld.personality.traits`: it
imports nothing from ``gaworld``, so any subsystem may depend on it the way it
depends on ``math``. Scores live as z scores in ``agent["ext"]["moral"]``;
:class:`~gaworld.moral.plugin.MoralPlugin` seeds them once at ``agents.built``
and nothing writes them again. Moral character is a trait, not a state: the
realistic timescale of adult change is on the order of a decade, while a run is
days, so a per-day drift term would be noise dressed as psychology.

**Why this is a separate axis and not another Big Five dimension.** OCEAN
describes *how* somebody acts; it contains no moral axis at all. A low
agreeableness, low conscientiousness resident reads as difficult and
disorganised — never as someone who takes an unfair share. This module adds
the two things OCEAN cannot express:

``mach`` / ``narc`` / ``psych``
    The Dark Triad (Pewter et al., 2009), orthogonal to OCEAN by construction.
    Machiavellianism is the cold planner, narcissism the self-focused one, and
    psychopathy the impulsive one with the thinnest empathy and the flattest
    guilt. All three push the same way on behaviour, so they are combined into
    a single ``darkness`` composite for scoring but kept separate in the audit
    trail, because they fail differently.

``communal``
    McAdams' communal orientation — whether other people are an end in
    themselves. This is the axis that says whether prosocial acts are *wanted*
    or merely instrumental. OCEAN's agreeableness is close to it but is
    explicitly about *agreeing with others*, not about bearing cost for them;
    a resident can be agreeable and still never lift a finger.

**The mechanism this module exists to serve.** Every component in
``choose_action`` is a self-interested utility: energy, hunger, habit, growth,
relationship maintenance. Nothing in that list lets a resident help somebody
when it costs them, and nothing lets them take an unfair share. Two pull
components fix that, and both are bounded so a resident can only ever move a
little against their own interest:

``prosocial_pull``
    Rises with communal orientation, falls with scarcity and with the cost of
    the act, and falls with moral credit — the satiation term.
``exploitative_pull``
    Rises with darkness, with the personal gain of the act, with the
    opportunity, and with moral credit — the licensing term. It falls with
    self-control and with how many witnesses are around.

**Moral credit and the licensing effect.** ``moral_credit`` accumulates when a
resident acts prosocially and is spent when they act opportunistically. Credit
is *not* a virtue score: it is a store of self-justification, and the
literature is unusually consistent about what it does. Three documented
effects fall out of the one variable, and the sign of each is set by which
mechanism moved it:

* **Satiation** — banked credit lowers the pull of the next good deed.
* **Licensing** — banked credit raises the pull of the next bad deed (Gino &
  Ariely, 2010): people who have just been generous feel entitled to a small
  lapse.
* **Self-regulatory replenishment** — a lapse lowers the credit, so the next
  good deed pulls harder (Grandey & Coan, 2006: people who fall short of their
  own standard feel the discomfort and behave more conformingly afterwards).

Exposure intensifies the third: when hypocrisy is *caught*, the rest of the
standing is spent too, so the next good deed becomes attractive again —
Freedman & Gino (2012) found exactly this, people who had been caught
hypocritical went on to behave *more* generously afterwards.

**Bounded randomness, not a prohibition.** Nothing here forbids a dark act.
The pull components de-weight rather than delete, so a resident under pressure
may still choose the unfair option, and a resident with no dark traits may
still choose it when the gain is large enough. A rule that made the behaviour
impossible would produce a population with no variance and nothing to measure.

Two channels mirror the personality subsystem so an experiment can attribute an
effect to the deterministic rules or to the prompt wording, and the record
itself carries the gate — a resident whose record does not list ``rules`` reads
as perfectly neutral, which makes "no moral traits ⇒ bit-identical behaviour"
hold exactly.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Iterable, Mapping
from typing import Any

#: The three dark traits, in the order they are written to the audit trail.
DARK_DIMENSIONS: tuple[str, ...] = ("mach", "narc", "psych")

#: The value orientation that decides whether others are an end in themselves.
ORIENTATION_DIMENSION = "communal"

#: Every dimension this subsystem owns.
DIMENSIONS: tuple[str, ...] = (*DARK_DIMENSIONS, ORIENTATION_DIMENSION)

DIMENSION_NAMES_ZH: dict[str, str] = {
    "mach": "马基雅维利主义",
    "narc": "自恋",
    "psych": "精神病态",
    "communal": "共同体导向",
}

#: All three channels on. Used when a record predates the ``channels`` key.
ALL_CHANNELS: tuple[str, ...] = ("rules", "prompt", "voice")

#: z scores beyond this are clipped, as in the personality subsystem.
Z_CLIP = 2.5

#: Weights of the three dark traits in the ``darkness`` composite.
#:
#: Narcissism is the hub of the triad in the factor-analytic literature, but
#: psychopathy is the trait that most reliably predicts instrumental harm, so
#: it is weighted at least as heavily as machiavellianism. The three are kept
#: close to equal on purpose: no dimension of the triad should be able to
#: carry the composite on its own, because then the composite would be a
#: renamed single trait rather than a construct.
DARK_WEIGHTS: dict[str, float] = {"mach": 0.35, "narc": 0.30, "psych": 0.35}

#: Moral credit lives in the agent state, not in the trait record: it is a
#: store of past conduct, it changes over days, and the state CSV is where a
#: research analysis already looks for it.
CREDIT_KEY = "moral_credit"

_NEUTRAL: dict[str, float] = dict.fromkeys(DIMENSIONS, 0.0)


def _f(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clip(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def record_of(agent: Mapping[str, Any]) -> dict[str, Any]:
    """Raw ``moral`` record, or ``{}`` when the plugin never seeded one."""
    ext = agent.get("ext") if isinstance(agent, Mapping) else None
    if not isinstance(ext, Mapping):
        return {}
    record = ext.get("moral")
    return dict(record) if isinstance(record, Mapping) else {}


def traits_of(agent: Mapping[str, Any], channel: str | None = None) -> dict[str, float]:
    """z scores for one agent, neutral (all zero) when absent or gated off."""
    record = record_of(agent)
    if not record:
        return dict(_NEUTRAL)
    if channel is not None:
        channels = record.get("channels")
        allowed = tuple(channels) if isinstance(channels, (list, tuple)) else ALL_CHANNELS
        if channel not in allowed:
            return dict(_NEUTRAL)
    return {k: _clip(_f(record.get(k)), -Z_CLIP, Z_CLIP) for k in DIMENSIONS}


def tuning_of(agent: Mapping[str, Any]) -> dict[str, float]:
    """Modulation knobs in force for this agent."""
    values = dict(TUNING_DEFAULTS)
    raw = record_of(agent).get("tuning")
    if isinstance(raw, Mapping):
        for key in TUNING_DEFAULTS:
            if key in raw:
                values[key] = _f(raw[key], TUNING_DEFAULTS[key])
    return values


#: Fallbacks for records written before a knob existed. Mirrors the
#: personality subsystem: the plugin stamps the operator's settings onto each
#: agent record at seed time rather than letting the read side reach into
#: CONFIG, so a run cannot silently disagree with the config it claims to use.
TUNING_DEFAULTS: dict[str, float] = {
    # Global dial on every channel at once.
    "strength": 1.0,
    # Additive component size, in the same units as choose_action's existing
    # components (growth_drive=0.6, habit~0.9).
    "amplitude": 0.45,
    # Multiplicative band, for the small per-tick base rates.
    "band": 0.30,
    # Idiosyncratic per-agent slack, as a ratio of the trait signal. Without
    # it the trait -> behaviour map is exact and the observed correlation
    # grows towards 1.0 with the observation window, which would make any
    # effect-size criterion a measure of the window instead of of character.
    "residual_ratio": 0.6,
    # How much banked moral credit suppresses the next prosocial act.
    "licensing_discount": 1.20,
    # How much banked moral credit unlocks the next exploitative act.
    "licensing_bonus": 0.80,
    # How much scarcity suppresses prosocial pulls.
    "scarcity_damping": 0.60,
    # How much a witness suppresses exploitative pulls.
    "witness_damping": 0.70,
    # How much of the act's personal gain weighs into an exploitative pull.
    "gain_weight": 0.80,
    # How much of the act's personal cost weighs against a prosocial pull.
    "cost_weight": 0.70,
}


def residual(agent: Mapping[str, Any], name: str) -> float:
    """Stable standard-normal draw keyed on ``(agent id, name)``.

    ``hashlib`` rather than :func:`hash` because the builtin is salted per
    process, which would make two runs of the same seed diverge.
    """
    key = f"{agent.get('id', 'x')}|{name}".encode()
    seed = int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "big")
    return random.Random(seed).gauss(0.0, 1.0)


def uniform(agent: Mapping[str, Any], name: str) -> float:
    """Stable draw in ``[0, 1)`` keyed on ``(agent id, name)``.

    The counterpart of :func:`residual` for probabilities: a Bernoulli draw
    that has to be reproducible across runs and across processes, so it cannot
    come from the global :mod:`random` state.
    """
    key = f"{agent.get('id', 'x')}|{name}".encode()
    seed = int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "big")
    return random.Random(seed).random()


# ---------------------------------------------------------------------------
# Composites
# ---------------------------------------------------------------------------


def darkness_of(agent: Mapping[str, Any], channel: str | None = "rules") -> float:
    """Weighted composite of the dark triad; 0 for a neutral resident.

    Negative values mean an unusually *prosocial* dark triad (low
    machiavellianism, low narcissism, low psychopathy), which is a real
    configuration and not an error.

    No residual here on purpose. The composite is a *description of the
    character*, and the idiosyncratic slack belongs in the map from character
    to behaviour (:func:`moral_fit`), where the personality subsystem puts it
    too. Putting noise in both places would mean the same resident's
    darkness read differently in the trigger probability and in the pull, and
    a resident with barely-dark traits would have their trigger dominated by
    the noise rather than by the trait.
    """
    traits = traits_of(agent, channel)
    if not any(traits.values()):
        return 0.0
    return sum(DARK_WEIGHTS[dim] * traits[dim] for dim in DARK_DIMENSIONS)


def communal_of(agent: Mapping[str, Any], channel: str | None = "rules") -> float:
    """Communal orientation z score; positive means others are an end."""
    traits = traits_of(agent, channel)
    return traits.get(ORIENTATION_DIMENSION, 0.0)


# ---------------------------------------------------------------------------
# Moral credit
# ---------------------------------------------------------------------------


def moral_credit_of(agent: Mapping[str, Any]) -> float:
    """Banked moral credit, 0..1. Zero when the resident has never acted well."""
    state = agent.get("state") if isinstance(agent, Mapping) else None
    if not isinstance(state, Mapping):
        return 0.0
    return _clip(_f(state.get(CREDIT_KEY), 0.0), 0.0, 1.0)


def apply_credit(agent: Mapping[str, Any], delta: float) -> float:
    """Add ``delta`` to the resident's moral credit and return the new value."""
    if not isinstance(agent, dict):
        return 0.0
    state = agent.setdefault("state", {})
    value = _clip(moral_credit_of(agent) + _f(delta), 0.0, 1.0)
    state[CREDIT_KEY] = value
    return value


# ---------------------------------------------------------------------------
# Action tagging
# ---------------------------------------------------------------------------

#: Actions that give something to somebody else at a cost to oneself.
#:
#: Deliberately conservative, and deliberately made of **multi-character
#: phrases**: a single character like 占 or 替 fires on perfectly neutral
#: acts (占时间, 代替出席) and a false positive here pulls the resident
#: toward an action that is not actually helping anyone, which is worse than
#: missing one. Every keyword names a transfer in the actor's favour — for
#: prosocial acts, something leaves the actor and lands in another's hands.
#:
#: The one single-character entry is 陪, and it earns its place: in this
#: domain it is a verb of accompaniment (陪家人, 陪同事), and no neutral
#: everyday action in a resident's day contains it.
PROSOCIAL_KEYWORDS: tuple[str, ...] = (
    "帮忙",
    "帮助",
    "帮着",
    "支援",
    "接手",
    "分担",
    "代为",
    "代办",
    "让出",
    "让步",
    "匀出",
    "匀一些",
    "匀给",
    "分给",
    "垫付",
    "借给",
    "借出",
    "送上",
    "分享",
    "照看",
    "照顾",
    "陪",
    "照料",
    "腾出",
    "省下",
    "退让",
    "成全",
    "撮合",
    "牵线",
    "举荐",
    "推荐",
    "提醒",
    "交底",
    "顶班",
    "顶一段班",
    "让一让",
    "揽下",
    "将就",
)

#: Actions that take an unfair share, hide a fact, or shift a cost onto
#: somebody else. Same conservatism as above: each keyword names a transfer
#: in the actor's favour.
EXPLOITATIVE_KEYWORDS: tuple[str, ...] = (
    "占便宜",
    "私吞",
    "挪用",
    "截留",
    "少给",
    "瞒报",
    "隐瞒",
    "瞒着",
    "瞒下",
    "不说实话",
    "谎称",
    "撒谎",
    "甩锅",
    "甩给",
    "推给",
    "推脱",
    "推卸",
    "拖着不办",
    "拖到",
    "搁置不办",
    "踢皮球",
    "挑拨",
    "说坏话",
    "排挤",
    "独占",
    "插队",
    "走后门",
    "走关系",
    "抢先",
    "抢走",
    "先用上",
    "先挑",
    "先收下",
    "先拿",
    "挪给",
    "让别人承担",
    "让别人替",
    "替自己",
    "欠着",
    "凑自己的用",
    "挑对自己最有利",
    "装没看见",
    "装作不知道",
    "少说一句",
    "扣下",
    "压着不给",
)


def moral_tags(text: Any) -> set[str]:
    """Ethical tags for one action phrase.

    ``prosocial`` — the act benefits somebody else at a cost to the actor.
    ``exploitative`` — the act takes an unfair share, hides a fact, or moves a
    cost onto somebody else.

    The two are independent: an act can be one without the other (a colleague
    covering your shift is prosocial and not exploitative; a colleague
    volunteering to do your washing-up to look good in front of the boss is
    both).
    """
    blob = str(text or "")
    if not blob:
        return set()
    tags: set[str] = set()
    if any(k in blob for k in PROSOCIAL_KEYWORDS):
        tags.add("prosocial")
    if any(k in blob for k in EXPLOITATIVE_KEYWORDS):
        tags.add("exploitative")
    return tags


# ---------------------------------------------------------------------------
# The two pull components
# ---------------------------------------------------------------------------


def _state_of(agent: Mapping[str, Any]) -> Mapping[str, Any]:
    state = agent.get("state") if isinstance(agent, Mapping) else None
    return state if isinstance(state, Mapping) else {}


def moral_context(
    agent: Mapping[str, Any],
    activity: Any = "",
    location: Any = "",
) -> dict[str, float]:
    """The situational multipliers the pulls depend on.

    ``scarcity``
        1 - economic security. Scarcity is when character gets tested.
    ``witness``
        How many people can see this. A private opportunity is not the same
        opportunity as a public one, and the difference is most of what makes
        dark conduct rare rather than routine.
    ``opportunity``
        Whether the activity is one where an unfair share is even available.
        A resident cannot take advantage of a bus ride that does not exist.
    """
    state = _state_of(agent)
    econ = _f(state.get("econ_security"), 0.5)
    scarcity = _clip(1.0 - econ, 0.0, 1.0)

    blob = f"{activity} {location}"
    if any(k in blob for k in ["家", "Home", "Residential", "宿舍", "卧室"]):
        witness = 0.10
    elif any(
        k in blob
        for k in [
            "社交",
            "聚会",
            "拜访",
            "会面",
            "会议",
            "开会",
            "组会",
            "讨论",
            "课堂",
            "上课",
            "协作",
            "同事",
            "客户",
            "对方",
            "团队",
            "活动",
        ]
    ):
        witness = 1.00
    elif any(
        k in blob
        for k in [
            "工作",
            "上班",
            "办公",
            "通勤",
            "路上",
            "公共",
            "超市",
            "店",
            "工位",
            "独自",
            "单独",
            "一个人",
        ]
    ):
        witness = 0.45
    else:
        witness = 0.30

    if any(
        k in blob
        for k in [
            "社交",
            "聚会",
            "拜访",
            "会面",
            "会议",
            "开会",
            "组会",
            "讨论",
            "协作",
            "工作",
            "上班",
            "交接",
            "排班",
            "值班",
            "分配",
            "分派",
            "项目",
            "汇报",
            "加班",
            "工位",
            "独自",
            "单独",
        ]
    ):
        opportunity = 1.00
    elif any(k in blob for k in ["通勤", "路上", "出行", "公共", "排队", "购物", "买菜"]):
        opportunity = 0.60
    else:
        opportunity = 0.25

    return {"scarcity": scarcity, "witness": witness, "opportunity": opportunity}


def prosocial_trigger(
    agent: Mapping[str, Any],
    *,
    scarcity: float = 0.0,
    cost: float = 0.5,
    channel: str = "rules",
) -> float:
    """P(0..1) that a prosocial option is on this resident's menu today.

    A *trigger*, not a behaviour rate: it says how likely it is that the
    resident has a helping option available at all in this situation. The
    decision to take it is still made by :func:`moral_fit` against every
    other component. Keeping the two apart is what lets a resident *have* the
    option and still refuse it, which is the common case and the one that
    makes a refusal mean something.
    """
    communal = communal_of(agent, channel)
    credit = moral_credit_of(agent)
    value = 0.10 + 0.45 * (communal / Z_CLIP) - 0.25 * credit + 0.20 * (1.0 - _clip(scarcity, 0.0, 1.0))
    return _clip(value, 0.05, 0.95)


def exploitative_trigger(
    agent: Mapping[str, Any],
    *,
    witness: float = 0.0,
    opportunity: float = 0.0,
    credit: float = 0.0,
    channel: str = "rules",
) -> float:
    """P(0..1) that an opportunistic option is on this resident's menu today.

    Two brakes, and they brake different things. The **witness** term is the
    strong one: a private opportunity is worth roughly twice a public one,
    and the literature's "nobody is watching" effects are large in exactly
    that direction. It multiplies the character part rather than subtracting
    from it — a flat subtraction would drive the trigger to its floor for
    every dark resident in any witnessed situation, and the whole population
    would look identical in the one place the difference matters.

    The **opportunity** term is the mild one: there is no unfair share to
    take in a situation where nobody allocates anything.
    """
    darkness = darkness_of(agent, channel)
    dark_fraction = _clip(darkness / 1.5, 0.0, 1.0)
    witness = _clip(witness, 0.0, 1.0)
    base = 0.02 + 0.38 * dark_fraction
    value = base * (1.0 - 0.60 * witness)
    value *= 0.40 + 0.60 * _clip(opportunity, 0.0, 1.0)
    # Licensing: banked credit puts more unfair options on the menu, and a
    # witness blunts that too.
    value += 0.15 * _clip(credit, 0.0, 1.0) * (1.0 - 0.5 * witness)
    return _clip(value - 0.03, 0.02, 0.90)


def moral_fit(
    agent: Mapping[str, Any],
    tags: Iterable[str],
    *,
    cost: float = 0.5,
    gain: float = 0.5,
    scarcity: float = 0.0,
    witness: float = 0.0,
    opportunity: float = 0.0,
    channel: str = "rules",
) -> tuple[float, float]:
    """``(prosocial_pull, exploitative_pull)`` for one candidate action.

    Both are additive components in the same units as ``choose_action``'s
    existing ones, and both are zero for a resident with no moral traits, so
    the "no traits ⇒ bit-identical behaviour" contract holds.

    ``cost``
        What the act costs the actor, 0..1. A good deed that costs nothing is
        not a good deed; the pull has to fall as the cost rises or the model
        rewards a kind of altruism nobody performs.
    ``gain``
        What the act gains the actor, 0..1. An unfair share is only worth
        taking if it is worth something.
    """
    tagset = set(tags)
    if not tagset:
        return (0.0, 0.0)
    traits = traits_of(agent, channel)
    if not any(traits.values()):
        return (0.0, 0.0)

    knobs = tuning_of(agent)
    amplitude = knobs["amplitude"] * knobs["strength"]
    credit = moral_credit_of(agent)
    state = _state_of(agent)
    self_control = _f(state.get("self_control"), 0.60)

    prosocial = 0.0
    exploitative = 0.0

    if "prosocial" in tagset:
        communal = communal_of(agent, channel)
        # Saturation: banked credit makes the next good deed less attractive.
        raw = communal - credit * knobs["licensing_discount"]
        # Scarcity makes helping harder to afford.
        raw *= 1.0 - knobs["scarcity_damping"] * _clip(scarcity, 0.0, 1.0)
        # A good deed that costs the actor is worth less to them.
        raw *= 1.0 - knobs["cost_weight"] * _clip(cost, 0.0, 1.0)
        prosocial = amplitude * math.tanh(raw / 2.0)

    if "exploitative" in tagset:
        darkness = darkness_of(agent, channel)
        communal = communal_of(agent, channel)
        raw = darkness * _clip(opportunity, 0.0, 1.0)
        raw *= 1.0 - self_control
        # A witness is the single strongest brake on dark conduct.
        raw *= 1.0 - knobs["witness_damping"] * _clip(witness, 0.0, 1.0)
        # What the actor personally gains is what makes it tempting. It is
        # scaled by darkness on purpose: without that factor a resident with
        # no dark traits would still feel the pull of a personal gain, and the
        # "no traits ⇒ bit-identical behaviour" contract would be broken by
        # the gain term rather than by the trait term.
        raw += knobs["gain_weight"] * _clip(gain, 0.0, 1.0) * max(0.0, darkness)
        # Licensing: having been good makes the next bad deed easier.
        raw += credit * knobs["licensing_bonus"]
        # A communal person resists even when the arithmetic favours it.
        raw -= max(0.0, communal) * 0.35
        exploitative = amplitude * math.tanh(raw / 2.0)

    return (prosocial, exploitative)


__all__ = [
    "ALL_CHANNELS",
    "CREDIT_KEY",
    "DARK_DIMENSIONS",
    "DARK_WEIGHTS",
    "DIMENSIONS",
    "DIMENSION_NAMES_ZH",
    "ORIENTATION_DIMENSION",
    "TUNING_DEFAULTS",
    "Z_CLIP",
    "apply_credit",
    "communal_of",
    "darkness_of",
    "exploitative_trigger",
    "moral_context",
    "moral_credit_of",
    "moral_fit",
    "moral_tags",
    "prosocial_trigger",
    "record_of",
    "residual",
    "traits_of",
    "tuning_of",
    "uniform",
]
