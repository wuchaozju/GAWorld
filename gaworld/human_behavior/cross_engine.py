"""Declared operational comparison with a versioned legacy manifest adapter.

This adapter does not infer legacy episodes or equate behavioral mechanisms.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from .contracts import HBEError, digest

ADAPTER = "hbe-legacy-operations-v1"
UNITS = {"model_requests": "requests", "elapsed_wall_s": "seconds", "agents": "persons", "days": "days"}


def read_metrics(source: str) -> tuple[dict, dict]:
    path = Path(source)
    if path.is_dir():
        manifest = json.loads((path / "manifest.json").read_text())
        if manifest.get("engine_mode") != "hbe" or manifest.get("metric_schema_version") != 1:
            raise HBEError("VERSION_MISMATCH", "HBE operational metrics schema")
        performance = json.loads((path / "performance.json").read_text())
        metrics = json.loads((path / "metrics.json").read_text())
        values = {
            "model_requests": performance.get("model_requests"),
            "elapsed_wall_s": performance.get("elapsed_s"),
            "agents": metrics.get("agents"),
            "days": metrics.get("days"),
        }
        identity = {
            "engine": "hbe",
            "config_hash": manifest.get("config_hash"),
            "run_id": manifest.get("run_id"),
        }
    else:
        manifest = json.loads(path.read_text())
        if (
            manifest.get("schema_version") != 1
            or manifest.get("engine_mode", "legacy") != "legacy"
            or not isinstance(manifest.get("config"), dict)
        ):
            raise HBEError("VERSION_MISMATCH", "legacy manifest schema")
        run = manifest.get("run", {})
        ids = run.get("agent_ids")
        values = {
            "model_requests": manifest.get("llm", {}).get("requests"),
            "elapsed_wall_s": manifest.get("duration_s"),
            "agents": len(ids) if isinstance(ids, list) and ids else None,
            "days": run.get("sim_days"),
        }
        identity = {
            "engine": "legacy",
            "config_hash": digest(manifest["config"]),
            "run_id": manifest.get("run_id"),
        }
    for key, value in values.items():
        if value is not None and (type(value) not in {int, float} or not math.isfinite(value) or value < 0):
            raise HBEError("DATA_INVALID", f"invalid {key}")
    if not identity["run_id"] or not identity["config_hash"]:
        raise HBEError("VERSION_MISMATCH", "missing comparison identity")
    return identity, values


def compare_declared(left: str, right: str, declaration: dict) -> dict:
    if (
        not isinstance(declaration, dict)
        or declaration.get("schema_version") != 1
        or declaration.get("adapter") != ADAPTER
        or declaration.get("purpose") != "preregistered_engine_ablation"
    ):
        raise HBEError("CONFIG_INVALID", "explicit versioned cross-engine declaration required")
    a, x = read_metrics(left)
    b, y = read_metrics(right)
    if declaration.get("allowed_engine_pair") != [a["engine"], b["engine"]] or declaration.get(
        "config_hashes"
    ) != [a["config_hash"], b["config_hash"]]:
        raise HBEError("VERSION_MISMATCH", "undeclared engine/config difference")
    requested = declaration.get("metrics")
    if not isinstance(requested, list) or not requested or any(not isinstance(k, str) for k in requested):
        raise HBEError("CONFIG_INVALID", "declare metrics by name")
    rows = {}
    for metric in requested:
        if metric not in UNITS or x.get(metric) is None or y.get(metric) is None:
            rows[metric] = {
                "status": "not_evaluated",
                "reason": "no shared adapter semantics or source value",
            }
        else:
            rows[metric] = {
                "status": "evaluated",
                "unit": UNITS[metric],
                "left": x[metric],
                "right": y[metric],
                "delta": x[metric] - y[metric],
            }
    return {
        "valid": True,
        "mode": "declared",
        "adapter": ADAPTER,
        "declaration_hash": digest(declaration),
        "left": a,
        "right": b,
        "metrics": rows,
        "pooling_allowed": False,
        "empirical_status": "pending",
        "limitations": [
            "operational metrics only; no behavioral-fidelity inference",
            "elapsed wall time includes engine-specific overhead",
            "declaration content is recorded; preregistration timing is not independently certified",
        ],
    }
