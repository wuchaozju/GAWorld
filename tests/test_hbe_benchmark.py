"""Real paired subprocesses, frozen inputs and intervention-only comparison."""

import json

import pytest


def test_quick_bench_runs_both_arms_and_reports_predefined_exposure(tmp_path):
    from gaworld.human_behavior.cli import main

    root = tmp_path / "bench"
    assert main(["bench", "--suite", "quick", "--seed", "21", "--output", str(root)]) == 0
    report = json.loads((root / "paired_report.json").read_text())
    assert report["passed"], report
    assert report["empirical_status"] == "pending"
    assert report["gate_audit"]["passed"]
    assert len(report["residents"]) == 10
    worker = next(row for row in report["residents"] if row["agent_id"] == "a0001")
    assert worker["exposure"] == "route_exposed"
    assert worker["delta"]["travel_s"] == 900
    assert worker["delta"]["fare_minor"] == -100
    assert worker["delta"]["wage_minor"] == -500
    assert worker["delta"]["late_count"] == 1
    housemate = next(row for row in report["residents"] if row["agent_id"] == "a0000")
    assert housemate["exposure"] == "household_only"
    assert all(value == 0 for value in housemate["delta"].values())
    assert report["households"][0]["delta_balance_minor"] == -400
    assert len(report["agent_days"]) == 20
    assert all(
        row["delta"]["travel_s"] == 0 for row in report["residents"] if row["exposure"] != "route_exposed"
    )
    manifests = [json.loads((root / arm / "manifest.json").read_text()) for arm in ("treatment", "control")]
    assert manifests[0]["paired_base_hash"] == manifests[1]["paired_base_hash"]
    assert manifests[0]["input_hash"] != manifests[1]["input_hash"]
    assert manifests[0]["quality_gate_hash"] == manifests[1]["quality_gate_hash"]
    assert all(row["performance"]["model_requests"] == 0 for row in report["arms"].values())
    assert (root / "paired_residents.csv").is_file()
    report_text = (root / "report.md").read_text()
    assert "| route_exposed / worker / care=0 |" in report_text


def test_pair_refuses_unregistered_input_difference(tmp_path):
    from gaworld.human_behavior.benchmark import paired_report
    from gaworld.human_behavior.contracts import HBEError, digest
    from gaworld.human_behavior.runtime import run

    treatment, control = tmp_path / "treatment", tmp_path / "control"
    run(treatment, agents=2, days=1)
    run(control, agents=2, days=1, disruption=False)
    fixture = json.loads((control / "fixture.json").read_text())
    fixture["agent:a0001"]["wake_s"] += 1
    (control / "fixture.json").write_text(json.dumps(fixture))
    manifest = json.loads((control / "manifest.json").read_text())
    manifest["input_hash"] = digest(fixture)
    (control / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(HBEError, match="VERSION_MISMATCH"):
        paired_report(treatment, control)


def test_pair_rejects_gate_sidecars_not_used_by_database(tmp_path):
    from gaworld.human_behavior.benchmark import paired_report
    from gaworld.human_behavior.contracts import HBEError, digest
    from gaworld.human_behavior.runtime import run

    treatment, control = tmp_path / "treatment", tmp_path / "control"
    for directory, disruption in ((treatment, True), (control, False)):
        run(directory, agents=2, days=1, disruption=disruption)
        gate = json.loads((directory / "synthetic_quality_gate.json").read_text())
        gate["daily"]["max_fallback_decisions"] = 7
        (directory / "synthetic_quality_gate.json").write_text(json.dumps(gate))
        manifest = json.loads((directory / "manifest.json").read_text())
        manifest["quality_gate_hash"] = digest(gate)
        (directory / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(HBEError, match="VERSION_MISMATCH"):
        paired_report(treatment, control)


def test_child_budget_stops_real_stalled_subprocess(tmp_path):
    import sys
    import time

    from gaworld.human_behavior.benchmark import run_child

    started = time.monotonic()
    result = run_child([sys.executable, "-c", "import time; time.sleep(60)"], tmp_path / "worker.log", 0.05)
    assert result["timed_out"]
    assert result["returncode"] != 0
    assert time.monotonic() - started < 5


def test_socket_guard_counts_and_restores_operations(tmp_path, monkeypatch):
    import socket

    from gaworld.human_behavior import benchmark_worker, cli
    from gaworld.human_behavior.contracts import HBEError

    original = socket.socket.connect

    def attempted_network(_args):
        with socket.socket() as connection:
            connection.connect(("127.0.0.1", 9))

    monkeypatch.setattr(cli, "main", attempted_network)
    with pytest.raises(HBEError, match="NETWORK_FORBIDDEN"):
        benchmark_worker.main(tmp_path / "network.json", [])
    assert json.loads((tmp_path / "network.json").read_text())["socket_attempts"] == 1
    assert socket.socket.connect is original


def test_timeout_persists_failed_benchmark_and_returns_gate_failure(tmp_path, monkeypatch):
    from gaworld.human_behavior import benchmark
    from gaworld.human_behavior.cli import main

    monkeypatch.setattr(
        benchmark, "run_child", lambda *args: {"returncode": -15, "timed_out": True, "child_wall_s": 60.1}
    )
    root = tmp_path / "timeout"
    assert main(["bench", "--suite", "quick", "--output", str(root)]) == 5
    matrix = json.loads((root / "benchmark_manifest.json").read_text())
    assert matrix["status"] == "failed"
    assert matrix["failure_code"] == "TIME_BUDGET_EXCEEDED"
    assert not (root / "paired_report.json").exists()


def test_none_guard_blocks_indirect_provider_call(tmp_path, monkeypatch):
    from gaworld.human_behavior import benchmark_worker, cli
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.llm import providers

    original = providers.call_llm

    def indirect(_):
        providers.call_llm("unreachable")

    monkeypatch.setattr(cli, "main", indirect)
    with pytest.raises(HBEError, match="MODEL_FORBIDDEN"):
        benchmark_worker.main(tmp_path / "audit.json", [])
    assert providers.call_llm is original
    assert json.loads((tmp_path / "audit.json").read_text())["model_attempts"] == 1
