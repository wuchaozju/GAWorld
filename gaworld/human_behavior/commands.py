"""Real CLI suite dispatch; no success stubs for unimplemented stages."""

from __future__ import annotations

import subprocess
import sys
import uuid
from pathlib import Path

from .contracts import HBEError
from .storage import atomic_json

SUITES = {
    "contract": [
        "tests/test_hbe_contracts.py",
        "tests/test_hbe_schemas.py",
        "tests/test_hbe_population_contracts.py",
        "tests/test_hbe_event_envelope.py",
        "tests/test_hbe_review_regressions.py",
        "tests/test_hbe_declared_comparison.py",
        "tests/test_hbe_observations.py",
    ],
    "unit": [
        "tests/test_hbe_execution.py",
        "tests/test_hbe_scheduler.py",
        "tests/test_hbe_quality.py",
        "tests/test_hbe_history_audit.py",
        "tests/test_hbe_boundaries.py",
        "tests/test_hbe_recovery_choices.py",
        "tests/test_hbe_capabilities.py",
        "tests/test_hbe_config.py",
        "tests/test_hbe_observation_cache.py",
    ],
    "integration": [
        "tests/test_hbe_runtime.py",
        "tests/test_hbe_p3.py",
        "tests/test_hbe_p4_cli.py",
        "tests/test_hbe_p4_data.py",
        "tests/test_hbe_p4_calibration.py",
        "tests/test_hbe_p4_matrix.py",
        "tests/test_hbe_group.py",
        "tests/test_hbe_institutions.py",
        "tests/test_hbe_grant_choice.py",
        "tests/test_hbe_http.py",
        "tests/test_hbe_result_view.py",
        "tests/test_hbe_ownership.py",
        "tests/test_hbe_cli.py",
        "tests/test_hbe_cli_contract.py",
    ],
    "fault": ["tests/test_hbe_storage.py", "tests/test_hbe_checkpoints.py", "tests/test_hbe_exports.py"],
    "legacy": ["--suite", "core"],
}


def run_suite(suite: str, output: str | None = None, *, model: str | None = None) -> dict:
    directory = Path(output) if output else Path("output/hbe-acceptance") / f"{suite}-{uuid.uuid4().hex[:12]}"
    if suite == "ollama":
        from .model_cli import smoke

        return smoke(directory, model=model)
    if model is not None:
        raise HBEError("CONFIG_INVALID", "--model applies only to the Ollama suite")
    if suite == "mvp":
        from .benchmark import run_benchmark

        return run_benchmark(directory, suite="mvp")
    if suite not in SUITES:
        raise HBEError("CONFIG_INVALID", "unknown test suite")
    directory.mkdir(parents=True, exist_ok=False)
    command = [sys.executable, "-m", "pytest", *SUITES[suite], "-q"]
    with (directory / "pytest.log").open("w") as handle:
        result = subprocess.run(
            command,
            cwd=Path(__file__).resolve().parents[2],
            stdout=handle,
            stderr=subprocess.STDOUT,
            check=False,
        )
    report = {
        "valid": result.returncode == 0,
        "suite": suite,
        "command": command,
        "exit_code": result.returncode,
        "evidence_path": str((directory / "pytest.log").resolve()),
    }
    atomic_json(directory / "result.json", report)
    return report
