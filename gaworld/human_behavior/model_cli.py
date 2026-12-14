"""Explicit local probe and bounded real-model smoke; never installs models."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from .config import resolve
from .fixture import build_fixture
from .model import ModelClient, install
from .model_transport import inspect_model
from .routing import feasible_candidates
from .runtime import assemble
from .storage import Store, atomic_json


def probe(config: dict, output: str | Path | None = None) -> dict:
    directory = Path(output) if output else Path("output/hbe-probes") / uuid.uuid4().hex
    directory.mkdir(parents=True, exist_ok=False)
    inspected = inspect_model(config)
    result: dict[str, Any] = {
        "valid": False,
        "status": "blocked",
        "model_requests": 0,
        "evidence_path": str(directory.resolve()),
        **inspected,
    }
    if inspected["identity"]["status"] != "ready":
        atomic_json(directory / "probe.json", result)
        return result
    state = build_fixture(1, 1, config["simulation"]["seed"])
    install(state, inspected["identity"])
    with Store.create(directory / "state.sqlite", state) as store:
        ctx, executor = assemble(store, directory)
        try:
            observation = executor.observe("a0000")
            rows = feasible_candidates(executor, observation, None)
            selected = ModelClient(executor, config).choose(observation, rows)
            result.update(
                valid=selected["choice"] is not None,
                status="passed" if selected["choice"] else "blocked",
                model_requests=store.get("meta:model")["requests"],
                selection=selected,
            )
        finally:
            ctx.recorder.close()
    atomic_json(directory / "probe.json", result)
    return result


def smoke(output: str | Path, *, model: str | None = None, request_cap: int = 20) -> dict:
    if not 3 <= request_cap <= 20:
        raise ValueError("Ollama smoke budget must be between 3 and 20")
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    config = resolve(
        {
            "simulation": {"agents": 5, "days": 2},
            "needs": {"enabled": True},
            "decision": {"enabled": True, "threshold": 0.0},
            "llm": {
                "provider": "ollama",
                **({"model": model} if model is not None else {}),
                "max_requests_per_run": request_cap - 2,
                "record_responses": True,
            },
        }
    )
    result: dict[str, Any] = {
        "valid": False,
        "suite": "ollama",
        "status": "blocked",
        "request_cap_including_probe": request_cap,
        "wall_timeout_s": 600,
        "model_incremental_value": "blocked",
        "empirical_status": "pending",
    }
    result["probe"] = probe(config, directory / "probe")
    if result["probe"]["valid"]:
        config_path = directory / "config.json"
        atomic_json(config_path, config)
        with (directory / "run.log").open("w") as log:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "gaworld.human_behavior",
                    "run",
                    "--config",
                    str(config_path.resolve()),
                    "--output",
                    str((directory / "run").resolve()),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                process.wait(timeout=max(1, 600 - (time.monotonic() - started)))
                result["exit_code"] = process.returncode
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
                process.wait()
                result["reason"] = "SMOKE_TIMEOUT"
        if process.returncode != 0:
            result.update(status="failed", exit_code=process.returncode)
            result.setdefault("reason", "RUN_FAILED")
        elif (directory / "run" / "p2.json").is_file():
            p2 = json.loads((directory / "run" / "p2.json").read_text())
            with Store(directory / "run" / "state.sqlite") as store:
                committed = sum(
                    event["event_type"] == "ActionStarted"
                    and event["payload"].get("intent", {}).get("decision_mode") == "llm"
                    for event in store.events()
                )
            result.update(
                real_model_committed_actions=committed,
                total_model_requests=p2["reserved_requests"] + result["probe"]["model_requests"],
                program_evidence=p2,
            )
            result["valid"] = bool(
                p2["valid"]
                and committed
                and p2["model_identity"] == result["probe"]["identity"]
                and result["total_model_requests"] <= request_cap
                and time.monotonic() - started < 600
            )
            result["status"] = "passed" if result["valid"] else "failed"
            result["model_incremental_value"] = "not_evaluated"
    result["elapsed_s"] = time.monotonic() - started
    atomic_json(directory / "result.json", result)
    return result
