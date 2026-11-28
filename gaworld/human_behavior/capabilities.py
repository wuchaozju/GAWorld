"""Versioned capability inventory and frozen execution environment metadata."""

from __future__ import annotations

import ast
import hashlib
import importlib.metadata
import platform
import site
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .contracts import digest


def capability_manifest(config: dict | None = None) -> dict:
    source = Path(__file__).resolve().parents[1] / "plugins/__init__.py"
    tree = ast.parse(source.read_text())
    imported = {
        alias.asname or alias.name: (node.module, alias.name)
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.name.endswith("Plugin")
    }
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    excluded = [
        {
            "module": module,
            "class": name,
            "status": "excluded",
            "read_fields": None,
            "write_fields": None,
            "reason": "no HBE transactional adapter; setup is prohibited",
        }
        for local, (module, name) in sorted(imported.items())
        if local in called and name != "HumanBehaviorPlugin"
    ]
    result: dict[str, Any] = {
        "schema_version": 1,
        "version": "hbe-capabilities-v1",
        "engine_mode": "hbe",
        "authority": "SQLite WAL FULL; single WorldExecutor writer",
        "clock": "gaworld.kernel.Clock.advance_seconds",
        "enabled": [
            {
                "id": "human_behavior",
                "read_fields": ["own-state", "public-environment"],
                "write_fields": [
                    "entities",
                    "ledger-reservations",
                    "queue",
                    "commit-log",
                    "projection-cursors",
                ],
                "effects": "atomic transaction + idempotency",
                "network": False,
                "model_calls": False,
            }
        ],
        "excluded": excluded,
        "third_party_entry_points": "disabled",
        "configured_plugins_and_hooks": "rejected before setup",
        "disabled_modules": ["needs", "social_interaction", "learning", "llm"],
    }
    if config is not None:
        for name, enabled in (
            ("social_interaction", config["social"]["enabled"]),
            ("learning", config["learning"]["enabled"]),
            ("needs", config["needs"]["enabled"]),
            ("llm", config["llm"]["provider"] != "none"),
        ):
            if enabled:
                result["disabled_modules"].remove(name)
        result["enabled"][0]["network"] = config["llm"]["provider"] != "none"
        result["enabled"][0]["model_calls"] = config["llm"]["provider"] != "none"
    return result


def dependency_manifest() -> dict:
    root = Path(__file__).resolve().parents[2]
    versions = {
        distribution.metadata["Name"].lower(): distribution.version
        for distribution in importlib.metadata.distributions(
            path=sorted({*site.getsitepackages(), site.getusersitepackages()})
        )
        if "Name" in distribution.metadata
    }
    return {
        "schema_version": 1,
        "kind": "resolved-runtime-version-snapshot",
        "packages": dict(sorted(versions.items())),
        "requirements_sha256": hashlib.sha256((root / "requirements.txt").read_bytes()).hexdigest(),
        "limitations": "exact runtime versions frozen; platform wheel hashes are not available",
    }


def runtime_metadata(config: dict | None = None) -> tuple[dict, dict, dict]:
    from gaworld.core.comparability import CURRENT_EPOCH

    capabilities = capability_manifest(config)
    dependencies = dependency_manifest()
    return (
        {
            "created_at": datetime.now(UTC).isoformat(),
            "metric_schema_version": 1,
            "capability_manifest_hash": digest(capabilities),
            "dependency_lock_hash": digest(dependencies),
            "comparability_epoch": CURRENT_EPOCH,
            "machine": {
                "system": platform.system(),
                "release": platform.release(),
                "machine": platform.machine(),
                "python": platform.python_version(),
            },
            "rng_algorithm": "Python MT19937 seeded by SHA256 purpose/agent/time keys",
            "model": {"provider": "none", "digest": None, "status": "disabled"},
        },
        capabilities,
        dependencies,
    )
