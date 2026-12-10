"""Reputation — what a neighbour does about a dark act, and who tells whom.

This is layer D of the moral subsystem: the piece the design proposal says is
missing while A and B exist. Right now a resident who is caught does the
documented second-order thing — they lose the rest of their moral credit and
the next good deed pulls harder (Freedman & Gino, 2012) — but **their
neighbours do not find out**. The counter goes up and the event is recorded;
nobody's trust in them moves. A city where betrayal is costless to everyone
except the betrayer is not a city with dark sides, it is a city with selfish
residents.

**The reputation lands on the relationship, not on the moral layer.** That is
the single most important decision in this module. The decision loop already
reads three scalars off each tie — ``obligation``, ``support`` (which is
closeness) and ``friction`` — and turns them into ``relation_pull`` and
``relation_friction``. So a betrayal that lowers trust and raises friction on
the tie is *automatically* felt by the decision loop, with no new weight term,
no new prompt segment and no new channel. The machinery that makes neighbours
drift apart was already there; this module gives it a reason.

Putting the effect in the moral layer instead would have been worse twice over:
it would have needed a second scoring term competing with the two pulls that
are already tuned, and it would have made the moral subsystem depend on the
social subsystem's internals instead of the other way round.

**Who witnessed it.** The action pipeline does not know who else is standing
there, so this module picks the witnesses the way the rest of the moral layer
picks everything else: deterministically, from the actor's own ties, ranked by
closeness. A witness is drawn per candidate with the situational ``witness``
probability, which is the same 0..1 that already damps the exploitative pull
(private opportunity, public opportunity). The draws come from
:func:`gaworld.moral.traits.uniform`, so a resident's witnesses are the same
in every run with the same seed — the way a resident's character is.

**Who told whom.** A witness does not keep a secret like a filing cabinet. It
tells somebody, with a probability, and the person it tells suffers a
*smaller* hit than the witness did — hearsay is weaker evidence. The spread is
bounded on two axes: a hop limit (how far the news travels) and a per-node
probability (how reliably it travels at all). Without both, one bad act in a
dense city would cost the actor every relationship they had, which is a
different and much more violent world than the one being modelled.

**Duplicate suppression.** The same piece of news can reach the same person
twice — once as hearsay and again from the actor directly, or via two
different witnesses. Each arrival carries a signature, and a repeated
signature is not banked twice. Trust does not fall twice for one betrayal.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: Defaults for the reputation layer. Overridable through
#: ``CONFIG["moral"]["reputation"]``.
REPUTATION_DEFAULTS: dict[str, float] = {
    # How many of the actor's closest ties may witness one act.
    "max_witnesses": 3.0,
    # How likely a witness is to pass the news on. Below 1 on purpose: not
    # every witness gossips, and the ones who do are the interesting ones.
    "gossip_probability": 0.35,
    # How many hops the news may travel. Two hops is "the colleague of the
    # colleague" — enough for the news to leave the immediate circle, not
    # enough for the whole city to know by lunchtime.
    "max_hops": 2.0,
    # How much a secondhand report costs, relative to seeing it yourself.
    "hearsay_factor": 0.45,
    # How much trust a direct witness loses.
    "trust_hit": 0.18,
    # How much friction a direct witness gains.
    "friction_rise": 0.16,
    # How much closeness a direct witness loses. Small on purpose: one
    # betrayal damages a tie, it does not delete it.
    "closeness_hit": 0.05,
    # Per-day proportional fade of the betrayal score. The history stays; the
    # score cools.
    "betrayal_decay": 0.03,
    # Cap on the stored history, so a long run cannot grow without bound.
    "max_history": 20.0,
}

#: Where a piece of news came from.
SOURCE_DIRECT = "direct"
SOURCE_HEARSAY = "hearsay"

#: Relationship fields this module owns. They live on the tie, next to the
#: existing ``closeness`` / ``trust`` / ``obligation`` / ``friction``.
_BETRAYAL_KEY = "betrayal"
_HISTORY_KEY = "betrayal_history"


def ensure_reputation_fields(item: dict[str, Any] | None) -> dict[str, Any]:
    """Fill the reputation fields on a tie, in place, and return it.

    Separate from :func:`gaworld.social.network.ensure_relationship_schema`
    on purpose: the social package owns the relationship, and this module
    only borrows two keys on it. Keeping the defaults here means turning the
    moral subsystem off leaves the relationship schema exactly as it was.
    """
    if not isinstance(item, dict):
        item = {}
    item.setdefault(_BETRAYAL_KEY, 0.0)
    history = item.get(_HISTORY_KEY)
    if not isinstance(history, list):
        item[_HISTORY_KEY] = []
    return item


def betrayal_of(item: Mapping[str, Any] | None) -> float:
    """The betrayal score on a tie — 0 for a tie nobody has been let down on."""
    if not isinstance(item, Mapping):
        return 0.0
    try:
        return float(item.get(_BETRAYAL_KEY, 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def history_of(item: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """The list of recorded betrayals on a tie."""
    if not isinstance(item, Mapping):
        return []
    history = item.get(_HISTORY_KEY)
    return list(history) if isinstance(history, list) else []


def _clip(value: float, low: float = 0.0, high: float = 1.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return low
    return max(low, min(high, number))


def _tie(agent: Any, other_id: Any) -> dict[str, Any] | None:
    """The tie from ``agent`` to ``other_id``, or None when there is none."""
    if not isinstance(agent, Mapping):
        return None
    relationships = agent.get("relationships")
    if not isinstance(relationships, Mapping):
        return None
    item = relationships.get(str(other_id))
    if not isinstance(item, dict):
        return None
    return item


def witness_candidates(
    agent: Mapping[str, Any],
    *,
    max_witnesses: int = 3,
) -> list[tuple[str, float]]:
    """The ties that could witness an act by ``agent``, closest first.

    Ranked by ``closeness`` — the people most likely to be around are the
    people the resident is closest to. Ties with no closeness score at all
    are excluded rather than treated as 0.5: an unnamed tie with no
    interaction history is not a witness.

    Returns ``(tie key, closeness)`` pairs.
    """
    if not isinstance(agent, Mapping):
        return []
    relationships = agent.get("relationships")
    if not isinstance(relationships, Mapping):
        return []
    scored: list[tuple[str, float]] = []
    for key, item in relationships.items():
        if not isinstance(item, dict) or item.get("dormant"):
            continue
        if "closeness" not in item:
            continue
        try:
            closeness = float(item.get("closeness", 0.0))
        except (TypeError, ValueError):
            continue
        scored.append((str(key), closeness))
    scored.sort(key=lambda pair: (-pair[1], pair[0]))
    limit = max(0, int(max_witnesses))
    return scored[:limit]


def apply_betrayal(
    item: dict[str, Any],
    *,
    day: int,
    action: str,
    severity: float,
    source: str,
    from_id: Any,
    signature: str,
    trust_hit: float = 0.18,
    friction_rise: float = 0.16,
    closeness_hit: float = 0.05,
    max_history: int = 20,
) -> dict[str, Any] | None:
    """Bank one betrayal on a tie.

    Returns the record that was written, or ``None`` when this exact piece of
    news was already banked — a repeated signature is not banked twice, so
    trust does not fall twice for one betrayal.

    The three scalars move together but not equally. Trust falls fastest
    (it is the belief that the other person can be relied on), friction rises
    (the relationship now costs something to maintain), and closeness barely
    moves (people do not stop being close to someone over one incident —
    they stop trusting them, which is a different and slower-moving thing).
    """
    if not isinstance(item, dict):
        return None
    ensure_reputation_fields(item)
    history: list[dict[str, Any]] = item.setdefault(_HISTORY_KEY, [])

    for entry in history:
        if isinstance(entry, dict) and entry.get("signature") == signature:
            return None

    weight = _clip(severity, 0.0, 1.0)
    if weight <= 0.0:
        return None

    trust_before = float(item.get("trust", 0.5))
    friction_before = float(item.get("friction", 0.5))
    closeness_before = float(item.get("closeness", 0.5))

    item["trust"] = _clip(trust_before - float(trust_hit) * weight)
    item["friction"] = _clip(friction_before + float(friction_rise) * weight)
    item["closeness"] = _clip(closeness_before - float(closeness_hit) * weight)
    item[_BETRAYAL_KEY] = _clip(betrayal_of(item) + weight, 0.0, 4.0)

    record = {
        "day": int(day),
        "action": str(action),
        "severity": round(weight, 4),
        "source": str(source),
        "from": from_id,
        "signature": str(signature),
        "trust": round(float(item["trust"]), 4),
        "friction": round(float(item["friction"]), 4),
        "closeness": round(float(item["closeness"]), 4),
    }
    history.append(record)
    limit = max(1, int(max_history))
    if len(history) > limit:
        del history[: len(history) - limit]
    return record


def decay_betrayal(item: dict[str, Any], rate: float, days: int = 1) -> float:
    """Cool the betrayal score on a tie.

    A proportional fade for the same reason the moral credit uses one: a flat
    subtraction reaches zero after a fixed number of days and turns the score
    into a cutoff instead of a fade. The history is untouched — what happened
    happened; only how hot it is fades.
    """
    if not isinstance(item, dict):
        return 0.0
    try:
        step = float(rate)
    except (TypeError, ValueError):
        return betrayal_of(item)
    if step <= 0:
        return betrayal_of(item)
    span = max(1, int(days))
    factor = max(0.0, 1.0 - step) ** span
    current = betrayal_of(item)
    item[_BETRAYAL_KEY] = round(current * factor, 6)
    return float(item[_BETRAYAL_KEY])


def signature_for(actor_id: Any, day: int, action: str) -> str:
    """The identity of one piece of news, for duplicate suppression.

    Keyed on the actor, the day and the act — so the same incident told to
    the same person twice is one incident. The hop and the source are *not*
    part of it: a secondhand version of the news is the same news, and must
    not bank a second time.
    """
    return f"{actor_id}|{int(day)}|{action}"


__all__ = [
    "REPUTATION_DEFAULTS",
    "SOURCE_DIRECT",
    "SOURCE_HEARSAY",
    "apply_betrayal",
    "betrayal_of",
    "decay_betrayal",
    "ensure_reputation_fields",
    "history_of",
    "signature_for",
    "witness_candidates",
]
