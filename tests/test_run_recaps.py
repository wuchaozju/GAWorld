"""End-of-process summaries stay tied to the launching world and resident run."""

import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.request import urlopen

import pytest

from gaworld.accounts import context, ownership
from gaworld.apps import cluster_api, runs
from gaworld.apps.dashboard_server import DashboardHandler


class Simulator:
    """Model the child's atomic handoff separately from its exit."""

    def __init__(self, command, *, env, **kwargs):
        assert command[-1] == "run"
        self.path = Path(env["GAWORLD_RECAP_PATH"])
        self.code = None

    def write(self, **result):
        self.path.write_text(json.dumps(result), encoding="utf-8")

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        assert self.code is not None
        return self.code

    def terminate(self):
        self.code = -15


@pytest.fixture
def waiters(monkeypatch, tmp_path):
    """Hold callbacks to exercise both orders of watcher and polling deterministically."""
    callbacks = []
    log = str(tmp_path / "run.log")
    monkeypatch.setattr(runs.paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(runs.paths, "RUN_LOG_PATH", log)
    monkeypatch.setattr(runs, "RUN_STATE", {"process": None, "log_path": log})
    monkeypatch.setattr(runs, "WORLD_RUNS", {})
    monkeypatch.setattr(runs, "RUN_QUEUE", [])
    monkeypatch.setattr(runs, "subprocess", SimpleNamespace(Popen=Simulator, STDOUT=-2))
    monkeypatch.setattr(runs.accounts, "enabled_store", lambda root: None)
    monkeypatch.delenv("GAWORLD_DASHBOARD_TOKEN", raising=False)
    monkeypatch.setattr(runs, "simulation_env", lambda **kwargs: {})
    monkeypatch.setattr(runs, "validate_launch_config", lambda *args, **kwargs: None)
    monkeypatch.setattr(runs, "foreign_simulator_pid", lambda: None)
    monkeypatch.setattr(runs, "check_agent_ids_against_city", lambda: None)
    monkeypatch.setattr(cluster_api, "prepare_run", lambda *args: None)
    config = {"city": "river-city", "agent_ids": [2, 7], "sim_days": 3}
    monkeypatch.setattr(runs.paths, "effective_config", lambda: config.copy())
    monkeypatch.setattr(ownership, "spawn", lambda fn, *, name: callbacks.append(fn))
    world = context.WORLD.set(None)
    user = context.USER.set(None)
    try:
        yield callbacks
    finally:
        context.WORLD.reset(world)
        context.USER.reset(user)


def test_recap_waits_for_exit_and_is_collected_once(waiters):
    start = runs.start_simulation({})
    process = runs.run_state()["process"]
    process.write(days=3, residents=2, complete=True, events=[{"title": "入职"}])
    assert start["simulation_id"] and start["running"]
    assert not runs.run_status()["recaps"]
    assert process.path.exists()
    process.code = 0
    waiters.pop()()  # The watcher can capture the result with no open browser.
    assert not process.path.exists()
    status = runs.run_status()
    assert not status["running"] and status["returncode"] == 0
    (recap,) = status["recaps"]
    assert recap["id"] == start["simulation_id"]
    assert recap["outcome"] == "completed"
    assert recap["requested_days"] == 3 and recap["requested_residents"] == 2
    assert recap["city"] == "river-city"
    assert recap["elapsed_seconds"] >= 0
    assert recap["summary"]["events"] == [{"title": "入职"}]
    assert runs.run_status()["recaps"] == [recap]
    assert runs.run_status(recap_after=recap["id"])["recaps"] == []


def test_successive_runs_between_polls_keep_separate_results(waiters):
    first = runs.start_simulation({})
    a = runs.run_state()["process"]
    a.write(days=1)
    a.code = 0
    second = runs.start_simulation({})
    b = runs.run_state()["process"]
    assert a.path != b.path
    assert not a.path.exists()
    assert first["simulation_id"] != second["simulation_id"]
    b.write(days=2)
    waiters[0]()  # Delayed previous watcher cannot consume the new run's file.
    assert b.path.exists()
    b.code = 0
    previous, current = runs.run_status()["recaps"]
    waiters[1]()
    assert previous["id"] == first["simulation_id"] and previous["summary"]["days"] == 1
    assert current["id"] == second["simulation_id"] and current["summary"]["days"] == 2
    assert runs.run_status(recap_after=previous["id"])["recaps"] == [current]
    assert runs.run_status(recap_after="unknown")["recaps"] == [previous, current]


def test_stop_includes_only_the_last_settled_period_and_queue_cancel_is_not_a_stop(waiters):
    runs.start_simulation({})
    process = runs.run_state()["process"]
    process.write(days=1, complete=False)
    temporary = process.path.with_suffix(".json.tmp")
    temporary.write_bytes(b"{")
    status = runs.stop_simulation()
    assert status["stopped"] and not temporary.exists()
    (stopped,) = status["recaps"]
    assert stopped["outcome"] == "stopped"
    assert stopped["returncode"] == -15
    assert stopped["summary"] == {"days": 1, "complete": False}
    runs.start_simulation({})
    runs.run_state()["process"].code = 0
    runs.RUN_QUEUE.append({"world_id": runs.queue_key()})
    _, completed = runs.stop_simulation()["recaps"]
    assert completed["outcome"] == "completed"
    assert completed["summary"] is None
    assert not runs.RUN_QUEUE


@pytest.mark.parametrize("data", [None, b"{", b"[]", b'{"days":NaN}', b" " * 100_000 + b"{}"])
def test_failed_child_without_usable_summary_does_not_reuse_previous_data(waiters, data):
    runs.start_simulation({})
    previous = runs.run_state()["process"]
    previous.write(days=3, residents=2)
    previous.code = 0
    start = runs.start_simulation({})
    process = runs.run_state()["process"]
    if data is not None:
        process.path.write_bytes(data)
    process.code = 2
    old, failed = runs.run_status()["recaps"]
    assert old["summary"]["days"] == 3
    assert failed["id"] == start["simulation_id"]
    assert failed["outcome"] == "failed" and failed["returncode"] == 2
    assert failed["summary"] is None
    assert not process.path.exists()


def test_recap_history_is_bounded_and_survives_a_stale_cursor(waiters):
    ids = []
    for _ in range(10):
        ids.append(runs.start_simulation({})["simulation_id"])
        runs.run_state()["process"].code = 0
    results = runs.run_status(recap_after=ids[0])["recaps"]
    assert [record["id"] for record in results] == ids[-8:]


def test_summary_scope_follows_world_and_requesting_member(waiters, tmp_path):
    context.WORLD.set({"id": "waaaaaaaa"})
    context.USER.set({"id": 3, "role": "member"})
    own = runs.start_simulation({})
    process = runs.run_state()["process"]
    assert process.path.is_relative_to(tmp_path.resolve() / "output" / "worlds" / "waaaaaaaa")
    process.write(days=2)
    process.code = 0
    # First poll is from someone else. Ownership must stay with the launcher.
    context.USER.set({"id": 4, "role": "member"})
    other = runs.run_status(recap_only=True)
    assert not other["recaps"] and other["recap_scope"] != own["recap_scope"]
    context.USER.set({"id": 3, "role": "member"})
    (record,) = runs.run_status()["recaps"]
    assert record["owner_id"] == 3
    context.USER.set({"id": 1, "role": "admin"})
    assert runs.run_status()["recaps"] == [record]
    context.WORLD.set({"id": "wbbbbbbbb"})
    assert not runs.run_status()["recaps"]


def test_http_recap_only_skips_log_reads_and_accepts_a_cursor(waiters, monkeypatch):
    start = runs.start_simulation({})
    process = runs.run_state()["process"]
    process.write(days=3)
    process.code = 0
    monkeypatch.setattr(runs, "run_log_slice", lambda *args: pytest.fail("unexpected log read"))
    with ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/api/run/status?recap_only=true"
            with urlopen(url, timeout=5) as response:
                first = json.load(response)
            assert "log_tail" not in first and "log_path" not in first
            assert first["recaps"][0]["summary"]["days"] == 3
            with urlopen(url + "&recap_after=" + start["simulation_id"], timeout=5) as response:
                assert json.load(response)["recaps"] == []
        finally:
            server.shutdown()
            thread.join(timeout=5)
