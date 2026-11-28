"""Compatibility checks precede exact or metric equality comparisons."""

from __future__ import annotations

import json
from itertools import zip_longest
from pathlib import Path

from .contracts import HBEError, digest
from .cross_engine import compare_declared as compare_declared
from .envelope import EVENT_SCHEMA_VERSION, normalized_events
from .quality_gate import frozen_gate


def manifest_for_comparison(directory: Path) -> dict:
    manifest = json.loads((directory / "manifest.json").read_text())
    if (
        manifest.get("schema_version"),
        manifest.get("engine_mode"),
        manifest.get("event_schema_version"),
    ) != (1, "hbe", EVENT_SCHEMA_VERSION):
        raise HBEError("VERSION_MISMATCH", "unsupported comparison schema or engine")
    for key in ("mechanism_version", "code_fingerprint", "config_hash", "input_hash"):
        if not isinstance(manifest.get(key), str) or not manifest[key]:
            raise HBEError("VERSION_MISMATCH", f"missing {key}")
    for filename, key in (("config.resolved.json", "config_hash"), ("fixture.json", "input_hash")):
        if digest(json.loads((directory / filename).read_text())) != manifest[key]:
            raise HBEError("VERSION_MISMATCH", f"frozen {key} differs")
    gate = frozen_gate(directory)
    fixture_gate = json.loads((directory / "fixture.json").read_text()).get("meta:quality_gate", {})
    if fixture_gate.get("hash") != digest(gate) or fixture_gate.get("definition") != gate:
        raise HBEError("VERSION_MISMATCH", "gate snapshot differs from frozen fixture")
    return manifest


def compare(left: str, right: str, mode: str) -> dict:
    first, second = Path(left), Path(right)
    a, b = manifest_for_comparison(first), manifest_for_comparison(second)
    fields = [
        "schema_version",
        "engine_mode",
        "event_schema_version",
        "mechanism_version",
        "code_fingerprint",
        "config_hash",
        "quality_gate_hash",
        "metric_schema_version",
        "comparability_epoch",
        "capability_manifest_hash",
        "dependency_lock_hash",
    ]
    if mode == "exact":
        fields.append("input_hash")
    for key in fields:
        if a[key] != b[key]:
            raise HBEError("VERSION_MISMATCH", f"incompatible {key}")
    filename = "state_final.json" if mode == "exact" else "metrics.json"
    equal = json.loads((first / filename).read_text()) == json.loads((second / filename).read_text())
    if mode == "exact":
        with (first / "events.jsonl").open() as x, (second / "events.jsonl").open() as y:
            equal = equal and all(
                row_a is not None
                and row_b is not None
                and normalized_events([json.loads(row_a)]) == normalized_events([json.loads(row_b)])
                for row_a, row_b in zip_longest(x, y)
            )
    return {"valid": equal, "compatible": True, "mode": mode, "empirical_status": "pending"}
