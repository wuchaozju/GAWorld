"""The paired difference between the shocked world and the quiet one.

The observation window starts **after** the step the event landed on: in
fast-forward the state row for a step is written before that step's life
events are applied, so the event's effect first shows up one step later.

The statistics are the ones the parallel-worlds module already ships —
bootstrap CI over residents, an exact sign-flip p and a BH q — so a
forecast's numbers mean the same thing as a counterfactual's.

One case needs a word: a cohort whose residents all moved by the same
amount gives the bootstrap nothing to resample, and the interval comes back
zero-width. That is the honest reading of such a cohort, and the report
says so rather than widening it into a certainty the cohort cannot support.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from gaworld.parallel.analysis import read_state_series
from gaworld.parallel.causal import bh_qvalues, bootstrap_ci, sign_flip_p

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
        deltas = _row_means(shock_rows[:, start:steps]) - _row_means(base_rows[:, start:steps])
        valid = ~np.isnan(deltas)
        if not valid.any():
            continue
        values = deltas[valid]
        rng = np.random.default_rng(RNG_SEED)
        low, high, stderr = bootstrap_ci(values, rng)
        p = sign_flip_p(values, np.random.default_rng(RNG_SEED + 1))
        rows.append(
            {
                "metric": metric,
                "n": int(values.size),
                "mean": float(np.mean(values)),
                "median": float(np.median(values)),
                "ci_low": float(low),
                "ci_high": float(high),
                "stderr": float(stderr),
                "p": float(p),
                "per_agent": {
                    agent: float(value)
                    for agent, value in zip(common, deltas, strict=True)
                    if not np.isnan(value)
                },
            }
        )

    for row, q in zip(rows, bh_qvalues([item["p"] for item in rows]), strict=True):
        row["q"] = float(q)
    return rows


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


__all__ = ["CORE_METRICS", "NEED_METRICS", "appraised_effects", "paired_effects"]
