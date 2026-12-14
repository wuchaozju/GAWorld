"""Scoring for simulated policy reactions and matched comparisons.

Every comparison uses the same intersection of respondent IDs, even when
only a third arm has missing replies. The original per-arm summaries remain
available for diagnosing missing responses.
"""

from __future__ import annotations

import math
import statistics
from typing import Any

SCORING_VERSION = 2
MIN_SAMPLE = 3
#: Composite score weights; every component is first mapped onto 0..1.
SCORE_WEIGHTS = {"support": 0.35, "wellbeing": 0.30, "finance": 0.15, "compliance": 0.20}
#: Groups the breakdown is cut by: (axis id, label).
GROUP_AXES = (("age_band", "年龄段"), ("gender", "性别"), ("hukou", "户籍"))


def normalise_weights(weights: Any) -> dict[str, float]:
    if weights is None:
        return SCORE_WEIGHTS.copy()
    if not isinstance(weights, dict) or weights.keys() != SCORE_WEIGHTS.keys():
        raise ValueError("请填写支持度、生活、钱包和遵从四项权重")
    if any(type(x) not in (float, int) or not 0 <= x < math.inf for x in weights.values()):
        raise ValueError("各项权重须为非负有限数值")
    try:
        total = math.fsum(weights.values())
    except OverflowError as exc:
        raise ValueError("权重合计过大") from exc
    if total <= 0:
        raise ValueError("至少一项权重须大于零")
    return {key: weights[key] / total for key in SCORE_WEIGHTS}


def _mean(values: list[float]) -> float:
    return round(statistics.mean(values), 2) if values else 0.0


def group_of(person: dict[str, Any], axis: str) -> str:
    from gaworld.group.cohort import COHORT_AXES

    return str(COHORT_AXES[axis](person))


def composite_score(
    support: float,
    wellbeing: float,
    finance: float,
    compliance: float,
    weights: dict[str, float] | None = None,
) -> float:
    """0..100 from the four means and the run's normalized weights."""
    parts = {
        "support": (support + 2) / 4,
        "wellbeing": (wellbeing + 5) / 10,
        "finance": (finance + 5) / 10,
        "compliance": compliance / 100,
    }
    weights = weights if weights is not None else SCORE_WEIGHTS
    return round(100 * sum(weights[k] * v for k, v in parts.items()), 1)


def metrics(reactions: list[dict[str, Any]], weights: dict[str, float] | None = None) -> dict[str, Any]:
    valid = [r for r in reactions if r.get("ok")]
    n = len(valid)
    if not n:
        return {"n": 0, "failed": len(reactions), "score": 0.0}
    means = {key: statistics.mean(r[key] for r in valid) for key in SCORE_WEIGHTS}
    return {
        "n": n,
        "failed": len(reactions) - n,
        "support_rate": round(sum(1 for r in valid if r["support"] > 0) / n, 3),
        "oppose_rate": round(sum(1 for r in valid if r["support"] < 0) / n, 3),
        "hurt_rate": round(sum(1 for r in valid if r["wellbeing"] < 0) / n, 3),
        **{f"mean_{key}": round(value, 2) for key, value in means.items()},
        "score": composite_score(**means, weights=weights),
    }


def breakdown(reactions: list[dict[str, Any]], people: dict[int, dict[str, Any]]) -> dict[str, Any]:
    """Per axis, per group: size, mean support, mean wellbeing; plus the
    widest wellbeing gap between two groups of at least two people."""
    out: dict[str, Any] = {}
    widest: dict[str, Any] = {"gap": 0.0, "axis": "", "low": "", "high": ""}
    for axis, _label in GROUP_AXES:
        groups: dict[str, list[dict[str, Any]]] = {}
        for reaction in reactions:
            if not reaction.get("ok"):
                continue
            person = people.get(int(reaction["agent_id"]))
            if person is None:
                continue
            groups.setdefault(group_of(person, axis), []).append(reaction)
        rows = {
            name: {
                "n": len(members),
                "mean_support": _mean([r["support"] for r in members]),
                "mean_wellbeing": _mean([r["wellbeing"] for r in members]),
            }
            for name, members in sorted(groups.items())
        }
        out[axis] = rows
        sized = {k: v for k, v in rows.items() if v["n"] >= 2}
        if len(sized) >= 2:
            low = min(sized, key=lambda k: sized[k]["mean_wellbeing"])
            high = max(sized, key=lambda k: sized[k]["mean_wellbeing"])
            gap = round(sized[high]["mean_wellbeing"] - sized[low]["mean_wellbeing"], 2)
            if gap > widest["gap"]:
                widest = {"gap": gap, "axis": axis, "low": low, "high": high}
    out["widest_gap"] = widest
    return out


def best_version(metric_by_key: dict[str, dict[str, Any]]) -> str:
    """Highest composite score; ties go to the earlier version (A before B before R)."""
    scored = [(k, m.get("score", 0.0)) for k, m in metric_by_key.items() if m.get("n")]
    if not scored:
        return ""
    top = max(score for _, score in scored)
    return next(k for k, score in scored if score == top)


def _delta(
    before: list[dict[str, Any]], after: list[dict[str, Any]], score_difference: float
) -> dict[str, Any]:
    pairs = list(zip(before, after, strict=True))
    changes = [b["wellbeing"] - a["wellbeing"] for a, b in pairs]
    return {
        "score": round(score_difference, 1),
        "support_rate": round(statistics.mean((b["support"] > 0) - (a["support"] > 0) for a, b in pairs), 3),
        "hurt_rate": round(statistics.mean((b["wellbeing"] < 0) - (a["wellbeing"] < 0) for a, b in pairs), 3),
        **{f"mean_{k}": _mean([b[k] - a[k] for a, b in pairs]) for k in SCORE_WEIGHTS},
        "improved": sum(change > 0 for change in changes),
        "worsened": sum(change < 0 for change in changes),
        "unchanged": changes.count(0),
    }


def compare(run: dict[str, Any]) -> dict[str, Any]:
    """Rank only complete matched samples, applying the cap before rounding rates."""
    people = {int(p["agent_id"]): p for p in run["residents"]}
    by_version = {
        p["key"]: {int(r["agent_id"]): r for r in run["reactions"].get(p["key"], []) if r.get("ok")}
        for p in run["policies"]
    }
    common = sorted(set(people).intersection(*by_version.values()))
    paired = {k: [answers[i] for i in common] for k, answers in by_version.items()}
    summaries = {k: metrics(rows, run["weights"]) for k, rows in paired.items()}
    cap = run.get("max_hurt_rate")
    ineligible = [
        k
        for k, rows in paired.items()
        if cap is not None and rows and sum(r["wellbeing"] < 0 for r in rows) / len(rows) > cap
    ]
    if len(common) < MIN_SAMPLE or "A" not in paired:
        status = "insufficient"
    elif len(paired) < 2:
        status = "single"
    elif len(ineligible) == len(paired):
        status = "over_limit"
    else:
        status = "ranked"
    deltas = {
        k: _delta(paired["A"], rows, summaries[k]["score"] - summaries["A"]["score"])
        for k, rows in paired.items()
        if k != "A" and rows and "A" in paired
    }
    eligible = {k: m for k, m in summaries.items() if k not in ineligible}
    return {
        "n": len(common),
        "excluded": len(people) - len(common),
        "metrics": summaries,
        "groups": {k: breakdown(rows, people) for k, rows in paired.items()},
        "deltas": deltas,
        "ineligible": ineligible,
        "status": status,
        "best": best_version(eligible) if status == "ranked" else "",
    }
