"""Dashboard-owned synthetic runs; filesystem locations never come from clients."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from gaworld.accounts import context, ownership, policy, usage
from gaworld.apps import runs
from gaworld.kernel import proclive
from gaworld.worlds import paths as world_paths

from .config import resolve as preflight
from .contracts import HBEError
from .storage import atomic_json

ARTIFACTS = {
    "p3": ("p3.json", "application/json"),
    "p2": ("p2.json", "application/json"),
    "needs": ("needs.json", "application/json"),
    "model_requests": ("model_requests.json", "application/json"),
    "model_responses": ("model_responses.json", "application/json"),
    "manifest": ("manifest.json", "application/json"),
    "metrics": ("metrics.json", "application/json"),
    "validation": ("validation.json", "application/json"),
    "performance": ("performance.json", "application/json"),
    "report": ("report.md", "text/markdown; charset=utf-8"),
    "episodes": ("episodes.jsonl", "application/x-ndjson"),
    "decisions": ("decisions.jsonl", "application/x-ndjson"),
    "ledger": ("ledger.jsonl", "application/x-ndjson"),
    "receipts": ("receipts.jsonl", "application/x-ndjson"),
    "reservations": ("reservations.jsonl", "application/x-ndjson"),
    "trajectory": ("trajectory_15min.csv", "text/csv; charset=utf-8"),
    "profiles": ("profiles.json", "application/json"),
    "households": ("households.json", "application/json"),
    "obligations": ("obligations.json", "application/json"),
    "parameters": ("parameters.json", "application/json"),
    "provenance": ("provenance.json", "application/json"),
    "capabilities": ("capabilities.json", "application/json"),
}


def root() -> Path:
    return Path(world_paths.run_root()).resolve() / "human_behavior"


def world_id() -> str:
    return str((context.WORLD.get() or {}).get("id", "default"))


def location(job_id: object) -> Path:
    if not isinstance(job_id, str) or re.fullmatch(r"[0-9a-f]{32}", job_id) is None:
        raise HBEError("NOT_FOUND", "run not found")
    base = root()
    path = base / job_id
    if base.is_symlink() or path.is_symlink() or path.resolve().parent != base:
        raise HBEError("NOT_FOUND", "run not found")
    return path


def read_json(path: Path) -> dict[str, Any]:
    if path.is_symlink():
        raise HBEError("NOT_FOUND", "artifact not found")
    return json.loads(path.read_text(encoding="utf-8"))


def owned_job(job_id: object) -> tuple[Path, dict[str, Any]]:
    path = location(job_id)
    try:
        job = read_json(path / "job.json")
    except FileNotFoundError as exc:
        raise HBEError("NOT_FOUND", "run not found") from exc
    if job.get("world_id") != world_id() or not ownership.visible(job):
        raise HBEError("NOT_FOUND", "run not found")
    return path, job


def require_write() -> None:
    user = context.USER.get()
    if user is not None and not policy.allows(user, "world", context.WORLD.get()):
        raise HBEError("FORBIDDEN", "only the world's owner may manage runs")


def worker_alive(path: Path) -> bool:
    try:
        pid = read_json(path / "process.json")["pid"]
    except (FileNotFoundError, KeyError):
        return False
    command = proclive.process_command(pid)
    return (
        command is not None
        and "gaworld.human_behavior.worker" in command
        and str(path / "job.json") in command
    )


def foreign_pid() -> int | None:
    """Detect a worker left by a dashboard crash before admitting another run."""
    base = root()
    if base.is_symlink():
        return None
    for path in base.glob("*/job.json"):
        if not path.parent.is_symlink() and worker_alive(path.parent):
            return int(read_json(path.parent / "process.json")["pid"])
    return None


def status(job_id: object) -> dict[str, Any]:
    path, job = owned_job(job_id)
    result = {key: job[key] for key in ("id", "run_id", "world_id", "submitted_at", "kind")}
    result.update({key: job[key] for key in ("owner_id", "owner") if key in job})
    pointer = path.parent / "lineages" / f"{job['run_id']}.json"
    result["current_attempt_id"] = read_json(pointer)["current_attempt_id"] if pointer.exists() else None
    with runs._RUNS_LOCK:
        queued = any(entry["payload"].get("hbe_id") == job["id"] for entry in runs.RUN_QUEUE)
        state = runs.run_state()
        own = state.get("managed_worker_id") == job["id"]
        proc = state.get("process") if own else None
        if queued:
            phase = "queued"
        elif own and state.get("starting"):
            phase = "starting"
        elif (proc is not None and proc.poll() is None) or (proc is None and worker_alive(path)):
            phase = "running"
        elif (path / "outcome.json").exists():
            return result | read_json(path / "outcome.json")
        elif (path / "result" / "manifest.json").exists():
            phase = read_json(path / "result" / "manifest.json").get("status", "interrupted")
            if phase == "running":
                phase = "interrupted"
        else:
            phase = "cancelled"
    return result | {"status": phase, "empirical_status": "pending"}


def list_runs() -> list[dict[str, Any]]:
    if root().is_symlink():
        return []
    result = []
    for path in root().glob("*/job.json"):
        try:
            result.append(status(path.parent.name))
        except HBEError as exc:
            if exc.code != "NOT_FOUND":
                raise
    return sorted(result, key=lambda job: job["submitted_at"], reverse=True)


def _observe(proc: subprocess.Popen, path: Path) -> None:
    code = proc.wait()
    with runs._RUNS_LOCK:
        if not (path / "outcome.json").exists():
            atomic_json(
                path / "outcome.json",
                {"status": "interrupted", "returncode": code, "empirical_status": "pending"},
            )


def launch(state: dict, payload: dict) -> None:
    path, job = owned_job(payload["hbe_id"])
    env = os.environ.copy()
    for name, value in ((usage.ENV_USER, job.get("owner_id")), (usage.ENV_WORLD, job.get("world_id"))):
        if value is None:
            env.pop(name, None)
        else:
            env[name] = str(value)
    try:
        with runs._RUNS_LOCK, (path / "worker.log").open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [sys.executable, "-m", "gaworld.human_behavior.worker", str(path / "job.json")],
                cwd=world_paths.REPO_ROOT,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            state.update(
                process=proc,
                managed_worker_id=payload["hbe_id"],
                run_id="",
                started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                log_path=str(path / "worker.log"),
                started_by=runs.limited_user_id(),
            )
            atomic_json(path / "process.json", {"pid": proc.pid})
            ownership.spawn(_observe, proc, path, name=f"hbe-{payload['hbe_id']}")
    except Exception:
        atomic_json(path / "outcome.json", {"status": "failed", "failure_code": "LAUNCH_FAILED"})
        raise


def submit(payload: dict, *, recovery: bool = False) -> dict[str, Any]:
    require_write()
    allowed = {"id"} if recovery else {"config", "disruption"}
    if set(payload) - allowed:
        raise HBEError("CONFIG_INVALID", "unknown request fields")
    source = None
    if recovery:
        source, original = owned_job(payload.get("id"))
        if status(original["id"])["status"] in {"queued", "starting", "running"}:
            raise HBEError("RUN_BUSY", "source is still active")
        if not (source / "result" / "state.sqlite").is_file():
            raise HBEError("RUN_BUSY", "source has no committed state to recover")
        config, disruption = original["config"], original["disruption"]
    else:
        config, disruption = preflight(payload.get("config")), payload.get("disruption", True)
        if type(disruption) is not bool:
            raise HBEError("CONFIG_INVALID", "disruption must be boolean")
    llm = config["llm"]
    if llm["provider"] == "ollama" and llm["base_url"] != "http://localhost:11434":
        raise HBEError("CONFIG_INVALID", "dashboard model requests use the local Ollama endpoint")
    simulation = config["simulation"]
    if simulation["checkpoint_every_events"] < 1000:
        raise HBEError("CONFIG_INVALID", "dashboard checkpoints require at least 1000 events between backups")
    if (
        simulation["agents"] > 1000
        or simulation["days"] > 365
        or simulation["agents"] * simulation["days"] > 30000
    ):
        raise HBEError("CONFIG_INVALID", "dashboard synthetic limit: 1000 agents, 365 days, 30000 agent-days")
    with runs._RUNS_LOCK:
        state = runs.run_state()
        proc = state.get("process")
        if (
            state.get("starting")
            or (proc and proc.poll() is None)
            or runs.queue_position() is not None
            or runs.foreign_simulator_pid()
        ):
            raise runs.RunConflict("Simulation is already running or queued")
        job_id = uuid.uuid4().hex
        path = location(job_id)
        path.mkdir(parents=True, exist_ok=False)
        job = {
            "id": job_id,
            "run_id": original["run_id"] if recovery else uuid.uuid4().hex,
            "world_id": world_id(),
            "submitted_at": time.time(),
            "kind": "synthetic",
            **ownership.stamp(),
            "config": config,
            "disruption": disruption,
            "source_id": original["id"] if recovery else None,
            "supervisor_pid": os.getpid(),
        }
        # An admin resuming a member's run preserves its original ownership.
        if recovery:
            for key in ("owner_id", "owner"):
                if key in original:
                    job[key] = original[key]
                else:
                    job.pop(key, None)
        atomic_json(path / "job.json", job)
        runs.start_managed({"hbe_id": job_id}, launch, worker_id=job_id)
        return status(job_id)


def stop(job_id: object) -> dict[str, Any]:
    require_write()
    path, job = owned_job(job_id)
    with runs._RUNS_LOCK:
        for entry in list(runs.RUN_QUEUE):
            if entry["payload"].get("hbe_id") == job["id"]:
                runs.RUN_QUEUE.remove(entry)
                atomic_json(path / "outcome.json", {"status": "cancelled", "empirical_status": "pending"})
                return status(job_id)
        state = runs.run_state()
        if state.get("managed_worker_id") == job["id"]:
            if state.get("starting"):
                raise HBEError("RUN_BUSY", "worker is starting; retry stop")
            proc = state.get("process")
            if proc is not None and proc.poll() is None:
                proc.terminate()
                return status(job_id) | {"stop_requested": True}
        if worker_alive(path):
            proclive.terminate(read_json(path / "process.json")["pid"])
            return status(job_id) | {"stop_requested": True}
        return status(job_id)


def artifact(job_id: object, name: object) -> tuple[bytes, str, str]:
    path, _job = owned_job(job_id)
    if not isinstance(name, str) or name not in ARTIFACTS:
        raise HBEError("NOT_FOUND", "artifact not found")
    filename, media_type = ARTIFACTS[name]
    result = path / "result"
    target = result / filename
    if result.is_symlink() or target.is_symlink() or not target.is_file():
        raise HBEError("NOT_FOUND", "artifact not available")
    return target.read_bytes(), media_type, filename
