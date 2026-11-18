"""The exported package runs in this process, with no server anywhere."""

import hashlib
import json
from pathlib import Path

import pytest

from gaworld.research import standalone


def write_package(
    directory: Path,
    *,
    schema: int = 2,
    epoch: int | None = None,
    config: dict | None = None,
) -> Path:
    from gaworld.core.comparability import CURRENT_EPOCH
    from gaworld.research import batches
    from tests.test_research_batches import protocol_data

    directory.mkdir(parents=True, exist_ok=True)
    record = batches.new(protocol_data(), {"providers": ["a"], "cities": [""], "repeats": 1})
    csv = b"agent_id,name\n1,A\n2,B\n"
    (directory / "agents.csv").write_bytes(csv)
    models: dict = {"a": {"type": "openai", "model": "m"}}
    fingerprints: dict = {"a": "f"}
    nonportable = "n"
    if config is not None:
        # The manifest has to say what the machine will actually run: a
        # package whose frozen model or non-transferred configuration does
        # not match the running one is refused before it starts.
        from gaworld.research import batch_inputs

        entry = config["llm"]["providers"]["a"]
        models = {"a": batch_inputs.public_model(entry)}
        fingerprints = {"a": batch_inputs.model_fingerprint(entry)}
        nonportable = batch_inputs.nonportable_hash(config)
    manifest = {
        "schema": schema,
        "epoch": CURRENT_EPOCH if epoch is None else epoch,
        "title": record["title"],
        "protocol": record["protocol"],
        "protocol_hash": record["protocol_hash"],
        "matrix": record["matrix"],
        "models": models,
        "model_fingerprints": fingerprints,
        "sample_size": 1,
        "inputs": {
            "": {
                "city": "",
                "agent_ids": [1],
                "parameters": {},
                "sample_hash": "s",
                "nonportable_hash": nonportable,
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


def _config(tmp_path: Path) -> dict:
    """The machine's config — the one the package was frozen against."""
    csv_path = tmp_path / "agents.csv"
    csv_path.write_bytes(b"agent_id,name\n1,A\n2,B\n")
    return {
        "csv_path": str(csv_path),
        "agent_ids": [1],
        "llm": {"providers": {"a": {"type": "openai", "model": "m", "api_key": "SECRET"}}},
    }


def _fake_execute(protocol, **kwargs):
    """One finished run: both worlds done, one hypothesis with one seed."""
    return {
        "runs": [
            {
                "seed": 42,
                "root": "output/x",
                "id": "x",
                "status": "done",
                "world_status": {condition["id"]: "done" for condition in protocol.conditions},
            }
        ],
        "evaluation": {
            "hypotheses": [
                {
                    "id": "H1",
                    "verdict": "supported",
                    "direction": "decrease",
                    "mean_effect": -0.5,
                    "seed_ci": [-0.6, -0.4],
                    "seeds_with_data": 1,
                    "direction_only": False,
                    "effects": [{"seed": 42, "effect": -0.5}],
                }
            ],
            "summary": {"supported": 1},
            "comparability": {"mixed": False, "mixed_runtime": False, "epochs": {42: 1}},
            "execution_mode": "daily_brief",
        },
    }


def test_run_package_also_writes_the_audit_and_the_manuscript(tmp_path, monkeypatch):
    config = _config(tmp_path)
    package = write_package(tmp_path / "pkg2", config=config)
    output = tmp_path / "out2"

    monkeypatch.setattr(standalone, "execute_study", _fake_execute)
    standalone.run_package(package, output=output, repo_root=str(tmp_path), base_config=config)
    assert (output / "audit.md").is_file()
    assert (output / "manuscript.md").is_file()
    # The machine-readable half of both documents is written too.
    audit = json.loads((output / "audit.json").read_text(encoding="utf-8"))
    assert audit["verdict"]
    assert len(audit["checks"]["checks"]) == 14
    paper = json.loads((output / "manuscript.json").read_text(encoding="utf-8"))
    assert paper["verdict"] == audit["verdict"]
    # The numbers the run produced are the numbers the paper carries.
    assert "H1" in (output / "manuscript.md").read_text(encoding="utf-8")


def test_the_audit_needs_no_reviewer_model(tmp_path, monkeypatch):
    """A package may run where no model is configured: the audit still exists."""
    config = _config(tmp_path)
    package = write_package(tmp_path / "pkg3", config=config)
    output = tmp_path / "out3"

    def refuse(*args, **kwargs):
        raise AssertionError("没有模型时不得调用模型")

    monkeypatch.setattr(standalone, "execute_study", _fake_execute)
    monkeypatch.setattr("gaworld.llm.providers.call_llm", refuse)
    standalone.run_package(package, output=output, repo_root=str(tmp_path), base_config=config)
    audit = json.loads((output / "audit.json").read_text(encoding="utf-8"))
    assert audit["verdict"]
    assert audit["objections"] == []
    assert "只做了代码检查" in (output / "audit.md").read_text(encoding="utf-8")


def test_the_reviewer_model_may_annotate_the_checks(tmp_path, monkeypatch):
    """With a reviewer model asked for, its objections join the critique."""
    config = _config(tmp_path)
    package = write_package(tmp_path / "pkg4", config=config)
    output = tmp_path / "out4"

    def fake_call_llm(prompt, **kwargs):
        return json.dumps(
            {
                "objections": [
                    {
                        "anchor": {"kind": "check", "id": "A01"},
                        "severity": "minor",
                        "objection": "有效重复不足",
                        "why_it_matters": "区间不可靠",
                        "improvement": "增加重复次数",
                    }
                ],
                "not_checked": ["外部效度"],
                "abstract": "本摘要由审稿人模型撰写。",
                "discussion": "讨论由审稿人模型撰写。",
            }
        )

    monkeypatch.setattr(standalone, "execute_study", _fake_execute)
    monkeypatch.setattr("gaworld.llm.providers.call_llm", fake_call_llm)
    standalone.run_package(
        package,
        output=output,
        repo_root=str(tmp_path),
        base_config=config,
        reviewer=True,
    )
    audit = json.loads((output / "audit.json").read_text(encoding="utf-8"))
    assert audit["critic_provider"] == "a"
    assert [row["objection"] for row in audit["objections"]] == ["有效重复不足"]
    assert audit["not_checked"] == ["外部效度"]
    markdown = (output / "audit.md").read_text(encoding="utf-8")
    assert "有效重复不足" in markdown
    assert "外部效度" in markdown
