"""Low minus high contact contrasts for original and exchanged network positions.

Original residents are resampled independently for descriptive comparisons.
In the crossover each pair contributes one mean of two within-person changes.
Only creativity is primary. All reported p-values are two-sided and unadjusted.
"""

from __future__ import annotations

import math
from itertools import combinations
from typing import Any

import numpy as np
from scipy.stats import rankdata, t

from gaworld.parallel.causal import BOOTSTRAP_SAMPLES, PERMUTATIONS, bootstrap_ci, sign_flip_p

LOW_MAX, HIGH_MIN = 8, 15
METRICS = (
    "creativity",
    "originality",
    "usefulness",
    "box",
    "event",
    "cabinet_valid",
    "cabinet_useful",
    "cabinet_novel",
    "cabinet_both",
    "cabinet_both_1042",
    "judge1",
    "judge2",
)
Row = dict[str, Any]


def _validate(rows: list[Row]) -> tuple[list[Row], list[tuple[Row, Row]]]:
    original: dict[int, Row] = {}
    swapped: dict[int, Row] = {}
    groups: dict[int, list[int]] = {}
    fixed = ("elective", "age", "female", "employed")
    for row in rows:
        if not isinstance(row, dict) or row.get("world") not in ("original", "swap") or "pair" not in row:
            raise ValueError("Each row needs world and pair")
        if any(type(row.get(k)) is not int for k in ("agent_id", "degree", *fixed)):
            raise ValueError("Missing or invalid resident attributes")
        if (
            min(row["degree"], row["elective"]) < 0
            or row["age"] < 18
            or any(row[k] not in (0, 1) for k in ("female", "employed"))
        ):
            raise ValueError("Out-of-range resident attributes")
        if any(
            type(row.get(k)) not in (int, float) or not 0 <= row[k] <= (3 if k.startswith("cabinet_") else 4)
            for k in METRICS
        ):
            raise ValueError("Missing or invalid outcome")
        agent, pair = row["agent_id"], row["pair"]
        index = original if row["world"] == "original" else swapped
        if agent in index or (pair is not None and type(pair) is not int):
            raise ValueError("Duplicate resident or invalid pair id")
        index[agent] = row
        if index is original and pair is not None:
            groups.setdefault(pair, []).append(agent)
    expected = min(
        sum(row["degree"] <= LOW_MAX for row in original.values()),
        sum(row["degree"] >= HIGH_MIN for row in original.values()),
    )
    if (
        not groups
        or len(groups) != expected
        or set(swapped) != {i for i, row in original.items() if row["pair"] is not None}
    ):
        raise ValueError("The swap world must contain exactly the paired original residents")
    contrasts = []
    for pair, ids in sorted(groups.items()):
        if len(ids) != 2:
            raise ValueError("Each exchange requires two residents")
        low, high = sorted(ids, key=lambda i: original[i]["degree"])
        if original[low]["degree"] > LOW_MAX or original[high]["degree"] < HIGH_MIN:
            raise ValueError("Each pair must exchange a low and a high position")
        for agent, peer in ((low, high), (high, low)):
            before, after = original[agent], swapped[agent]
            if after["pair"] != pair or after["degree"] != original[peer]["degree"]:
                raise ValueError("Positions were not exchanged within the assigned pair")
            if any(before[k] != after[k] for k in fixed):
                raise ValueError("Resident characteristics changed across worlds")
            contrasts.append((before, after) if agent == low else (after, before))
    return [original[i] for i in sorted(original)], contrasts


def _correlation(x: np.ndarray, y: np.ndarray, *, ranks: bool = True) -> float | None:
    if not np.ptp(x) or not np.ptp(y):
        return None
    if ranks:
        x, y = rankdata(x), rankdata(y)
    return float(np.corrcoef(x, y)[0, 1])


def _adjusted(rows: list[Row]) -> Row:
    """OLS for one more contact, with HC3 standard error and a residual-df t interval."""
    x = np.array([[r["degree"], 1, r["age"], r["female"], r["employed"]] for r in rows], float)
    y = np.array([r["creativity"] for r in rows], float)
    result: Row = {"coefficient": None, "se_hc3": None, "ci95": [None, None]}
    rank = np.linalg.matrix_rank(x)
    if rank == np.linalg.matrix_rank(x[:, 1:]):
        return result
    inverse = np.linalg.pinv(x)
    beta = inverse @ (y - y.mean())
    result["coefficient"] = float(beta[0])
    leverage = (x * inverse.T).sum(axis=1)
    if np.any(leverage >= 1 - 1e-12):
        return result
    residual = y - y.mean() - x @ beta
    se = np.linalg.norm(inverse[0] * residual / (1 - leverage))
    margin = t.ppf(0.975, len(y) - rank) * se
    result.update(se_hc3=float(se), ci95=[float(beta[0] - margin), float(beta[0] + margin)])
    return result


def _independent(low: np.ndarray, high: np.ndarray, rng: np.random.Generator) -> Row:
    def means(values: np.ndarray) -> np.ndarray:
        return rng.choice(values, size=(BOOTSTRAP_SAMPLES, len(values))).mean(axis=1)

    diff = low.mean() - high.mean()
    ci = np.percentile(means(low) - means(high), [2.5, 97.5])
    pooled = np.concatenate((low, high))
    n, k = len(pooled), len(low)
    correction = int(math.comb(n, k) > PERMUTATIONS)
    if correction:
        splits = rng.permuted(np.broadcast_to(np.arange(n), (PERMUTATIONS, n)), axis=1)[:, :k]
    else:
        splits = np.array(list(combinations(range(n), k)))
    sums = pooled[splits].sum(axis=1)
    null = sums / k - (pooled.sum() - sums) / (n - k)
    hits = int(np.count_nonzero(np.abs(null) >= abs(diff) - 1e-12))
    return {
        "low": float(low.mean()),
        "high": float(high.mean()),
        "diff": float(diff),
        "ci95": ci.tolist(),
        "p": (hits + correction) / (len(null) + correction),
    }


def _exchange(values: np.ndarray, rng: np.random.Generator) -> Row:
    low, high = values.T
    changes = low - high
    changes[np.abs(changes) < 1e-12] = 0
    pair_means = changes.reshape(-1, 2).mean(axis=1)
    lower, upper, _ = bootstrap_ci(pair_means, rng)
    return {
        "low": float(low.mean()),
        "high": float(high.mean()),
        "diff": float(pair_means.mean()),
        "ci95": [lower, upper],
        "p": sign_flip_p(pair_means, rng),
        "wins": int((changes > 0).sum()),
        "ties": int((changes == 0).sum()),
        "losses": int((changes < 0).sum()),
    }


def summarize(rows: list[Row], seed: int) -> Row:
    """Summarize complete exchanges and the original cohort. Undefined estimates are null."""
    original, contrasts = _validate(rows)
    degree = np.array([r["degree"] for r in original])
    elective = np.array([r["elective"] for r in original])
    low, high = degree <= LOW_MAX, degree >= HIGH_MIN
    middle = ~(low | high)
    observed, exchange = {}, {}
    for metric in METRICS:
        values = np.array([r[metric] for r in original], float)
        paired = np.array([[a[metric], b[metric]] for a, b in contrasts], float)
        # Repeat the same sample draws for each outcome, independent of metric order.
        observed[metric] = {
            **_independent(values[low], values[high], np.random.default_rng(seed)),
            "middle": float(values[middle].mean()) if middle.any() else None,
            "spearman_degree": _correlation(degree, values),
            "spearman_elective": _correlation(elective, values),
        }
        exchange[metric] = _exchange(paired, np.random.default_rng(seed))
    first, second = np.array(sorted((r["judge1"], r["judge2"]) for r in rows), float).T
    return {
        "primary": "creativity",
        "n": {
            "original": len(original),
            "low": int(low.sum()),
            "middle": int(middle.sum()),
            "high": int(high.sum()),
            "swapped": len(contrasts),
            "pairs": len(contrasts) // 2,
        },
        "original": observed,
        "swap": exchange,
        "adjusted": _adjusted(original),
        "agreement": {
            "n": len(rows),
            "pearson": _correlation(first, second, ranks=False),
            "spearman": _correlation(first, second),
            "mae": float(np.abs(first - second).mean()),
        },
    }
