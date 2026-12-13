"""Within-resident contrasts for exposure and follow-up, with four primary Holm tests."""

from __future__ import annotations

import numpy as np
from scipy.stats import rankdata

from gaworld.creativity.experience_history import ARMS, WAVES, Row
from gaworld.parallel.causal import bootstrap_ci, sign_flip_p

METRICS = ("creativity", "originality", "usefulness", "box", "event", "judge1", "judge2", "cabinet_both")
CONTROL, *TREATMENTS = ARMS


def _panel(rows: list[Row]) -> np.ndarray:
    """One record per (month, arm, resident), ordered identically across conditions."""
    cells: dict[tuple[int, str, int], list[float]] = {}
    for row in rows:
        if not isinstance(row, dict) or type(row.get("agent_id")) is not int:
            raise ValueError("Expected a resident with an integer agent_id")
        if type(row.get("month")) is not int or row["month"] not in WAVES or row.get("arm") not in ARMS:
            raise ValueError("Unknown month or condition")
        key = row["month"], row["arm"], row["agent_id"]
        if key in cells:
            raise ValueError(f"Duplicate observation {key}")
        for k in METRICS:
            if type(row.get(k)) not in (int, float) or not 0 <= row[k] <= (3 if k == "cabinet_both" else 4):
                raise ValueError(f"Missing or invalid {k} for {key}")
        cells[key] = [row[k] for k in METRICS]
    ids = sorted({key[2] for key in cells})
    if not ids or len(cells) != len(ids) * len(WAVES) * len(ARMS):
        raise ValueError("Every resident needs all conditions at both assessments")
    return np.array([[[cells[m, a, i] for i in ids] for a in ARMS] for m in WAVES], dtype=float)


def _contrast(scores: np.ndarray, control: np.ndarray, seed: int) -> Row:
    differences = scores - control
    differences[np.abs(differences) < 1e-12] = 0
    # Keep the same resident draws across metrics, arms and time points.
    rng = np.random.default_rng(seed)
    lo, hi, _ = bootstrap_ci(differences, rng)
    return {
        "mean": float(scores.mean()),
        "control": float(control.mean()),
        "diff": float(differences.mean()),
        "ci95": [lo, hi],
        "p": sign_flip_p(differences, rng),
        "wins": int((differences > 0).sum()),
        "ties": int((differences == 0).sum()),
        "losses": int((differences < 0).sum()),
    }


def _effects(values: np.ndarray, seed: int) -> Row:
    return {
        arm: {
            k: _contrast(group, baseline, seed)
            for k, group, baseline in zip(METRICS, x.T, values[0].T, strict=True)
        }
        for arm, x in zip(TREATMENTS, values[1:], strict=True)
    }


def _agreement(panel: np.ndarray) -> Row:
    # Descriptive only. Here n counts rated responses, not independent residents.
    a = panel[..., METRICS.index("judge1")].ravel()
    b = panel[..., METRICS.index("judge2")].ravel()
    variable = bool(np.ptp(a) and np.ptp(b))
    return {
        "n": len(a),
        "pearson": float(np.corrcoef(a, b)[0, 1]) if variable else None,
        "spearman": float(np.corrcoef(rankdata(a), rankdata(b))[0, 1]) if variable else None,
        "mae": float(np.abs(a - b).mean()),
    }


def summarize(rows: list[Row], seed: int) -> Row:
    """Contrast each condition with control. Change contrasts use follow-up minus exposure."""
    panel = _panel(rows)
    months = {str(m): _effects(v, seed) for m, v in zip(WAVES, panel, strict=True)}
    tests = [item["creativity"] for item in months[str(WAVES[0])].values()]
    adjusted = 0.0
    for index, test in enumerate(sorted(tests, key=lambda t: t["p"])):
        adjusted = min(1.0, max(adjusted, (len(tests) - index) * test["p"]))
        test["p_holm"] = adjusted
    return {
        "n": panel.shape[2],
        "primary": {"month": WAVES[0], "metric": "creativity", "adjustment": "Holm"},
        "months": months,
        "change": _effects(panel[1] - panel[0], seed),
        "agreement": _agreement(panel),
    }
