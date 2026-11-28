"""Published checkpoints, corruption refusal and real process fault windows."""

import json
import subprocess
import sys

import pytest

from gaworld.human_behavior.envelope import normalized_events


def test_automatic_checkpoint_retention_and_resume_identity(tmp_path):
    from gaworld.human_behavior.runtime import resume, run
    from gaworld.human_behavior.storage import Store

    config = {"simulation": {"agents": 2, "days": 2, "checkpoint_every_events": 30}}
    source, dest = tmp_path / "source", tmp_path / "dest"
    manifest = run(source, config=config)
    index = json.loads((source / "checkpoints" / "index.json").read_text())
    assert len(index["checkpoints"]) == 2
    assert len(list((source / "checkpoints").glob("*.sqlite"))) == 2
    latest = index["checkpoints"][-1]
    assert latest["reason"] == "completed"
    assert latest["run_id"] == manifest["run_id"]
    assert latest["sim_time_s"] == 172800
    result = resume(source, dest)
    assert result["source_commit_index"] == latest["commit_index"]
    assert result["source_checkpoint"]["sha256"] == latest["sha256"]
    with Store(source / "state.sqlite") as a, Store(dest / "state.sqlite") as b:
        assert normalized_events(a.events()) == normalized_events(b.events())
        assert a.snapshot() == b.snapshot()


def test_corrupt_published_checkpoint_refuses_resume(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.runtime import resume, run

    source, dest = tmp_path / "source", tmp_path / "dest"
    run(source, agents=1, days=1)
    index = json.loads((source / "checkpoints" / "index.json").read_text())
    checkpoint = source / "checkpoints" / index["checkpoints"][-1]["file"]
    with checkpoint.open("ab") as handle:
        handle.write(b"corrupt")
    with pytest.raises(HBEError, match="CORRUPT_CHECKPOINT"):
        resume(source, dest)
    assert not dest.exists()


@pytest.mark.parametrize(
    "point",
    [
        "before_checkpoint_replace",
        "after_checkpoint_replace",
        "before_checkpoint_index",
        "after_checkpoint_index",
    ],
)
def test_checkpoint_crash_does_not_lose_committed_tail(tmp_path, point):
    from gaworld.human_behavior.runtime import run
    from gaworld.human_behavior.storage import Store

    source, recovered, reference = [tmp_path / name for name in ("source", "recovered", "reference")]
    config = {"simulation": {"agents": 2, "days": 1, "checkpoint_every_events": 5}}
    script = """
import json, os, sys
from gaworld.human_behavior import checkpoints
from gaworld.human_behavior.runtime import run
original = checkpoints.create_checkpoint
calls = 0
def crashing(*args, **kwargs):
    global calls
    calls += 1
    def fault(point):
        if calls == 2 and point == sys.argv[2]: os._exit(77)
    return original(*args, **kwargs, fault=fault)
checkpoints.create_checkpoint = crashing
run(sys.argv[1], config=json.loads(sys.argv[3]))
"""
    crash = subprocess.run(
        [sys.executable, "-c", script, str(source), point, json.dumps(config)], capture_output=True, text=True
    )
    assert crash.returncode == 77, crash.stderr
    result = subprocess.run(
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
    )
    assert result.returncode == 0, result.stdout + result.stderr
    recovered_manifest = json.loads((recovered / "manifest.json").read_text())
    assert recovered_manifest["source_checkpoint"] is not None
    if point != "after_checkpoint_index":
        assert (
            recovered_manifest["source_checkpoint"]["commit_index"]
            < recovered_manifest["source_commit_index"]
        )
    run(reference, config=config)
    with Store(recovered / "state.sqlite") as a, Store(reference / "state.sqlite") as b:
        assert a.snapshot() == b.snapshot()
        assert normalized_events(a.events()) == normalized_events(b.events())


@pytest.mark.parametrize("kind", ["state_root", "entity_hash", "checkpoint_index"])
def test_resume_rejects_corrupt_persistent_metadata(tmp_path, kind):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.runtime import resume, run
    from gaworld.human_behavior.storage import Store

    source, dest = tmp_path / "source", tmp_path / "dest"
    run(source, agents=1, days=1)
    if kind == "checkpoint_index":
        (source / "checkpoints" / "index.json").write_text('{"schema_version":1,"checkpoints":null}')
    else:
        with Store(source / "state.sqlite") as store:
            if kind == "state_root":
                store.db.execute("UPDATE state_root SET value='bad'")
            else:
                store.db.execute("UPDATE entities SET hash='bad' WHERE id='meta:time'")
    with pytest.raises(HBEError, match="CORRUPT"):
        resume(source, dest)
    assert not dest.exists()


@pytest.mark.parametrize("day_checkpoints,expected", [(True, 2), (False, 1)])
def test_daily_checkpoint_schedule_does_not_add_behavior_events(tmp_path, day_checkpoints, expected):
    from gaworld.human_behavior.runtime import run

    path = tmp_path / "run"
    run(path, config={"simulation": {"agents": 1, "days": 2, "checkpoint_at_day_boundary": day_checkpoints}})
    rows = json.loads((path / "checkpoints" / "index.json").read_text())["checkpoints"]
    assert len(rows) == expected
    if day_checkpoints:
        assert rows[0]["reason"] == "day_boundary"
        assert rows[0]["sim_time_s"] == 86400
    assert rows[-1]["reason"] == "completed"
    assert not any(
        "Checkpoint" in json.loads(line)["event_type"]
        for line in (path / "events.jsonl").read_text().splitlines()
    )
