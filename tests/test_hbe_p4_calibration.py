"""A fitted sleep prior can be selected without opening the held-out survey days."""

import json
from contextlib import nullcontext

import pytest

from gaworld.human_behavior.contracts import HBEError


def fake_survey(monkeypatch):
    from gaworld.human_behavior import p4_calibration as fit

    calls = []
    metadata = {
        "dataset_id": "synthetic",
        "version": "1",
        "kind": "diary",
        "split_id": "households-21",
        "synthetic": True,
        "redistribution_allowed": True,
        "contains_personal_data": False,
        "sensitivity": "public",
        "manifest_checksum": "e" * 64,
        "source_checksum": "a" * 64,
        "registry_checksum": "c" * 64,
        "normalization_version": "v1",
        "allowed_uses": ["calibration", "validation", "test"],
        "splits": {name: {"sha256": "b" * 64} for name in ("calibration", "validation", "test")},
    }

    def partition(directory, name, *, expected_manifest):
        assert expected_manifest == metadata["manifest_checksum"]
        calls.append(name)
        rows = []
        for i, (stratum, minutes, weight) in enumerate(
            [("day", 500, 1), ("day", 400, 3), ("night", 0, 1), ("night", 300, 2)]
        ):
            if name == "test" and i == 0:
                stratum = "new"
            for a, duration in (("sleep", minutes), ("leisure", 1440 - minutes)):
                if duration:
                    rows.append(
                        {
                            "respondent_id": f"p{i}",
                            "household_id": f"h{i}",
                            "diary_date": "2026-01-01",
                            "stratum": stratum,
                            "activity_code": a,
                            "duration_min": duration,
                            "weight": weight,
                        }
                    )
        return rows

    monkeypatch.setattr(fit, "managed_output", lambda *_: nullcontext())
    monkeypatch.setattr(fit, "read_metadata", lambda _: metadata)
    monkeypatch.setattr(fit, "read_split", partition)
    return fit, calls, metadata


def test_fit_selects_then_freezes_before_test(tmp_path, monkeypatch):
    fit, calls, _ = fake_survey(monkeypatch)
    cfg = tmp_path / "search.json"
    cfg.write_text(json.dumps({"seed": 21, "max_trials": 5, "shrinkage_bounds": [0, 8]}))

    def run(name):
        return fit.calibrate(tmp_path, "households-21", cfg, tmp_path / name)

    result = run("fitted")
    assert calls == ["calibration", "validation"]
    assert result["completed_trials"] == 5
    assert result["parameter_hash"] == run("repeat")["parameter_hash"]
    assert calls == ["calibration", "validation"] * 2
    params = fit.load_frozen(tmp_path, tmp_path / "fitted")
    assert fit.predict(params, "new") == pytest.approx((500 + 3 * 400 + 2 * 300) / 7)
    assert 0 < fit.predict(params, "night") < 300
    assert params["fit_dataset_ids"] == ["synthetic"]
    report = fit.final_evaluate(tmp_path, tmp_path / "fitted", tmp_path / "evaluated")
    assert calls == ["calibration", "validation"] * 2 + ["test"]
    assert report["evaluation_gate_hash"] == result["evaluation_gate_hash"]
    assert report["metrics"]["respondent_days"] == 4 and report["metrics"]["households"] == 4
    assert report["metrics"]["diary_weight_sum"] == 7
    assert report["metrics"]["fallback_days"] == 1
    assert report["metrics"]["mae_minutes"] is not None
    assert len(report["metrics"]["paired_improvement_ci95_minutes"]) == 2
    assert report["empirical_status"] == "pending"
    assert report["evidence_kind"] == "synthetic_pipeline_test"


def test_tampering_or_different_study_fails_before_heldout_access(tmp_path, monkeypatch):
    fit, calls, meta = fake_survey(monkeypatch)
    cfg = tmp_path / "search.json"
    cfg.write_text("{}")
    out = tmp_path / "fit"
    fit.calibrate(tmp_path, meta["split_id"], cfg, out)
    original = (out / "evaluation_gate.json").read_bytes()
    (out / "evaluation_gate.json").write_text("{}")
    with pytest.raises(HBEError):
        fit.final_evaluate(tmp_path, out, tmp_path / "bad")
    (out / "evaluation_gate.json").write_bytes(original)
    meta["source_checksum"] = "0" * 64
    with pytest.raises(HBEError):
        fit.final_evaluate(tmp_path, out, tmp_path / "other")
    assert "test" not in calls


def test_failure_budget_and_no_unearned_parameters(tmp_path, monkeypatch):
    fit, calls, meta = fake_survey(monkeypatch)
    cfg = tmp_path / "search.json"
    cfg.write_text('{"max_trials":3}')

    def fail(*_):
        raise HBEError("DATA_INVALID", "sensitive invalid participant name")

    monkeypatch.setattr(fit, "_estimate", fail)
    out = tmp_path / "no_fit"
    with pytest.raises(HBEError, match="CALIBRATION_FAILED"):
        fit.calibrate(tmp_path, meta["split_id"], cfg, out)
    trials = (out / "trials.json").read_text()
    assert len(json.loads(trials)) == 3 and "sensitive" not in trials
    assert all(t["validation_mae_min"] is None for t in json.loads(trials))
    assert json.loads((out / "fit.json").read_text())["valid"] is False
    assert not (out / "parameters.json").exists()
    with pytest.raises(HBEError):
        fit.final_evaluate(tmp_path, out, tmp_path / "test")
    assert "test" not in calls
    cfg.write_text('{"max_trials":1000000}')
    with pytest.raises(HBEError):
        fit.calibrate(tmp_path, meta["split_id"], cfg, tmp_path / "over")
    assert not (tmp_path / "over").exists()


def test_refuse_unapproved_aggregate_or_unidentified_private_cohort(tmp_path, monkeypatch):
    fit, calls, meta = fake_survey(monkeypatch)
    cfg = tmp_path / "search.json"
    cfg.write_text("{}")
    for update in [{"kind": "aggregate"}, {"kind": "diary", "synthetic": False}]:
        meta.update(update)
        with pytest.raises(HBEError):
            fit.calibrate(tmp_path, meta["split_id"], cfg, tmp_path / "bad")
        assert not calls


def test_single_connected_household_cannot_produce_an_interval(tmp_path, monkeypatch):
    fit, _, meta = fake_survey(monkeypatch)
    original = fit.read_split

    def rows(root, name, **kwargs):
        values = original(root, name, **kwargs)
        return [r | {"group_id": "one-connected-family"} for r in values] if name == "test" else values

    monkeypatch.setattr(fit, "read_split", rows)
    cfg = tmp_path / "config.json"
    cfg.write_text("{}")
    fit.calibrate(tmp_path, meta["split_id"], cfg, tmp_path / "fit")
    result = fit.final_evaluate(tmp_path, tmp_path / "fit", tmp_path / "out")
    assert result["metrics"]["households"] == 1
    assert result["metrics"]["paired_improvement_ci95_minutes"] is None
    assert result["synthetic_superiority"] is None


@pytest.mark.parametrize("synthetic", [True, False])
def test_local_derived_permission_and_protected_estimates(tmp_path, monkeypatch, synthetic):
    fit, calls, meta = fake_survey(monkeypatch)
    meta.update(
        synthetic=synthetic,
        redistribution_allowed=False,
        sensitivity="restricted",
        contains_personal_data=not synthetic,
    )
    cfg = tmp_path / "config.json"
    cfg.write_text("{}")
    output = tmp_path / "private-fit"
    with pytest.raises(HBEError, match="DATA_UNAUTHORIZED"):
        fit.calibrate(tmp_path, meta["split_id"], cfg, output)
    assert calls == []
    meta["allowed_uses"].append("local_derived_outputs")
    with pytest.raises(HBEError, match="INSUFFICIENT_CLUSTERS"):
        fit.calibrate(tmp_path, meta["split_id"], cfg, output)
    assert not output.exists()
    original = fit.read_split

    def larger(root, name, **kwargs):
        data = original(root, name, **kwargs)
        subjects = []
        for i in range(40):
            for r in data:
                if r["respondent_id"] == f"p{i % 4}":
                    subjects.append(
                        r
                        | {
                            "group_id": f"g{i}",
                            "respondent_id": f"p{i}",
                            "stratum": "worker"
                            if i < 20
                            else "retired"
                            if i < 39
                            else "sensitive-household-007",
                        }
                    )
        return subjects

    monkeypatch.setattr(fit, "read_split", larger)
    fitted = fit.calibrate(tmp_path, meta["split_id"], cfg, output)
    assert output.stat().st_mode & 0o777 == 0o700
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in output.iterdir())
    assert fitted["evidence_kind"] == ("synthetic_pipeline_test" if synthetic else "observational_diary_fit")
    params = fit.load_frozen(tmp_path, output)
    assert params["values"]["by_stratum"] == {}  # one suppressed residual cluster
    held_dir = tmp_path / "private-holdout"
    held = fit.final_evaluate(tmp_path, output, held_dir)
    assert held["metrics"]["mae_minutes"] is not None
    assert held["metrics"]["fallback_days"] is None and held["metrics"]["by_stratum"] == {}
    assert held["empirical_status"] == "pending"
    assert held["synthetic_superiority"] is None
    assert "sensitive-household-007" not in "".join(
        p.read_text() for d in (output, held_dir) for p in d.iterdir()
    )
    assert (held_dir / "heldout.json").stat().st_mode & 0o777 == 0o600


def test_registered_private_diary_local_fit_holdout_and_withdrawal(tmp_path):
    from gaworld.human_behavior import p4_calibration as fit
    from gaworld.human_behavior import p4_data, p4_fixture
    from gaworld.human_behavior.p4_withdrawal import withdraw

    # Exercise the observational code path using test-generated records exclusively.
    raw = tmp_path / "generated"
    p4_fixture.build(raw, 21)
    registry = raw / "registry.json"
    entry = json.loads(registry.read_text())
    entry.update(
        synthetic=False, redistribution_allowed=False, contains_personal_data=True, sensitivity="private"
    )
    entry["allowed_uses"].append("local_derived_outputs")
    registry.write_text(json.dumps(entry))
    dataset = tmp_path / "prepared"
    p4_data.prepare(registry, raw / "diary.csv", dataset)
    config = raw / "search.json"
    with pytest.raises(HBEError):
        fit.calibrate(dataset, entry["split_id"], config, tmp_path / "export")
    out = dataset / "private-fit"
    report = fit.calibrate(dataset, entry["split_id"], config, out)
    assert report["valid"] and report["evidence_kind"] == "observational_diary_fit"
    evaluated = dataset / "private-holdout"
    held = fit.final_evaluate(dataset, out, evaluated)
    assert held["restricted"] and held["empirical_status"] == "pending"
    assert held["synthetic_superiority"] is None and held["synthetic_noninferiority"] is None
    assert set(fit.load_frozen(dataset, out)["values"]["by_stratum"]) == {"worker", "home", "retired"}
    withdraw(dataset, entry["checksum"])
    assert not (out / "parameters.json").exists()
    assert not (evaluated / "heldout.json").exists()
    with pytest.raises(HBEError):
        fit.load_frozen(dataset, out)
