"""World-scoped HBE service admission and actual subprocess recovery."""

import contextvars
import json
import time

import pytest

from gaworld.accounts import context, policy
from gaworld.apps import runs, world_paths

FOREIGN_SIMULATOR_PID = runs.foreign_simulator_pid


@pytest.fixture
def service(tmp_path, monkeypatch):
    from gaworld.apps import hbe_api

    monkeypatch.setattr(
        world_paths, "run_root", lambda: str(tmp_path / ((context.WORLD.get() or {}).get("id", "default")))
    )
    monkeypatch.setattr(runs, "RUN_STATE", {"process": None})
    monkeypatch.setattr(runs, "WORLD_RUNS", {})
    monkeypatch.setattr(runs, "RUN_QUEUE", [])
    monkeypatch.setattr(runs, "ensure_dispatcher", lambda: None)
    monkeypatch.setattr(runs, "foreign_simulator_pid", lambda: None)
    monkeypatch.setattr(runs.accounts, "enabled_store", lambda root: None)
    user = context.USER.set({"id": "alice", "nickname": "Alice", "role": "member"})
    world = context.WORLD.set({"id": "waaaaaaaa", "owner_id": "alice"})
    yield hbe_api
    runs.stop_all_simulations()
    context.WORLD.reset(world)
    context.USER.reset(user)


def start(service, **extra):
    return service.handle_post(
        "/api/hbe/start", {"config": {"simulation": {"agents": 2, "days": 1}}, **extra}
    )


def wait(service, job_id):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        body, status = service.handle_get("/api/hbe/run", {"id": [job_id]})
        assert status == 200
        if body["status"] not in {"starting", "running", "queued"}:
            return body
        time.sleep(0.02)
    pytest.fail("HBE worker did not finish")


def test_actual_worker_identity_download_and_resume(service):
    body, status = start(service)
    assert status == 202, body
    result = wait(service, body["id"])
    assert result["status"] == "completed", result
    assert result["owner_id"] == "alice"
    assert result["world_id"] == "waaaaaaaa"
    artifact, code = service.handle_get("/api/hbe/download", {"id": [body["id"]], "artifact": ["manifest"]})
    assert code == 200
    manifest = json.loads(artifact.content)
    assert manifest["owner_id"] == "alice"
    assert manifest["execution_context"] == "dashboard"
    assert manifest["world_id"] == "waaaaaaaa"
    recovered, code = service.handle_post("/api/hbe/resume", {"id": body["id"]})
    assert code == 202, recovered
    assert recovered["id"] != body["id"]
    assert wait(service, recovered["id"])["status"] == "completed"
    second, _ = service.handle_get("/api/hbe/download", {"id": [recovered["id"]], "artifact": ["manifest"]})
    assert json.loads(second.content)["run_id"] == manifest["run_id"]
    assert (
        service.handle_get("/api/hbe/run", {"id": [body["id"]]})[0]["current_attempt_id"] == recovered["id"]
    )


def test_private_and_cross_world_reads_and_writes(service, monkeypatch):
    monkeypatch.setattr(runs, "gate_open", lambda *args: False)
    body, code = start(service)
    assert code == 202
    context.USER.set({"id": "bob", "role": "member"})
    assert service.handle_get("/api/hbe/runs", {})[0]["runs"] == []
    for path in ("/api/hbe/run", "/api/hbe/download"):
        assert service.handle_get(path, {"id": [body["id"]], "artifact": ["manifest"]})[1] == 404
    assert service.handle_post("/api/hbe/stop", {"id": body["id"]})[1] == 403
    context.WORLD.set({"id": "wbbbbbbbb", "owner_id": "bob"})
    assert service.handle_post("/api/hbe/resume", {"id": body["id"]})[1] == 404
    assert service.handle_get("/api/hbe/runs", {})[0]["runs"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {"output": "/tmp/escape"},
        {"owner_id": "bob"},
        {"config": {"llm": {"provider": "ollama"}}},
        {"disruption": "false"},
        {"config": {"simulation": {"agents": 100001}}},
        {"config": {"simulation": {"checkpoint_every_events": 1}}},
    ],
)
def test_rejects_caller_paths_identity_unsupported_and_unbounded_jobs(service, payload):
    assert service.handle_post("/api/hbe/start", payload)[1] == 400
    assert service.handle_get("/api/hbe/runs", {})[0]["runs"] == []


def test_shared_queue_context_cancellation_and_legacy_conflict(service, monkeypatch):
    monkeypatch.setattr(runs, "gate_open", lambda *args: False)
    body, code = start(service)
    assert code == 202
    assert body["status"] == "queued"
    assert len(runs.RUN_QUEUE) == 1
    entry = runs.RUN_QUEUE[0]
    assert entry["context"].get(context.USER)["id"] == "alice"
    with pytest.raises(runs.RunConflict):
        runs.start_simulation({})
    assert start(service)[1] == 409
    assert service.handle_post("/api/hbe/stop", {"id": body["id"]})[1] == 200
    assert not runs.RUN_QUEUE
    assert wait(service, body["id"])["status"] == "cancelled"
    assert service.handle_post("/api/hbe/resume", {"id": body["id"]})[1] == 409


def test_queued_callback_launches_in_owner_world(service, monkeypatch):
    monkeypatch.setattr(runs, "gate_open", lambda *args: False)
    body, _ = start(service)
    entry = runs.RUN_QUEUE.pop()
    entry["context"].run(runs.reserve, "alice")
    contextvars.Context().run(entry["context"].run, runs.launch_queued, entry)
    assert wait(service, body["id"])["status"] == "completed"


def test_member_write_policy_and_no_model_quota():
    for endpoint in ("/api/hbe/start", "/api/hbe/stop", "/api/hbe/resume"):
        assert policy.required("POST", endpoint) == "world"
        assert not policy.quota_gated(endpoint)


def test_stop_committed_state_then_resume(service):
    from pathlib import Path

    from gaworld.human_behavior import service as backend
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.runtime import resume

    body, code = service.handle_post("/api/hbe/start", {"config": {"simulation": {"agents": 20, "days": 2}}})
    assert code == 202
    folder = backend.location(body["id"]) / "result"
    deadline = time.monotonic() + 10
    while not (folder / "state.sqlite").exists() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert (folder / "state.sqlite").exists()
    stopped, code = service.handle_post("/api/hbe/stop", {"id": body["id"]})
    assert code == 200, stopped
    assert wait(service, body["id"])["status"] == "interrupted"
    with pytest.raises(HBEError, match="IDENTITY_MISMATCH"):
        resume(folder, Path(folder.parent) / "unauthorized")
    next_attempt, code = service.handle_post("/api/hbe/resume", {"id": body["id"]})
    assert code == 202
    assert wait(service, next_attempt["id"])["status"] == "completed"
    artifact, code = service.handle_get(
        "/api/hbe/download", {"id": [next_attempt["id"]], "artifact": ["manifest"]}
    )
    assert code == 200
    assert "failure_code" not in json.loads(artifact.content)


def test_path_traversal_and_symlink_artifacts(service, monkeypatch, tmp_path):
    from gaworld.human_behavior import service as backend

    monkeypatch.setattr(runs, "gate_open", lambda *args: False)
    body, _ = start(service)
    for job_id in ("../outside", "", None):
        assert service.handle_get("/api/hbe/run", {"id": [job_id]})[1] == 404
    assert (
        service.handle_get("/api/hbe/download", {"id": [body["id"]], "artifact": ["../../job.json"]})[1]
        == 404
    )
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "manifest.json").write_text('"secret"')
    (backend.location(body["id"]) / "result").symlink_to(outside, target_is_directory=True)
    assert service.handle_get("/api/hbe/download", {"id": [body["id"]], "artifact": ["manifest"]})[1] == 404


def test_real_admission_counts_hbe_against_global_and_user_caps(service, monkeypatch):
    from types import SimpleNamespace

    store = SimpleNamespace(
        get_setting=lambda key, default: {"max_concurrent_runs": 1, "max_runs_per_user": 1}.get(key, default)
    )
    monkeypatch.setattr(runs.accounts, "enabled_store", lambda root: store)
    monkeypatch.setattr(runs.parallel_runner, "live_simulations", lambda: 0)
    runs.WORLD_RUNS["wcccccccc"] = {"starting": True, "started_by": "alice"}
    body, code = start(service)
    assert code == 202 and body["status"] == "queued"
    assert not runs.gate_open(store, "bob")
    runs.WORLD_RUNS["wcccccccc"]["starting"] = False
    assert runs.gate_open(store, "alice")


def test_foreign_hbe_blocks_legacy_admission(service, monkeypatch):
    from gaworld.human_behavior import service as backend
    from gaworld.kernel import remote

    monkeypatch.setattr(remote, "is_running", lambda data: False)
    monkeypatch.setattr(backend, "foreign_pid", lambda: 43210)
    assert FOREIGN_SIMULATOR_PID() == 43210


def test_completed_hbe_cannot_stop_later_legacy_run(service):
    from types import SimpleNamespace

    body, _ = start(service)
    assert wait(service, body["id"])["status"] == "completed"
    state = runs.reserve("alice")
    terminated = []
    state.update(
        process=SimpleNamespace(
            poll=lambda: None, terminate=lambda: terminated.append(True), wait=lambda **kw: 0
        ),
        starting=False,
    )
    assert service.handle_get("/api/hbe/run", {"id": [body["id"]]})[0]["status"] == "completed"
    assert service.handle_post("/api/hbe/stop", {"id": body["id"]})[0]["status"] == "completed"
    assert not terminated
    state["process"] = None


def test_dispatch_reservation_reports_starting_not_cancelled(service, monkeypatch):
    monkeypatch.setattr(runs, "gate_open", lambda *args: False)
    body, _ = start(service)
    entry = runs.RUN_QUEUE.pop()
    entry["context"].run(runs.reserve, "alice", worker_id=entry["worker_id"])
    assert service.handle_get("/api/hbe/run", {"id": [body["id"]]})[0]["status"] == "starting"
    assert service.handle_post("/api/hbe/stop", {"id": body["id"]})[1] == 409
    entry["context"].run(runs.launch_queued, entry)
    assert wait(service, body["id"])["status"] == "completed"


def test_worker_receives_trusted_owner_and_world(service, monkeypatch):
    from gaworld.human_behavior import service as backend

    original = backend.subprocess.Popen
    observed = []

    def capture(*args, **kwargs):
        observed.append((kwargs["env"]["GAWORLD_USER_ID"], kwargs["env"]["GAWORLD_WORLD_ID"]))
        return original(*args, **kwargs)

    monkeypatch.setattr(backend.subprocess, "Popen", capture)
    body, status = start(service)
    assert status == 202
    assert wait(service, body["id"])["status"] == "completed"
    assert observed == [("alice", "waaaaaaaa")]


def test_mobile_interruption_and_server_only_recovery_keep_source_evidence(service):
    from gaworld.human_behavior import service as jobs

    def start_job():
        return service.handle_post(
            "/api/hbe/start",
            {
                "config": {"simulation": {"agents": 12, "days": 2}},
                "mobile": {"mode": "trusted", "agents": ["a0000"]},
            },
        )

    job, code = start_job()
    assert code == 202
    path = jobs.location(job["id"])
    deadline = time.monotonic() + 10
    while not (path / "result/state.sqlite").exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert service.handle_post("/api/hbe/stop", {"id": job["id"]})[1] == 200
    assert wait(service, job["id"])["status"] == "interrupted"
    report = json.loads((path / "result/mobile_compute.json").read_text())
    assert report["mode"] == "trusted" and isinstance(report["counts"], dict)
    # A killed worker can leave exactly the admission marker and no final report.
    (path / "result/mobile_compute.json").unlink()
    manifest_file = path / "result/manifest.json"
    manifest = json.loads(manifest_file.read_text())
    manifest["mobile_compute"]["counts"] = None
    manifest_file.write_text(json.dumps(manifest))
    recovered, code = service.handle_post("/api/hbe/resume", {"id": job["id"]})
    assert code == 202 and wait(service, recovered["id"])["status"] == "completed"
    published = json.loads((jobs.location(recovered["id"]) / "result/manifest.json").read_text())
    assert "mobile_compute" not in published
    assert published["source_mobile_compute"]["counts"] == report["counts"]
