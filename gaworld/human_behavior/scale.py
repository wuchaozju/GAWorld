"""Same-machine P3 size curve using the normal durable offline execution path."""

from __future__ import annotations

import json
import math
import platform
import shutil
import sqlite3
import subprocess
import sys
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

from .checkpoints import KEEP
from .config import resolve
from .contracts import HBEError, digest
from .inputs import load_config
from .quality_gate import load_gate
from .runtime import code_fingerprint
from .storage import atomic_json

PILOTS = ((12, 1), (48, 1), (48, 2))
TARGET = (1000, 30)
FREE_RESERVE = 1024**3
ROOT = Path(__file__).resolve().parents[2]


def available_bytes(directory: Path) -> int:
    return shutil.disk_usage(directory).free


def projected_free_bytes(pilots: list[dict], agents: int, days: int) -> int:
    """Budget for the target generation, not the previous pilots retained on disk."""
    # The very first small pilot has no same-build sample. Keep a runtime disk guard active.
    if not pilots:
        return FREE_RESERVE
    largest_rate = max(
        max(
            pilot["sampled_peak_bytes"],
            # Live SQLite, retained snapshots, and one being published before older ones are pruned.
            (KEEP + 2) * pilot["db_bytes"] + pilot["noncheckpoint_nondb_bytes"],
        )
        / (pilot["agents"] * pilot["days"])
        for pilot in pilots
    )
    return FREE_RESERVE + math.ceil(1.25 * largest_rate * agents * days)


def _footprint(directory: Path) -> tuple[int, int, int]:
    total, db, other = 0, 0, 0
    for path in directory.rglob("*"):
        try:
            if not path.is_file():
                continue
            size = path.stat().st_size
        except FileNotFoundError:
            continue  # An atomic export or checkpoint completed during sampling.
        total += size
        if path == directory / "state.sqlite":
            db = size
        elif directory / "checkpoints" not in path.parents:
            other += size
    return total, db, other


def _measure(directory: Path, row: dict, config: dict, report: dict) -> None:
    name = f"{row['agents']}x{row['days']}"
    run_dir = directory / name
    config_path, audit_path = directory / f"{name}-config.json", directory / f"{name}-network.json"
    atomic_json(config_path, config)
    command = [
        sys.executable,
        "-m",
        "gaworld.human_behavior.benchmark_worker",
        str(audit_path),
        "--config",
        str(config_path),
        "--agents",
        str(row["agents"]),
        "--days",
        str(row["days"]),
        "--seed",
        str(report["seed"]),
        "--output",
        str(run_dir),
    ]
    started = time.monotonic()
    row.update(status="running", launched=True, config_hash=digest(config), sampled_peak_bytes=0)
    atomic_json(directory / "scale.json", report)
    with (
        (directory / f"{name}.log").open("w") as log,
        subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT) as child,
    ):
        try:
            while child.poll() is None:
                if available_bytes(directory) < FREE_RESERVE:
                    row["status"] = "blocked_disk"
                    break
                row["sampled_peak_bytes"] = max(row["sampled_peak_bytes"], _footprint(run_dir)[0])
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        row["exit_code"] = child.returncode
    row["child_wall_s"] = time.monotonic() - started
    retained, db, other = _footprint(run_dir)
    row.update(retained_bytes=retained, db_bytes=db, noncheckpoint_nondb_bytes=other)
    row["sampled_peak_bytes"] = max(retained, row["sampled_peak_bytes"])
    if row["status"] == "blocked_disk":
        return
    if row["exit_code"] != 0:
        raise HBEError("BENCHMARK_CHILD_FAILED", f"inspect {name}.log")
    manifest = json.loads((run_dir / "manifest.json").read_text())
    checks = json.loads((run_dir / "validation.json").read_text())
    performance = json.loads((run_dir / "performance.json").read_text())
    network = json.loads(audit_path.read_text())
    routing = json.loads((run_dir / "p2.json").read_text())
    if (
        manifest["code_fingerprint"] != report["code_fingerprint"]
        or manifest["quality_gate_hash"] != report["quality_gate_hash"]
        or manifest["config_hash"] != digest(config)
        or json.loads((run_dir / "config.resolved.json").read_text()) != config
        or report.get("dependency_lock_hash", manifest["dependency_lock_hash"])
        != manifest["dependency_lock_hash"]
        or (checks["metrics"]["agents"], checks["metrics"]["days"]) != (row["agents"], row["days"])
    ):
        raise HBEError("VERSION_MISMATCH", f"{name}: resolved run identity differs from scale protocol")
    report["dependency_lock_hash"] = manifest["dependency_lock_hash"]
    if not (
        checks["valid"]
        and checks["quality_passed"]
        and routing["valid"]
        and manifest["status"] == "completed"
        and network["socket_attempts"] == network["model_attempts"] == performance["model_requests"] == 0
    ):
        raise HBEError("SCALE_VALIDATION_FAILED", name)
    with sqlite3.connect((run_dir / "state.sqlite").as_uri() + "?mode=ro", uri=True) as db_conn:
        events = db_conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0]
    row.update(
        status="completed",
        run_id=manifest["run_id"],
        input_hash=manifest["input_hash"],
        elapsed_s=performance["elapsed_s"],
        rss_bytes=performance["peak_rss_bytes"],
        events=events,
        decisions=routing["routing_decisions"],
        model_requests=performance["model_requests"],
        decision_modes=routing["decision_modes"],
        request_statuses=routing["request_statuses"],
        events_per_second=None if not row["child_wall_s"] else events / row["child_wall_s"],
        socket_attempts=network["socket_attempts"],
        model_attempts=network["model_attempts"],
    )


def run_scale(output: str | Path, *, seed: int, config_path: str | Path | None = None) -> dict[str, Any]:
    path = Path(config_path) if config_path else ROOT / "configs/hbe_p3_full.yaml"
    config = resolve(load_config(str(path), environment=False))
    if config["llm"]["provider"] != "none" or not all(
        config[key]["enabled"] for key in ("social", "learning", "subsidy", "needs", "decision")
    ):
        raise HBEError(
            "CONFIG_INVALID", "scale requires needs, decision, social, learning, subsidy and provider none"
        )
    directory = Path(output).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {
        "schema_version": 1,
        "suite": "scale",
        "target": {"agents": TARGET[0], "days": TARGET[1]},
        "status": "running",
        "valid": False,
        "runs": [],
        "seed": seed,
        "empirical_status": "pending",
        "code_fingerprint": code_fingerprint(),
        "quality_gate_hash": digest(load_gate()),
        "machine": {
            "system": platform.system(),
            "release": platform.release(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
        },
        "disk_preflight": {
            "free_reserve_bytes": FREE_RESERVE,
            "margin": 1.25,
            "checkpoint_copies_including_live_and_incoming": KEEP + 2,
            "method": "Largest pilot bytes per person-day scaled to next size; include retained exports, SQLite and checkpoint publication, or sampled peak, whichever is larger. Estimate only.",
        },
    }
    pilots: list[dict] = []
    for agents, days in (*PILOTS, TARGET):
        required = projected_free_bytes(pilots, agents, days)
        free = available_bytes(directory)
        row: dict[str, Any] = {
            "agents": agents,
            "days": days,
            "launched": False,
            "available_before_bytes": free,
            "estimated_required_free_bytes": required,
        }
        report["runs"].append(row)
        if free < required:
            row["status"] = report["status"] = "blocked_disk"
            break
        settings = deepcopy(config)
        settings["simulation"].update(agents=agents, days=days, seed=seed)
        try:
            _measure(directory, row, settings, report)
        except (HBEError, OSError, ValueError, KeyError, sqlite3.Error) as exc:
            row.update(status="failed", error=str(exc))
            report["status"] = "failed"
            break
        if row["status"] != "completed":
            report["status"] = row["status"]
            break
        pilots.append(row)
        atomic_json(directory / "scale.json", report)
    else:
        report.update(valid=True, status="completed")
    atomic_json(directory / "scale.json", report)
    return report
