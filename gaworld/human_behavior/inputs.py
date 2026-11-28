"""Portable frozen fixture files and safe JSON/YAML configuration loading."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .contracts import HBEError, digest, validate_entity
from .fixture import build_fixture
from .schemas import validate_references
from .storage import atomic_json


def load_config(path: str | None, *, environment: bool = True) -> dict:
    value = {}
    if path:
        source = Path(path)
        if not source.is_file():
            raise HBEError("DATA_UNAVAILABLE", "configuration file not found")
        if source.suffix.lower() in {".yaml", ".yml"}:
            try:
                import yaml
            except ImportError as exc:
                raise HBEError("DEPENDENCY_UNAVAILABLE", "PyYAML is required for YAML input") from exc

            class UniqueLoader(yaml.SafeLoader):
                pass

            def mapping(loader: Any, node: Any, deep: bool = False) -> dict:
                result = {}
                for key_node, value_node in node.value:
                    key = loader.construct_object(key_node, deep=deep)
                    if not isinstance(key, str) or key in result:
                        raise HBEError("CONFIG_INVALID", "duplicate or non-string YAML key")
                    result[key] = loader.construct_object(value_node, deep=deep)
                return result

            UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
            try:
                value = yaml.load(source.read_text(), Loader=UniqueLoader)
            except yaml.YAMLError as exc:
                raise HBEError("CONFIG_INVALID", "invalid YAML configuration") from exc
        else:

            def unique(pairs: list[tuple[str, Any]]) -> dict:
                result = {}
                for key, item in pairs:
                    if key in result:
                        raise HBEError("CONFIG_INVALID", "duplicate JSON key")
                    result[key] = item
                return result

            try:
                value = json.loads(source.read_text(), object_pairs_hook=unique)
            except json.JSONDecodeError as exc:
                raise HBEError("CONFIG_INVALID", "invalid JSON configuration") from exc
    if not isinstance(value, dict):
        raise HBEError("CONFIG_INVALID", "configuration must be an object")
    if environment:
        for field in ("agents", "days", "seed"):
            raw = os.environ.get(f"GAWORLD_HBE_{field.upper()}")
            if raw is not None:
                try:
                    number = int(raw)
                except ValueError as exc:
                    raise HBEError("CONFIG_INVALID", f"invalid environment {field}") from exc
                simulation = value.setdefault("simulation", {})
                if not isinstance(simulation, dict):
                    raise HBEError("CONFIG_INVALID", "simulation must be an object")
                simulation[field] = number
    return value


def build_files(
    directory: str | Path,
    *,
    agents: int,
    days: int,
    seed: int,
    scenario: str = "commute_disruption",
    csv_path: str | None = None,
) -> dict:
    if scenario != "commute_disruption":
        raise HBEError("UNSUPPORTED_FEATURE", "unknown fixture scenario")
    if csv_path:
        from .population import import_population

        state, audit = import_population(csv_path, days=days, seed=seed)
    else:
        state, audit = (
            build_fixture(agents, days, seed),
            {"kind": "synthetic", "license": "CC0 generated input"},
        )
    validate_fixture(state)
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=False)
    manifest = {
        "schema_version": 1,
        "hash": digest(state),
        "kind": "legacy-adapted" if csv_path else "synthetic",
        "fixture_version": state["meta:simulation"]["fixture_version"],
        "audit": audit,
    }
    atomic_json(target / "fixture.json", state)
    atomic_json(target / "input_manifest.json", manifest)
    return {"valid": True, "fixture": str(target.resolve()), "hash": manifest["hash"]}


def validate_fixture(state: object) -> dict:
    if not isinstance(state, dict):
        raise HBEError("DATA_INVALID", "fixture must be an entity mapping")
    for key, value in state.items():
        validate_entity(key, value)
    validate_references(state, state.__contains__, lambda: state.items(), state.__getitem__)
    if "meta:simulation" not in state or "meta:quality_gate" not in state:
        raise HBEError("DATA_INVALID", "missing simulation/gate")
    return state


def load_fixture(directory: str | Path) -> tuple[dict, dict]:
    directory = Path(directory)
    if not (directory / "fixture.json").is_file():
        raise HBEError("DATA_UNAVAILABLE", "fixture is unavailable")
    state = validate_fixture(json.loads((directory / "fixture.json").read_text()))
    manifest = json.loads((directory / "input_manifest.json").read_text())
    if manifest.get("hash") != digest(state):
        raise HBEError("DATA_INVALID", "fixture checksum differs")
    return state, manifest
