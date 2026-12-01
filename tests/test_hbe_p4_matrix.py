import json

import pytest

from gaworld.human_behavior.contracts import HBEError
from gaworld.human_behavior.p4_matrix import experiment
from gaworld.human_behavior.p4_matrix_metrics import activity_summary, paired_interval


def test_daily_denominators_and_seed_pairs():
    days = [
        {"person": "a", "house": "h1", "stratum": "x", "day": 0, "weight": 3, "minutes": {"sleep": 400}},
        {"person": "b", "house": "h2", "stratum": "y", "day": 0, "weight": 1, "minutes": {"meal": 10}},
    ]
    cell = activity_summary(days)["sleep"]
    assert cell["mean_min_all_days"] == 300
    assert cell["mean_min_participant_days"] == 400
    assert cell["participation_rate"] == 0.75
    assert activity_summary(days)["care"]["mean_min_participant_days"] is None
    assert paired_interval([3]) is None
    assert paired_interval([3, 3, 3, 3, 3]) == [3, 3]


def test_duplicate_seeds_rejected_before_outputs(tmp_path):
    matrix = tmp_path / "matrix.json"
    matrix.write_text(
        json.dumps({"schema_version": 1, "agents": 4, "days": 1, "seeds": [3, 3], "dataset": "d", "fit": "f"})
    )
    with pytest.raises(HBEError, match="seeds"):
        experiment(matrix, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_frozen_fit_and_real_hbe_arms(tmp_path, monkeypatch):
    from gaworld.human_behavior import p4_calibration, p4_data, p4_fixture, p4_matrix

    demo = tmp_path / "demo"
    p4_fixture.build(demo, 31)
    p4_data.prepare(demo / "registry.json", demo / "diary.csv", demo / "prepared")
    p4_calibration.calibrate(demo / "prepared", p4_fixture.SPLIT, demo / "search.json", demo / "fit")
    spec = json.loads((demo / "matrix.json").read_text())
    spec.update(agents=4, days=1, seeds=[3], arms=["S0", "A0", "B1", "B2", "B3", "B4"])
    (demo / "matrix.json").write_text(json.dumps(spec))
    output = demo / "results"
    original = p4_matrix.read_split

    def checked(directory, name, *, expected_manifest):
        assert name == "test"
        assert (output / "evaluation_gate.json").is_file()
        assert (output / "seeds/3/B4/manifest.json").is_file()
        return original(directory, name, expected_manifest=expected_manifest)

    monkeypatch.setattr(p4_matrix, "read_split", checked)
    report = experiment(demo / "matrix.json", output)
    assert report["valid"]
    assert report["legacy"]["status"] == "not_evaluated"
    assert set(report["arms"]) == set(spec["arms"])
    rows = {name: arm["runs"][0] for name, arm in report["arms"].items()}
    assert len({run["base_hash"] for run in rows.values()}) == 1
    assert rows["A0"]["fixture_hash"] != rows["B1"]["fixture_hash"]
    assert rows["B1"]["fixture_hash"] == rows["B4"]["fixture_hash"]
    assert rows["B4"]["routing"]["decisions"] > rows["B2"]["routing"]["decisions"]
    assert rows["B3"]["grant_claims"] >= 1
    assert rows["A0"]["hard_violations"] == 0
    assert rows["S0"]["hard_violations"] is None
    assert report["arms"]["B1"]["comparisons"]["sleep"]["difference_mean_min_all_days"] is not None
    assert report["test_reference"]["privacy_min_households"] == 3
    assert json.loads((output / "comparison.json").read_text()) == report


def test_restrict_public_matrix_before_fit(tmp_path, monkeypatch):
    from gaworld.human_behavior import p4_matrix

    matrix = tmp_path / "matrix.json"
    matrix.write_text(
        json.dumps({"schema_version": 1, "agents": 4, "days": 1, "seeds": [1], "dataset": "d", "fit": "f"})
    )
    monkeypatch.setattr(
        p4_matrix,
        "read_metadata",
        lambda _: {
            "synthetic": True,
            "redistribution_allowed": False,
            "contains_personal_data": False,
            "sensitivity": "public",
        },
    )
    with pytest.raises(HBEError, match="redistributable"):
        experiment(matrix, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_failed_arm_seals_holdout_and_identical_arm_uses_receipt(tmp_path, monkeypatch):
    from gaworld.human_behavior import p4_calibration, p4_data, p4_fixture, p4_matrix

    demo = tmp_path / "demo"
    p4_fixture.build(demo, 31)
    p4_data.prepare(demo / "registry.json", demo / "diary.csv", demo / "prepared")
    p4_calibration.calibrate(demo / "prepared", p4_fixture.SPLIT, demo / "search.json", demo / "fit")
    spec = json.loads((demo / "matrix.json").read_text())
    spec.update(agents=4, days=1, seeds=[3], arms=["B5", "B6-no-learning"])
    (demo / "matrix.json").write_text(json.dumps(spec))
    attempted = []

    def failure(name, *args):
        attempted.append(name)
        raise HBEError("INVARIANT_VIOLATION", "injected failure")

    monkeypatch.setattr(p4_matrix, "_run_arm", failure)
    monkeypatch.setattr(p4_matrix, "read_split", lambda *a, **k: pytest.fail("test opened after a failure"))
    result = experiment(demo / "matrix.json", demo / "result")
    assert not result["valid"]
    assert attempted == ["B5"]
    assert "injected failure" in result["arms"]["B5"]["runs"][0]["error"]
    assert result["arms"]["B6-no-learning"]["runs"][0]["reused_from"] == "B5"
    assert result["test_reference"]["status"] == "not_evaluated"


def test_duration_distance_and_censoring():
    from gaworld.human_behavior.p4_matrix_metrics import duration_comparison, observed_days

    reference = observed_days(
        [
            {
                "respondent_id": "a",
                "group_id": "connected",
                "household_id": "hh",
                "stratum": "x",
                "diary_date": "2020-01-01",
                "start_min": lo,
                "end_min": hi,
                "activity_code": code,
                "weight": 1.0,
            }
            for lo, hi, code in [(0, 360, "sleep"), (360, 380, "meal"), (380, 1440, "leisure")]
        ]
    )
    assert reference[0]["house"] == "connected"
    sim = [
        reference[0]
        | {
            "spans": [
                (0, 21600, "sleep", False),
                (21600, 23400, "meal", False),
                (23400, 86400, "leisure", True),
            ]
        }
    ]
    table = duration_comparison(sim, reference)
    assert table["meal"]["wasserstein_min"] == 10
    assert table["leisure"]["sim_right_censored"] == 1
    assert table["leisure"]["wasserstein_min"] is None
