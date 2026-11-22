"""The paired difference between the shocked world and the quiet one.

The observation window starts **after** the step the event landed on: in
fast-forward the state row for a step is written before that step's life
events are applied, so the event's effect first shows up one step later.

Three numbers come out of one comparison, and all three are needed:

* the **effect** — how far the shocked world moved relative to the quiet
  one after the event;
* the **pre-event gap** — how far the two worlds already differed *before*
  it. The city writes its own day with the model, and the model does not
  write it the same way twice, so this gap is usually not zero. When it is
  not, the effect above is not the event's doing alone;
* the **DiD** — the effect minus that gap, which is the better estimate
  when the two worlds started apart.

The statistics are the ones the parallel-worlds module already ships —
bootstrap CI over residents, an exact sign-flip p and a BH q — and so are
the balance rule and the verdict words, so a forecast's numbers mean the
same thing as a counterfactual's.

One case needs a word: a cohort whose residents all moved by the same
amount gives the bootstrap nothing to resample, and the interval comes back
zero-width. That is the honest reading of such a cohort, and the report
says so rather than widening it into a certainty the cohort cannot support.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from gaworld.parallel.analysis import metric_label, read_state_series
from gaworld.parallel.causal import (
    ALPHA,
    BALANCE_TOLERANCE,
    MIN_RESIDENTS,
    bh_qvalues,
    bootstrap_ci,
    sign_flip_p,
    t_interval,
)

#: The nine core states.
CORE_METRICS = (
    "emotion",
    "stress",
    "econ_security",
    "city_identity",
    "policy_sensitivity",
    "platform_dependence",
    "risk_preference",
    "voice_propensity",
    "mobility_intent",
)

#: The six physiological needs.
NEED_METRICS = (
    "energy",
    "hunger",
    "fatigue_debt",
    "self_control",
    "social_need",
    "time_pressure",
)

#: The fixed seed of the resampling, so a re-read of the same artifacts
#: gives the same interval.
RNG_SEED = 20261120


def _row_means(values: np.ndarray) -> np.ndarray:
    """Per-row mean, with all-NaN rows left as NaN instead of a warning."""
    if values.size == 0:
        return np.full(values.shape[0], np.nan)
    with np.errstate(invalid="ignore"):
        means = np.nanmean(values, axis=1)
    empty = np.all(np.isnan(values), axis=1)
    means[empty] = np.nan
    return means


def _effect_verdict(row: dict[str, Any]) -> str:
    """Fixed rules, so a verdict can be re-derived from the row by hand.

    The same ladder the parallel-worlds module climbs, minus the placebo
    noise floor — a forecast runs no placebo world, so there is no floor
    to compare against, and saying so is better than inventing one.
    """
    if row.get("mean") is None or row["n"] < MIN_RESIDENTS:
        return "insufficient"
    excludes_zero = row["ci_low"] > 0 or row["ci_high"] < 0
    if row.get("q", 1.0) < ALPHA and excludes_zero:
        if row.get("balanced") is False:
            return "unbalanced"
        return "robust"
    if row["p"] < ALPHA or excludes_zero:
        return "suggestive"
    return "null"


def paired_effects(
    baseline_csv: str,
    shock_csv: str,
    *,
    event_step: int,
    metrics: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """The per-resident difference between two worlds, metric by metric."""
    base = read_state_series(baseline_csv, panel=True)
    shock = read_state_series(shock_csv, panel=True)
    base_panel = base.get("panel") or {}
    shock_panel = shock.get("panel") or {}
    base_values = base_panel.get("values") or {}
    shock_values = shock_panel.get("values") or {}
    base_agents = list(base_panel.get("agents") or [])
    shock_agents = list(shock_panel.get("agents") or [])

    rows: list[dict[str, Any]] = []
    for metric in metrics or (CORE_METRICS + NEED_METRICS):
        base_grid = base_values.get(metric)
        shock_grid = shock_values.get(metric)
        if base_grid is None or shock_grid is None:
            continue
        common = [agent for agent in base_agents if agent in set(shock_agents)]
        if not common:
            continue
        base_index = {agent: position for position, agent in enumerate(base_agents)}
        shock_index = {agent: position for position, agent in enumerate(shock_agents)}
        base_rows = base_grid[np.array([base_index[agent] for agent in common], dtype=int)]
        shock_rows = shock_grid[np.array([shock_index[agent] for agent in common], dtype=int)]

        start = int(event_step) + 1
        steps = min(base_rows.shape[1], shock_rows.shape[1])
        if start >= steps:
            continue
        post = _row_means(shock_rows[:, start:steps]) - _row_means(base_rows[:, start:steps])
        # The gap the two worlds already had before the event. The row for
        # the event's own step is still written before that step's life
        # events are applied, so it belongs to the before-window.
        pre_stop = min(int(event_step) + 1, steps)
        pre = _row_means(shock_rows[:, :pre_stop] - base_rows[:, :pre_stop])

        valid = ~np.isnan(post)
        if not valid.any():
            continue
        values = post[valid]
        both = valid & ~np.isnan(pre)
        did_values = (post[both] - pre[both]) if both.any() else np.array([])
        rng = np.random.default_rng(RNG_SEED)
        low, high, stderr = bootstrap_ci(values, rng)
        p = sign_flip_p(values, np.random.default_rng(RNG_SEED + 1))
        mean = float(np.mean(values))
        pre_gap = float(np.mean(pre[~np.isnan(pre)])) if (~np.isnan(pre)).any() else None
        row = {
            "metric": metric,
            "n": int(values.size),
            "mean": mean,
            "median": float(np.median(values)),
            "ci_low": float(low),
            "ci_high": float(high),
            "stderr": float(stderr),
            "p": float(p),
            "pre_gap": pre_gap,
            "did": float(np.mean(did_values)) if did_values.size else None,
            "balanced": (
                None if pre_gap is None else bool(abs(pre_gap) <= max(BALANCE_TOLERANCE, 0.25 * abs(mean)))
            ),
            "per_agent": {
                agent: float(value) for agent, value in zip(common, post, strict=True) if not np.isnan(value)
            },
        }
        rows.append(row)

    for row, q in zip(rows, bh_qvalues([item["p"] for item in rows]), strict=True):
        row["q"] = float(q)
    for row in rows:
        row["verdict"] = _effect_verdict(row)
    return rows


def pool_effects(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per metric, pooled over the seeds.

    A seed is one draw of the whole simulation, so the unit of replication
    is the seed-level effect and not the resident: the interval is a
    t-interval over the seeds, the same pooling the counterfactual module
    does. Pooling the residents across the seeds instead would pretend
    three worlds were three dozen residents.

    The balance flag is carried over conservatively: one unbalanced seed
    makes the pooled row unbalanced.
    """
    by_metric: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_metric.setdefault(str(row.get("metric") or ""), []).append(row)

    def _mean_of(per_seed: list[dict[str, Any]], key: str) -> float | None:
        values = [float(row[key]) for row in per_seed if row.get(key) is not None]
        return float(np.mean(values)) if values else None

    out: list[dict[str, Any]] = []
    for metric, per_seed in by_metric.items():
        means = [float(row["mean"]) for row in per_seed if row.get("mean") is not None]
        if not means:
            continue
        n = len(means)
        mean = float(np.mean(means))
        interval = t_interval(means)
        half = (interval[1] - mean) if interval is not None else None
        sign = 1.0 if mean > 0 else -1.0 if mean < 0 else 0.0
        agree = sum(1 for value in means if value * sign > 0)
        if n < 2:
            verdict = "single"
        elif agree == n and half is not None and abs(mean) > half:
            verdict = "replicated"
        elif agree == n:
            verdict = "consistent"
        else:
            verdict = "mixed"

        out.append(
            {
                "metric": metric,
                # The dashboard shows the label the other surfaces use, so a
                # metric is not "emotion" on one page and 情绪 on the next.
                "metric_label": metric_label(metric),
                "seeds": n,
                "n": int(per_seed[0].get("n") or 0),
                "mean": mean,
                "median": float(np.median(means)),
                "ci_low": (mean - half) if half is not None else None,
                "ci_high": (mean + half) if half is not None else None,
                "p": _mean_of(per_seed, "p"),
                "q": _mean_of(per_seed, "q"),
                "pre_gap": _mean_of(per_seed, "pre_gap"),
                "did": _mean_of(per_seed, "did"),
                "balanced": all(row.get("balanced") is not False for row in per_seed),
                "verdict": verdict,
                "per_seed": [
                    {
                        "seed": row.get("seed"),
                        "mean": row.get("mean"),
                        "ci_low": row.get("ci_low"),
                        "ci_high": row.get("ci_high"),
                        "did": row.get("did"),
                        "pre_gap": row.get("pre_gap"),
                        "balanced": row.get("balanced"),
                    }
                    for row in per_seed
                ],
            }
        )
    return out


def appraised_effects(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What each resident said the event did to them.

    Read from the impact plugin's own records, so the numbers are the ones
    the simulation produced rather than a re-reading of them.
    """
    out: list[dict[str, Any]] = []
    for row in rows:
        agent = str(row.get("agent_id") or "")
        out.append(
            {
                "agent_id": agent,
                "agent_name": str(row.get("agent_name") or ""),
                "objective_severity": row.get("objective_severity"),
                "perceived_severity": row.get("perceived_severity"),
                "primary_concern": str(row.get("primary_concern") or ""),
                "coping_style": str(row.get("coping_style") or ""),
                "resilience": row.get("resilience"),
                "duration_days": row.get("duration_days"),
                "thought": str(row.get("thought") or ""),
            }
        )
    return out


__all__ = [
    "CORE_METRICS",
    "NEED_METRICS",
    "appraised_effects",
    "paired_effects",
    "pool_effects",
]
