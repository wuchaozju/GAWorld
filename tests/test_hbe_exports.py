"""Logical exports are complete, atomic, and recoverable."""

import csv
import json
import subprocess
import sys
from collections import defaultdict

import pytest

from gaworld.human_behavior.envelope import normalized_events
from gaworld.human_behavior.runtime import run


def test_ledger_and_projection_conserve_actual_intervals(tmp_path):
    path = tmp_path / "run"
    manifest = run(path, agents=2, days=2, seed=21)
    ledger = [json.loads(line) for line in (path / "ledger.jsonl").read_text().splitlines()]
    by_event = defaultdict(int)
    for row in ledger:
        if row["entry_kind"] != "opening":
            by_event[row["event_id"]] += row["balance_delta_minor"]
    assert by_event and all(value == 0 for value in by_event.values())
    with (path / "trajectory_15min.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    total = defaultdict(int)
    for row in rows:
        total[row["agent_id"]] += int(row["duration_s"])
        assert 0 < int(row["duration_s"]) <= 900
    assert dict(total) == {"a0000": 172800, "a0001": 172800}
    assert manifest["artifacts"]["ledger"] == "ledger.jsonl"
    assert manifest["artifacts"]["trajectory"] == "trajectory_15min.csv"
    comparison = json.loads((path / manifest["artifacts"]["time_use"]).read_text())
    assert all(row["weekend_days"] == 0 for row in comparison["rows"])
    assert "全国时间利用调查" in (path / "report.md").read_text()
    assert not list(path.glob("*.tmp"))


@pytest.mark.parametrize("point", ["before_commit", "after_commit", "export_row"])
def test_full_runtime_fault_resume_matches_reference(tmp_path, point):
    from gaworld.human_behavior.storage import Store

    source, recovered, reference = (tmp_path / name for name in ("source", "recovered", "reference"))
    script = """
import os, sys
from gaworld.human_behavior.runtime import run
from gaworld.human_behavior import exports
from gaworld.human_behavior.storage import Store
original = Store.commit
count = 0
export_count = 0
def fault(p):
    global export_count
    if p == 'export_row':
        export_count += 1
        if export_count < 20: return
    if p == sys.argv[2]: os._exit(77)
def commit(self, *args, **kwargs):
    global count
    count += 1
    if count == 15: kwargs['fault'] = fault
    return original(self, *args, **kwargs)
Store.commit = commit
if sys.argv[2] == 'export_row': exports.fault = fault
run(sys.argv[1], agents=2, days=2, seed=21)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(source), point], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 77, result.stderr
    assert json.loads((source / "manifest.json").read_text())["status"] == "running"
    from gaworld.human_behavior.capabilities import dependency_manifest

    left = json.loads((source / "dependencies.json").read_text())["packages"]
    right = dependency_manifest()["packages"]
    assert left == right, {
        k: (left.get(k), right.get(k)) for k in left.keys() | right.keys() if left.get(k) != right.get(k)
    }
    resumed = subprocess.run(
        [
            sys.executable,
            "-m",
            "gaworld.human_behavior",
            "resume",
            "--run",
            str(source),
            "--output",
            str(recovered),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    run(reference, agents=2, days=2, seed=21)
    with Store(recovered / "state.sqlite") as a, Store(reference / "state.sqlite") as b:
        assert a.snapshot() == b.snapshot()
        assert normalized_events(a.events()) == normalized_events(b.events())
    for name in ("ledger.jsonl", "episodes.jsonl", "trajectory_15min.csv", "time_use.json"):
        assert (recovered / name).read_bytes() == (reference / name).read_bytes()
