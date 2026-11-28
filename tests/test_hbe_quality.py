"""Frozen synthetic gates, independent trajectories and grouped diagnostics."""

import json

import pytest


def test_gate_audit_accepts_independent_positive_and_rejects_all_negatives():
    from gaworld.human_behavior.quality import audit_gate
    from gaworld.human_behavior.quality_gate import load_gate

    audit = audit_gate(load_gate())
    assert audit["passed"], audit
    assert audit["positive"]["passed"]
    assert set(audit["negatives"]) == {"all_wait", "synchronized", "missed_work", "missed_care"}
    assert all(not row["passed"] for row in audit["negatives"].values())
    assert "WAKE_ANCHOR" in audit["negatives"]["synchronized"]["failure_codes"]
    assert "WORK_OBLIGATION" in audit["negatives"]["missed_work"]["failure_codes"]
    assert "CARE_OBLIGATION" in audit["negatives"]["missed_care"]["failure_codes"]


def test_run_freezes_gate_and_reports_role_care_and_day_groups(tmp_path):
    from gaworld.human_behavior.contracts import digest
    from gaworld.human_behavior.runtime import run

    root = tmp_path / "run"
    manifest = run(root, agents=10, days=7)
    gate = json.loads((root / "synthetic_quality_gate.json").read_text())
    assert manifest["quality_gate_hash"] == digest(gate)
    validation = json.loads((root / "validation.json").read_text())
    assert validation["valid"] and validation["quality_passed"], validation["quality_failures"]
    rows = validation["metrics"]["quality_by_group"]
    assert len(rows) == 8
    assert sum(row["agent_days"] for row in rows) == 70
    assert len(validation["metrics"]["quality_by_agent_day"]) == 70
    assert all(row["failed_agent_days"] == 0 for row in rows)


@pytest.mark.parametrize("change", ["missing", "tampered", "malformed"])
def test_evaluate_requires_intact_frozen_gate(tmp_path, change):
    from gaworld.human_behavior.cli import main
    from gaworld.human_behavior.runtime import run

    root = tmp_path / "run"
    run(root, agents=1, days=1)
    path = root / "synthetic_quality_gate.json"
    if change == "missing":
        path.unlink()
    elif change == "tampered":
        gate = json.loads(path.read_text())
        gate["daily"]["max_wait_fraction"] = 1
        path.write_text(json.dumps(gate))
    else:
        path.write_text("{}")
    assert main(["evaluate", "--run", str(root)]) == 2


def test_evaluation_uses_snapshot_not_current_bundled_thresholds(tmp_path, monkeypatch):
    from gaworld.human_behavior import quality_gate
    from gaworld.human_behavior.evaluation import evaluate
    from gaworld.human_behavior.runtime import run
    from gaworld.human_behavior.storage import Store

    root = tmp_path / "run"
    run(root, agents=1, days=1)
    monkeypatch.setattr(
        quality_gate, "load_gate", lambda: (_ for _ in ()).throw(AssertionError("read current gate"))
    )
    with Store(root / "state.sqlite") as store:
        assert evaluate(store)["quality_passed"]


def test_resume_refuses_changed_gate_before_creating_target(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.runtime import resume, run

    source, target = tmp_path / "source", tmp_path / "target"
    run(source, agents=1, days=1)
    (source / "synthetic_quality_gate.json").write_text("{}")
    with pytest.raises(HBEError, match="CONFIG_INVALID"):
        resume(source, target)
    assert not target.exists()
