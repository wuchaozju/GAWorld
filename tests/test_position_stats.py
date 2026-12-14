"""Contrasts for the social position experiment use residents and swap pairs, respectively."""

import json

import pytest

from gaworld.creativity.position_stats import METRICS, summarize


def sample():
    scores = [1, 1, 1, 0, 0, 0, 0.5, 0.7, 0.2, 0.3]
    rows = [
        dict(
            agent_id=i + 1,
            world="original",
            pair=i % 3 if i < 6 else None,
            degree=degree,
            elective=2,
            age=21 + i * 2,
            female=i % 2,
            employed=int(i % 3 == 0),
            **dict.fromkeys(METRICS, scores[i]),
        )
        for i, degree in enumerate([3, 5, 6, 15, 17, 19, 9, 10, 13, 14])
    ]
    for i in range(6):
        peer = rows[(i + 3) % 6]
        rows.append(
            {
                **rows[i],
                "world": "swap",
                "degree": peer["degree"],
                **dict.fromkeys(METRICS, scores[(i + 3) % 6]),
            }
        )
    return rows


def test_residents_and_pairs_have_distinct_sampling_units():
    rows = sample()
    result = summarize(rows, 7)
    assert result == summarize(rows[::-1], 7)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["n"] == {"original": 10, "low": 3, "middle": 4, "high": 3, "swapped": 6, "pairs": 3}
    observed = result["original"]["creativity"]
    assert observed["low"] == 1 and observed["high"] == 0
    assert observed["middle"] == pytest.approx(0.425)
    assert observed["p"] == pytest.approx(2 / 20)
    assert observed["spearman_degree"] < -0.9
    assert observed["spearman_elective"] is None
    effect = result["swap"]["creativity"]
    assert effect["wins"] == 6 and effect["ties"] == effect["losses"] == 0
    assert effect["diff"] == 1 and effect["ci95"] == [1, 1]
    assert effect["p"] == 2 / 8  # three independently flipped pairs, not six people
    assert result["agreement"]["pearson"] == pytest.approx(1)
    assert result["agreement"]["mae"] == 0
    # Independent reference: OLS with HC3 covariance and t interval on 5 residual df.
    adjusted = result["adjusted"]
    assert adjusted["coefficient"] == pytest.approx(-0.08330169)
    assert adjusted["se_hc3"] == pytest.approx(0.01026971)
    assert adjusted["ci95"] == pytest.approx([-0.10970083, -0.05690255])


def test_unpaired_resident_only_in_original_and_seeded_large_sample():
    rows = []
    for offset in range(5):
        for row in sample():
            row["agent_id"] += offset * 10
            if row["pair"] is not None:
                row["pair"] += offset * 3
            rows.append(row)
    rows.append({**rows[0], "agent_id": 51, "pair": None, "degree": 8, "creativity": 0})
    results = summarize(rows, 42)
    assert results == summarize(rows[::-1], 42)
    assert results["original"]["creativity"]["low"] == 15 / 16
    assert results["swap"]["creativity"]["low"] == 1
    assert 0 < results["original"]["creativity"]["p"] < 0.01
    assert 0 < results["swap"]["creativity"]["p"] < 0.01


def test_within_pair_cancellation_and_constants():
    rows = sample()
    for row in rows:
        row.update(creativity=0.5, judge1=1, judge2=0, box=int(row["world"] == "swap"))
    results = summarize(rows, 9)
    effect = results["swap"]["box"]
    assert effect["ci95"] == [0, 0] and effect["p"] == 1
    assert effect["wins"] == effect["losses"] == 3
    assert results["swap"]["creativity"]["ties"] == 6
    assert results["agreement"] == {"n": 16, "mae": 1, "pearson": None, "spearman": None}
    assert results["original"]["creativity"]["spearman_degree"] is None
    assert results["adjusted"]["coefficient"] == 0
    for row in rows:
        row["age"] = 20 + rows[row["agent_id"] - 1]["degree"]
    assert summarize(rows, 9)["adjusted"]["coefficient"] is None


@pytest.mark.parametrize(
    "change",
    [
        lambda rows: rows.pop(),
        lambda rows: rows.append(rows[0]),
        lambda rows: rows[-1].update(pair=0),
        lambda rows: rows[-1].update(age=50),
        lambda rows: rows[-1].update(degree=8),
        lambda rows: rows[6].update(pair=1),
        lambda rows: (rows[6].update(degree=8), rows[7].update(degree=15)),
        lambda rows: rows[2].pop("creativity"),
        lambda rows: rows[1].update(judge2=float("nan")),
        lambda rows: rows[1].update(cabinet_both=4),
        lambda rows: rows[-1].update(world="unknown"),
    ],
)
def test_bad_rows_fail_before_scoring(change):
    rows = sample()
    change(rows)
    with pytest.raises(ValueError):
        summarize(rows, 11)
