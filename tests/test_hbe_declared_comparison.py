"""Declared cross-engine comparison never pools incompatible replicates."""

import json

import pytest

from gaworld.human_behavior.contracts import HBEError, digest


def test_declared_operational_metrics_keep_missing_as_not_evaluated(tmp_path):
    from gaworld.human_behavior.comparison import compare_declared

    left = tmp_path / "hbe"
    left.mkdir()
    manifest = {
        "schema_version": 1,
        "engine_mode": "hbe",
        "run_id": "h",
        "config_hash": "frozen",
        "metric_schema_version": 1,
        "mechanism_version": "hbe-v1",
        "comparability_epoch": 1,
    }
    (left / "manifest.json").write_text(json.dumps(manifest))
    (left / "metrics.json").write_text(json.dumps({"agents": 10, "days": 2}))
    (left / "performance.json").write_text(json.dumps({"model_requests": 0, "elapsed_s": 1.25}))
    right = tmp_path / "legacy.json"
    legacy = {
        "schema_version": 1,
        "run_id": "l",
        "config": {"city": "synthetic"},
        "run": {"agent_ids": list(range(10)), "sim_days": 2},
        "llm": {"requests": 20},
        "duration_s": 3.5,
        "comparability_epoch": 2,
    }
    right.write_text(json.dumps(legacy))
    declaration = {
        "schema_version": 1,
        "purpose": "preregistered_engine_ablation",
        "adapter": "hbe-legacy-operations-v1",
        "allowed_engine_pair": ["hbe", "legacy"],
        "config_hashes": ["frozen", digest(legacy["config"])],
        "metrics": ["model_requests", "elapsed_wall_s", "agents", "days", "behavioral_fidelity"],
    }
    report = compare_declared(str(left), str(right), declaration)
    assert report["pooling_allowed"] is False
    assert report["metrics"]["model_requests"] == {
        "status": "evaluated",
        "unit": "requests",
        "left": 0,
        "right": 20,
        "delta": -20,
    }
    assert report["metrics"]["behavioral_fidelity"]["status"] == "not_evaluated"
    declaration["config_hashes"][1] = "wrong"
    with pytest.raises(HBEError, match="VERSION_MISMATCH"):
        compare_declared(str(left), str(right), declaration)
