"""A reproducible local survey fixture and the public P4 command contract."""

import csv
import hashlib
import json

import pytest

from gaworld.human_behavior.cli import main


def test_diary_example_is_reproducible_and_has_known_weighted_population(tmp_path):
    for name in ("one", "two"):
        assert main(["fixtures", "diary", "--out", str(tmp_path / name), "--seed", "21"]) == 0
    one = tmp_path / "one"
    for filename in ("registry.json", "diary.csv", "search.json", "matrix.json"):
        assert (one / filename).read_bytes() == (tmp_path / "two" / filename).read_bytes()
    registry = json.loads((one / "registry.json").read_text())
    assert registry["synthetic"] and not registry["contains_personal_data"]
    assert registry["checksum"] == hashlib.sha256((one / "diary.csv").read_bytes()).hexdigest()
    with (one / "diary.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert {"home", "worker", "retired"} == {r["stratum"] for r in rows}
    assert len({r["weight"] for r in rows}) >= 2
    assert json.loads((one / "matrix.json").read_text())["seeds"] == [21, 22, 23, 24, 25]
    assert main(["fixtures", "diary", "--out", str(one)]) != 0


def test_experiment_rejects_ambiguous_matrix_overrides(tmp_path):
    with pytest.raises(SystemExit):
        main(
            [
                "experiment",
                "--matrix",
                "m.json",
                "--scenario",
                "household_subsidy",
                "--output",
                str(tmp_path / "out"),
            ]
        )
    assert main(["experiment", "--matrix", "m.json", "--days", "23", "--output", str(tmp_path / "out")]) != 0
    assert not (tmp_path / "out").exists()


def test_withdrawing_prepared_data_is_scoped_and_retryable(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.p4_data import prepare, read_split
    from gaworld.human_behavior.p4_fixture import build

    source = tmp_path / "source"
    sha = build(source, 21)["checksum"]
    prepared = tmp_path / "prepared"
    prepare(source / "registry.json", source / "diary.csv", prepared)
    keep = prepared / "operator-notes.txt"
    keep.write_text("keep")
    command = ["dataset", "withdraw", "--dataset", str(prepared), "--source-checksum"]
    assert main([*command, "0" * 64]) != 0 and (prepared / "calibration.json").exists()
    assert main([*command, sha]) == 0
    assert main([*command, sha]) == 0
    assert {p.name for p in prepared.iterdir()} == {"withdrawn.json", keep.name}
    assert keep.read_text() == "keep" and (source / "diary.csv").exists()
    with pytest.raises(HBEError, match="DATA_UNAUTHORIZED"):
        read_split(prepared, "test")


def test_managed_derived_outputs_and_interrupted_withdrawal(tmp_path, monkeypatch):
    from pathlib import Path

    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.p4_data import prepare, read_metadata
    from gaworld.human_behavior.p4_fixture import build
    from gaworld.human_behavior.p4_withdrawal import managed_output, withdraw

    source = tmp_path / "source"
    sha = build(source, 21)["checksum"]
    data = tmp_path / "prepared"
    prepare(source / "registry.json", source / "diary.csv", data)
    fit = data / "private-fit"
    with (
        pytest.raises(HBEError, match="DATA_UNAUTHORIZED"),
        managed_output(data, tmp_path / "external", "fit", True),
    ):
        pytest.fail("published outside managed directory")
    with managed_output(data, fit, "fit", True):
        (fit / "fit.json.tmp").write_text("partial")
    with managed_output(data, fit, "fit", True):
        assert (fit / "fit.json.tmp").read_text() == "partial"
        (fit / "fit.json").write_text('{"valid": true}')
    with pytest.raises(HBEError, match="already completed"), managed_output(data, fit, "fit", True):
        pytest.fail("overwrote completed fit")
    original = Path.unlink

    def interrupt(path, *args, **kwargs):
        if path.name == "fit.json.tmp":
            raise OSError("interrupted")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            withdraw(data, sha)
    with pytest.raises(HBEError, match="DATA_UNAUTHORIZED"):
        read_metadata(data)
    assert withdraw(data, sha)["status"] == "withdrawn"
    assert not fit.exists()


def test_restricted_calibration_and_heldout_logs_only_status(tmp_path, capsys):
    from gaworld.human_behavior.p4_fixture import build

    source = tmp_path / "source"
    build(source, 21)
    registry = source / "registry.json"
    entry = json.loads(registry.read_bytes())
    entry["redistribution_allowed"] = False
    entry["allowed_uses"].append("local_derived_outputs")
    registry.write_text(json.dumps(entry))
    data = tmp_path / "prepared"
    assert (
        main(
            [
                "dataset",
                "prepare",
                "--registry",
                str(registry),
                "--source",
                str(source / "diary.csv"),
                "--output",
                str(data),
            ]
        )
        == 0
    )
    capsys.readouterr()
    fit = data / "private-fit"
    assert (
        main(
            [
                "calibrate",
                "--dataset",
                str(data),
                "--split",
                entry["split_id"],
                "--search-config",
                str(source / "search.json"),
                "--output",
                str(fit),
            ]
        )
        == 0
    )
    status_keys = {"valid", "status", "restricted", "empirical_status"}
    assert set(json.loads(capsys.readouterr().out)) == status_keys
    assert (
        main(
            ["holdout", "--dataset", str(data), "--fit", str(fit), "--output", str(data / "private-holdout")]
        )
        == 0
    )
    assert set(json.loads(capsys.readouterr().out)) == status_keys
