"""The exported package runs in this process, with no server anywhere."""

import hashlib
import json
from pathlib import Path

import pytest

from gaworld.research import standalone


def write_package(directory: Path, *, schema: int = 2, epoch: int | None = None) -> Path:
    from gaworld.core.comparability import CURRENT_EPOCH
    from gaworld.research import batches
    from tests.test_research_batches import protocol_data

    directory.mkdir(parents=True, exist_ok=True)
    record = batches.new(protocol_data(), {"providers": ["a"], "cities": [""], "repeats": 1})
    csv = b"agent_id,name\n1,A\n2,B\n"
    (directory / "agents.csv").write_bytes(csv)
    manifest = {
        "schema": schema,
        "epoch": CURRENT_EPOCH if epoch is None else epoch,
        "title": record["title"],
        "protocol": record["protocol"],
        "protocol_hash": record["protocol_hash"],
        "matrix": record["matrix"],
        "models": {"a": {"type": "openai", "model": "m"}},
        "model_fingerprints": {"a": "f"},
        "sample_size": 1,
        "inputs": {
            "": {
                "city": "",
                "agent_ids": [1],
                "parameters": {},
                "sample_hash": "s",
                "nonportable_hash": "n",
                "assets": {
                    "csv_path": {
                        "name": "agents.csv",
                        "sha256": hashlib.sha256(csv).hexdigest(),
                    }
                },
            }
        },
    }
    manifest["integrity"] = batches.digest(manifest)
    (directory / "experiment.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return directory


def test_load_package_checks_the_schema_and_the_integrity(tmp_path):
    good = write_package(tmp_path / "good")
    manifest, files = standalone.load_package(good)
    assert manifest["matrix"]["providers"] == ["a"]
    assert files["agents.csv"].startswith(b"agent_id")

    old = write_package(tmp_path / "old", schema=1)
    with pytest.raises(ValueError, match="schema"):
        standalone.load_package(old)

    tampered = write_package(tmp_path / "tampered")
    payload = json.loads((tampered / "experiment.json").read_text(encoding="utf-8"))
    payload["title"] = "changed"
    (tampered / "experiment.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        standalone.load_package(tampered)


def test_load_package_rejects_an_epoch_that_does_not_match(tmp_path):
    from gaworld.core.comparability import CURRENT_EPOCH

    package = write_package(tmp_path / "old", epoch=CURRENT_EPOCH + 1)
    with pytest.raises(ValueError, match="版本"):
        standalone.load_package(package)


def test_load_package_rejects_a_frozen_input_that_was_changed(tmp_path):
    package = write_package(tmp_path / "pkg")
    (package / "agents.csv").write_bytes(b"agent_id,name\n1,TAMPERED\n")
    with pytest.raises(ValueError, match="被修改"):
        standalone.load_package(package)


def test_load_package_refuses_an_input_that_points_outside_the_package(tmp_path):
    package = write_package(tmp_path / "pkg")
    payload = json.loads((package / "experiment.json").read_text(encoding="utf-8"))
    payload["inputs"][""]["assets"]["csv_path"]["name"] = "../escape.csv"
    payload.pop("integrity")
    payload["integrity"] = __import__("gaworld.research.batches", fromlist=["digest"]).digest(payload)
    (package / "experiment.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="越界"):
        standalone.load_package(package)
