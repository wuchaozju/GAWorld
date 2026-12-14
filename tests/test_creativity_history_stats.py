"""A resident, rather than a score, is the unit of the exposure-history analysis."""

from __future__ import annotations

import json
import random

import pytest

from gaworld.creativity.history_stats import METRICS, summarize


def sample(n=6):
    rows = []
    exposure = {"control": 0, "exclusion": 6, "lonely": 0, "scarcity": 4, "culture": 5}
    for i in range(n):
        for arm, affected in exposure.items():
            for month in (12, 18):
                baseline = i % 2 + int(month == 18)
                value = baseline + int(i < affected and month == 12)
                rows.append(
                    {
                        "agent_id": i + 1,
                        "arm": arm,
                        "month": month,
                        **dict.fromkeys(METRICS, value),
                    }
                )
    return rows


def test_paired_months_holm_and_change():
    rows = sample()
    result = summarize(rows, 42)
    assert result["n"] == 6
    assert result["agreement"]["n"] == len(rows)
    assert result["agreement"]["pearson"] == pytest.approx(1)
    assert result["agreement"]["spearman"] == pytest.approx(1)
    assert result["agreement"]["mae"] == 0
    exposed = result["months"]["12"]
    assert exposed["exclusion"]["creativity"] == {
        "mean": 1.5,
        "control": 0.5,
        "diff": 1.0,
        "ci95": [1.0, 1.0],
        "p": 2 / 64,
        "p_holm": 4 * 2 / 64,
        "wins": 6,
        "ties": 0,
        "losses": 0,
    }
    assert exposed["culture"]["creativity"]["p_holm"] == 3 * 2 / 32
    assert exposed["scarcity"]["creativity"]["p_holm"] == 2 * 2 / 16
    assert exposed["lonely"]["creativity"]["p_holm"] == 1
    assert "p_holm" not in exposed["culture"]["box"]
    later = result["months"]["18"]["exclusion"]["creativity"]
    assert later["diff"] == 0 and later["ties"] == 6 and later["p"] == 1
    assert "p_holm" not in later
    change = result["change"]["exclusion"]["creativity"]
    assert "p_holm" not in change
    assert change["mean"] == 0 and change["control"] == 1
    assert change["ci95"] == [-1, -1] and change["diff"] == -1
    assert change["losses"] == 6
    assert result["change"]["scarcity"]["event"]["ties"] == 2


def test_order_independent_replay_and_undefined_correlations():
    rows = sample(24)
    for row in rows:
        row.update(judge1=2, judge2=2.5)
    result = summarize(rows, 7313)
    random.Random(84).shuffle(rows)
    assert result == summarize(rows, 7313)
    assert result == json.loads(json.dumps(result, allow_nan=False))
    assert result["agreement"] == {"n": 240, "pearson": None, "spearman": None, "mae": 0.5}
    for effects in [*result["months"].values(), result["change"]]:
        for arm in effects.values():
            assert set(arm) == set(METRICS)
            for summary in arm.values():
                assert summary["wins"] + summary["losses"] + summary["ties"] == 24


def test_opposite_within_resident_effects_cancel():
    rows = sample(2)
    for row in rows:
        if row["arm"] == "culture" and row["month"] == 12:
            row["box"] = 2 - row["agent_id"]
    effect = summarize(rows, 8)["months"]["12"]["culture"]["box"]
    assert effect["mean"] == effect["control"] == 0.5
    assert effect["ci95"] == [-1.0, 1.0]
    assert effect["diff"] == 0 and effect["p"] == 1
    assert effect["wins"] == effect["losses"] == 1 and effect["ties"] == 0


def test_holm_ties_and_upper_bound():
    rows = sample()
    for row in rows:
        if row["month"] == 12 and row["agent_id"] <= 4:
            row["creativity"] = int(row["arm"] != "control")
        else:
            row["creativity"] = 0
    primary = summarize(rows, 42)["months"]["12"]
    for group in primary.values():
        assert group["creativity"]["p"] == 2 / 16
        assert group["creativity"]["p_holm"] == 0.5
    for group in summarize(sample(2), 42)["months"]["12"].values():
        assert group["creativity"]["p_holm"] == 1


@pytest.mark.parametrize(
    "mutate",
    [
        lambda rows: rows.clear(),
        lambda rows: rows.pop(),
        lambda rows: rows.append(rows[0]),
        lambda rows: rows[0].pop("originality"),
        lambda rows: rows[1].update(agent_id=True),
        lambda rows: rows[1].update(month=11),
        lambda rows: rows[1].update(month=18.0),
        lambda rows: rows[1].update(arm="unknown"),
        lambda rows: rows[1].update(creativity=float("nan")),
        lambda rows: rows[1].update(box=True),
        lambda rows: rows[1].update(usefulness=-0.25),
        lambda rows: rows[1].update(event=4.25),
        lambda rows: rows[1].update(cabinet_both=4),
    ],
)
def test_reject_incomplete_or_invalid_panel(mutate):
    rows = sample()
    mutate(rows)
    with pytest.raises(ValueError):
        summarize(rows, 42)
