"""一张选票。

选票有两种用法：公投（支持 / 反对 / 弃权）和选举（在若干候选人里挑一个）。
两者共用同一套解析与计票，所以解析放在这里 ——
``gaworld/apps/referendum_api.py`` 与域内的 ``gaworld/elections/`` 都依赖它，
而域内包不得反向依赖 ``gaworld.apps``（``tests/test_architecture.py`` 硬门禁）。

一张读不懂的票仍然算「投了」，但它落在**谁也不沾**的那一栏：不进任何一方的票数。
"""

from __future__ import annotations

from typing import Any

#: 弃权。
ABSTAIN = "abstain"

#: 「说不清」—— 计了票，但两边都不沾。
OTHER = "other"

#: 模型答案里可能出现的弃权说法。
_ABSTAIN_WORDS = ("弃权", "不投", "不选", "abstain")


def coerce_choice(value: Any, options: list[str]) -> str:
    """Map a free-text answer onto one of the options."""
    text = str(value or "").strip()
    if not text:
        return OTHER
    if text in options:
        return text
    for option in options:
        if option and option in text:
            return option
    lowered = text.lower()
    for option in options:
        if option and option.lower() in lowered:
            return option
    if any(word in text for word in _ABSTAIN_WORDS):
        return ABSTAIN
    return OTHER


def parse_ballot(raw: str, options: list[str], coerce=None) -> dict[str, Any]:
    """Read one ballot, tolerating prose around the JSON.

    An unreadable reply becomes ``other`` with zero strength: it is counted
    as cast but it never lands on either side of the margin.

    ``coerce`` is the domain's own vocabulary: a callable that maps the
    free-form answer onto one of ``options``. The default matches an option
    inside the text. A domain with synonyms or negations ("不支持" contains
    "支持") passes its own, because that knowledge is not generic.

    The answer is read from ``choice`` or from ``stance`` — the two names
    the existing prompts use for the same field.
    """
    from gaworld.llm.parsing import first_json_object

    text = str(raw or "").strip()
    payload = first_json_object(text)
    if not payload:
        return {"choice": OTHER, "strength": 0, "say": text[:120]}
    try:
        strength = int(float(payload.get("strength", 50)))
    except (TypeError, ValueError):
        strength = 50
    answer = payload.get("choice", payload.get("stance"))
    choice = coerce(answer) if coerce else coerce_choice(answer, options)
    return {
        "choice": choice,
        "strength": max(0, min(100, strength)),
        "say": str(payload.get("say") or "").strip()[:200],
    }


def tally_ballots(votes: list[dict[str, Any]], options: list[str]) -> dict[str, Any]:
    """Counts per option, plus the weight each side carries."""
    counts = {option: 0 for option in options}
    counts[OTHER] = 0
    counts[ABSTAIN] = 0
    weighted = {option: 0.0 for option in options}
    for vote in votes or []:
        choice = str(vote.get("choice") or OTHER)
        if choice not in counts:
            choice = OTHER
        counts[choice] += 1
        if choice in weighted:
            weighted[choice] += float(vote.get("strength", 0) or 0) / 100.0
    return {
        "counts": counts,
        "weighted": {option: round(value, 3) for option, value in weighted.items()},
        "cast": len(votes or []),
    }


def winner(tally: dict[str, Any], options: list[str]) -> str | None:
    """The heaviest option, or ``None`` when the vote is tied.

    A tie has no winner on purpose: the caller decides what to do with it
    (an election keeps the incumbent, a referendum is a draw).
    """
    weighted = (tally or {}).get("weighted") or {}
    best = None
    best_value = 0.0
    tied = False
    for option in options:
        value = float(weighted.get(option, 0.0) or 0.0)
        if best is None:
            if value > 0.0:
                best, best_value = option, value
            continue
        if value > best_value + 1e-9:
            best, best_value, tied = option, value, False
        elif abs(value - best_value) <= 1e-9:
            tied = True
    return None if tied else best


__all__ = ["ABSTAIN", "OTHER", "coerce_choice", "parse_ballot", "tally_ballots", "winner"]
