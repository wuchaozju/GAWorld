"""Internal dashboard worker. Its descriptor is created by the trusted service."""

from __future__ import annotations

import json
import os
import signal
import sys
from pathlib import Path

from .runtime import atomic_json, resume, run


def main(descriptor: str) -> int:
    path = Path(descriptor).resolve().parent
    job = json.loads((path / "job.json").read_text())
    parent = job["supervisor_pid"]
    stopped = False

    def request_stop(_signum: int, _frame: object) -> None:
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    identity = {key: job.get(key) for key in ("run_id", "world_id", "owner_id")}
    identity["execution_context"] = "dashboard"

    def stop_requested() -> bool:
        return stopped or os.getppid() != parent

    try:
        if job["source_id"] is not None:
            manifest = resume(
                path.parent / job["source_id"] / "result",
                path / "result",
                identity=identity,
                stop_requested=stop_requested,
            )
        else:
            manifest = run(
                path / "result",
                config=job["config"],
                disruption=job["disruption"],
                identity=identity,
                stop_requested=stop_requested,
            )
        if manifest["status"] == "completed":
            lineages = path.parent / "lineages"
            lineages.mkdir(exist_ok=True)
            atomic_json(lineages / f"{job['run_id']}.json", {"current_attempt_id": job["id"]})
        outcome = {
            "status": manifest["status"],
            "empirical_status": "pending",
            "returncode": 0 if manifest["status"] == "completed" else 5,
        }
    except Exception as exc:
        code = getattr(exc, "code", type(exc).__name__)
        outcome = {
            "status": "interrupted" if code == "RUN_STOPPED" else "failed",
            "failure_code": code,
            "empirical_status": "pending",
            "returncode": 1,
        }
    atomic_json(path / "outcome.json", outcome)
    return outcome["returncode"]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
