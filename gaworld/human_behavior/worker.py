"""Internal dashboard worker. Its descriptor is created by the trusted service."""

from __future__ import annotations

import json
import logging
import os
import signal
import sqlite3
import sys
from contextlib import nullcontext
from pathlib import Path

from .mobile_compute import VERSION, Desk, close_attempt
from .runtime import atomic_json, resume, run


def mobile_inbox(path):
    try:
        return Desk(path, timeout=0.15)
    except sqlite3.Error:
        logging.getLogger(__name__).warning("Mobile inbox unavailable, running on the server")
        return nullcontext()


def mobile_report(path, job, desk):
    report = {
        "mode": job["mobile_mode"],
        "rule_version": job.get("mobile_rule_version", VERSION),
        "server_bundle_sha256": job.get("mobile_bundle_sha256"),
        "counts": None,
        "scope": "Device-proposal transport is independent of model request accounting.",
    }
    if desk is not None:
        try:
            close_attempt(path, desk)
            report["counts"] = dict(desk.db.execute("SELECT state,count(*) FROM tasks GROUP BY state"))
        except sqlite3.Error:
            pass
    return report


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
    if job.get("mobile_mode"):
        identity["mobile_mode"] = job["mobile_mode"]

    def stop_requested() -> bool:
        return stopped or os.getppid() != parent

    try:
        if job["source_id"] is not None:
            source = path.parent / job["source_id"]
            manifest = resume(
                source / "result",
                path / "result",
                identity=identity,
                stop_requested=stop_requested,
            )
            inherited = manifest.get("source_mobile_compute")
            if inherited and inherited.get("counts") is None:
                original = json.loads((source / "job.json").read_text())
                if original.get("mobile_mode"):
                    with mobile_inbox(source) as desk:
                        manifest["source_mobile_compute"] = mobile_report(source, original, desk)
                    atomic_json(path / "result/manifest.json", manifest)
        else:
            with mobile_inbox(path) if job.get("mobile_mode") else nullcontext() as desk:
                try:
                    manifest = run(
                        path / "result",
                        config=job["config"],
                        disruption=job["disruption"],
                        identity=identity,
                        stop_requested=stop_requested,
                        mobile_desk=desk,
                    )
                finally:
                    manifest_file = path / "result/manifest.json"
                    if job.get("mobile_mode") and manifest_file.is_file():
                        record = json.loads(manifest_file.read_text())
                        record["mobile_compute"] = mobile_report(path, job, desk)
                        atomic_json(path / "result/mobile_compute.json", record["mobile_compute"])
                        atomic_json(manifest_file, record)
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
