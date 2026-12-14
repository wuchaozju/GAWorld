"""Actual offline runs and CLI crash/resume, without model/network access."""

import itertools
import json
import socket
import subprocess
import sys

import pytest

from gaworld.human_behavior.envelope import normalized_events


def test_default_mode_keeps_builtin_plugin_assembly():
    from gaworld.plugins import builtin_plugins

    old = [p.id for p in builtin_plugins()]
    assert "human_behavior" not in old
    assert [p.id for p in builtin_plugins(engine_mode="hbe")] == ["human_behavior"]
    assert [p.id for p in builtin_plugins()] == old


def test_quick_run_is_offline_complete_and_replayable(tmp_path, monkeypatch):
    from gaworld.human_behavior.runtime import run
    from gaworld.human_behavior.storage import Store, replay

    def blocked(*args, **kwargs):
        raise AssertionError("network used by provider none")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    result = run(tmp_path / "run", agents=10, days=2, seed=21)
    assert result["status"] == "completed"
    assert result["model_requests"] == 0
    with Store(tmp_path / "run" / "state.sqlite") as store:
        state = store.snapshot()
        assert replay(store.events()) == state
        episodes = list(store.snapshot("episode:").values())
        for agent in store.snapshot("agent:").values():
            intervals = sorted(
                (e["start_s"], e["end_s"]) for e in episodes if e["agent_id"] == agent["agent_id"]
            )
            assert intervals[0][0] == 0
            assert intervals[-1][1] == 172800
            assert all(left[1] == right[0] for left, right in itertools.pairwise(intervals))
    assert json.loads((tmp_path / "run" / "validation.json").read_text())["valid"]


def test_cli_crash_then_real_resume_matches_uninterrupted(tmp_path):
    from gaworld.human_behavior.storage import Store

    source, recovered, reference = [tmp_path / name for name in ("source", "recovered", "reference")]
    command = [sys.executable, "-m", "gaworld.human_behavior"]
    crash = subprocess.run(
        [
            *command,
            "run",
            "--agents",
            "2",
            "--days",
            "2",
            "--seed",
            "41",
            "--output",
            str(source),
            "--fault-after",
            "15",
        ],
        capture_output=True,
        text=True,
    )
    assert crash.returncode == 77, crash.stderr
    resume = subprocess.run(
        [*command, "resume", "--run", str(source), "--output", str(recovered)], capture_output=True, text=True
    )
    assert resume.returncode == 0, resume.stderr
    normal = subprocess.run(
        [*command, "run", "--agents", "2", "--days", "2", "--seed", "41", "--output", str(reference)],
        capture_output=True,
        text=True,
    )
    assert normal.returncode == 0, normal.stderr
    with Store(recovered / "state.sqlite") as a, Store(reference / "state.sqlite") as b:
        assert a.snapshot() == b.snapshot()
        assert normalized_events(a.events()) == normalized_events(b.events())


def test_unsupported_modules_and_overwrite_are_rejected(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.runtime import run

    with pytest.raises(HBEError, match="UNSUPPORTED_FEATURE"):
        run(tmp_path / "bad", agents=1, days=1, config={"learning": {"enabled": True, "cadence": "hourly"}})
    assert not (tmp_path / "bad").exists()
    run(tmp_path / "good", agents=1, days=1)
    with pytest.raises(FileExistsError):
        run(tmp_path / "good", agents=1, days=1)


def test_resume_rejects_changed_configuration_before_creating_destination(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.runtime import resume, run

    source = tmp_path / "source"
    run(source, agents=1, days=1)
    config = json.loads((source / "config.resolved.json").read_text())
    config["simulation"]["seed"] += 1
    (source / "config.resolved.json").write_text(json.dumps(config))
    with pytest.raises(HBEError, match="VERSION_MISMATCH"):
        resume(source, tmp_path / "destination")
    assert not (tmp_path / "destination").exists()


def test_run_records_effective_overrides_and_publishes_manifest_last(tmp_path):
    from gaworld.human_behavior.runtime import run

    root = tmp_path / "run"
    run(root, config={"simulation": {"agents": 2, "days": 1, "seed": 99}})
    config = json.loads((root / "config.resolved.json").read_text())
    metrics = json.loads((root / "metrics.json").read_text())
    assert config["simulation"]["agents"] == metrics["agents"] == 2
    assert config["simulation"]["seed"] == 99
    assert (root / "manifest.json").stat().st_mtime_ns >= (root / "performance.json").stat().st_mtime_ns
    assert (root / "manifest.json").stat().st_mtime_ns >= (root / "report.md").stat().st_mtime_ns


def test_resume_rejects_active_writer_without_waiting(tmp_path):
    from gaworld.human_behavior.runtime import run

    source = tmp_path / "source"
    run(source, agents=1, days=1)
    script = """
import sys
from gaworld.kernel.filelock import file_lock
with file_lock(sys.argv[1]):
    print("locked", flush=True)
    sys.stdin.readline()
"""
    holder = subprocess.Popen(
        [sys.executable, "-c", script, str(source / "writer.lock")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "locked"
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "gaworld.human_behavior",
                "resume",
                "--run",
                str(source),
                "--output",
                str(tmp_path / "duplicate"),
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
        assert result.returncode == 4
        assert "RUN_BUSY" in result.stdout
        assert not (tmp_path / "duplicate").exists()
    finally:
        holder.communicate("release\n", timeout=3)


def test_resume_rejects_database_from_different_run_input(tmp_path):
    import shutil

    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.runtime import resume, run

    a, b, target = (tmp_path / name for name in ("a", "b", "target"))
    run(a, agents=1, days=1, seed=1)
    run(b, agents=2, days=1, seed=2)
    shutil.copyfile(b / "state.sqlite", a / "state.sqlite")
    with pytest.raises(HBEError, match="VERSION_MISMATCH"):
        resume(a, target)
    assert not target.exists()


def test_paired_traffic_change_has_executed_route_and_cost_effect(tmp_path):
    from gaworld.human_behavior.runtime import run
    from gaworld.human_behavior.storage import Store

    balances = []
    for label, disruption in (("treatment", True), ("control", False)):
        root = tmp_path / label
        run(root, agents=2, days=2, seed=21, disruption=disruption)
        with Store(root / "state.sqlite") as store:
            trips = [
                a
                for a in store.snapshot("action:").values()
                if a["agent_id"] == "a0001" and a["activity"] == "commute" and a["destination"] == "work"
            ]
            first = min(trips, key=lambda a: a["start_s"])
            assert first["status"] == "completed"
            assert ("alternative" in first["route_id"]) == disruption
            balances.append(store.get("account:household0")["balance_minor"])
    assert balances[0] - balances[1] == -400  # quarter-hour less pay, 100 minor cheaper fare


def test_all_wait_negative_fixture_fails_quality_but_not_time_conservation(tmp_path, monkeypatch):
    from gaworld.human_behavior import runtime
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.evaluation import evaluate
    from gaworld.human_behavior.runtime import run
    from gaworld.human_behavior.storage import Store

    def all_wait(observation, seed):
        return ActionIntent(
            f"wait-{observation['agent_id']}-{observation['sim_time_s']}",
            observation["agent_id"],
            "wait",
            observation["self"]["location_id"],
            3600,
        )

    monkeypatch.setattr(runtime, "propose", all_wait)
    root = tmp_path / "negative"
    run(root, agents=1, days=1)
    with Store(root / "state.sqlite") as store:
        result = evaluate(store, check_replay=False)
        assert result["valid"]
        assert not result["quality_passed"]
        assert result["quality_failures"][0]["code"] == "DEGENERATE_ROUTINE"


def test_downloadable_summary_counts_published_facts_and_commitments(tmp_path):
    from gaworld.human_behavior.inputs import load_config
    from gaworld.human_behavior.runtime import run

    target = tmp_path / "run"
    run(target, agents=6, days=2, seed=21, config=load_config("configs/hbe_p3_full.yaml", environment=False))
    report = (target / "report.md").read_text()
    metrics = json.loads((target / "metrics.json").read_bytes())
    community = json.loads((target / "p3.json").read_bytes())
    assert f"实际活动片段 {metrics['episode_count']} 段" in report
    assert f"承诺 {community['commitments']} 人次" in report
    assert f"实际出席 {community['attendances']} 人次" in report
    assert "无模型运行" in report and "尚未实证验证" in report
    assert "episodes.jsonl" in report and "decisions.jsonl" in report
