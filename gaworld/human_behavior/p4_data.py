"""Permission-checked local dataset preparation and partition-specific readers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import ACTIVITIES, HBEError, canonical, digest, integer
from .p4_diary import normalize

SPLITS = ("calibration", "validation", "test")
VERSION = "hbe-survey-normalization-v2"
_HEX = re.compile(r"[0-9a-f]{64}")
_TEXT = (
    "dataset_id",
    "version",
    "source_ref",
    "retrieved_at",
    "sensitivity",
    "geographic_population_scope",
    "time_scope",
    "sampling_design",
    "weights",
    "retention_policy",
    "split_id",
    "limitations",
    "timezone",
)


def _hash(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _json(raw: bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict:
        result: dict = {}
        for k, v in pairs:
            if k in result:
                raise HBEError("DATA_INVALID", "duplicate JSON field")
            result[k] = v
        return result

    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise HBEError("DATA_INVALID", "invalid dataset JSON") from exc


def _bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise HBEError("DATA_UNAVAILABLE", "required local data file missing") from exc
    except OSError as exc:
        raise HBEError("DATA_INVALID", "required local data file unreadable") from exc


def _authorize(value: object) -> dict:
    if not isinstance(value, dict):
        raise HBEError("DATA_INVALID", "registry entry must be an object")
    uses = value.get("allowed_uses")
    if (
        value.get("approval_status") != "approved"
        or not isinstance(uses, list)
        or not all(isinstance(use, str) for use in uses)
        or not set(SPLITS) <= set(uses)
        or not isinstance(value.get("license_or_permission_ref"), str)
        or not value["license_or_permission_ref"].strip()
    ):
        raise HBEError(
            "DATA_UNAUTHORIZED", "approval, permission reference and authorized study uses required"
        )
    for k in _TEXT:
        if not isinstance(value.get(k), str) or not value[k].strip():
            raise HBEError("DATA_INVALID", f"invalid registry field {k}")
    for k in ("redistribution_allowed", "contains_personal_data", "synthetic"):
        if type(value.get(k)) is not bool:
            raise HBEError("DATA_INVALID", f"invalid registry field {k}")
    if value["synthetic"] and value["contains_personal_data"]:
        raise HBEError("DATA_INVALID", "personal data must not be labeled synthetic")
    if value.get("kind") not in ("diary", "aggregate"):
        raise HBEError("DATA_INVALID", "unsupported observation type")
    if not isinstance(value.get("checksum"), str) or not _HEX.fullmatch(value["checksum"]):
        raise HBEError("DATA_INVALID", "expected SHA256 of source bytes")
    mapping = value.get("activity_mapping", {})
    if not isinstance(mapping, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v in ACTIVITIES for k, v in mapping.items()
    ):
        raise HBEError("DATA_INVALID", "invalid activity mapping")
    try:
        ZoneInfo(value["timezone"])
        retrieved = datetime.fromisoformat(value["retrieved_at"])
        if retrieved.utcoffset() is None:
            raise ValueError
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise HBEError("DATA_INVALID", "invalid registry timezone or retrieval timestamp") from exc
    fields = set(_TEXT) | {
        "approval_status",
        "allowed_uses",
        "license_or_permission_ref",
        "checksum",
        "kind",
        "redistribution_allowed",
        "contains_personal_data",
        "synthetic",
        "activity_mapping",
    }
    return {key: item for key, item in value.items() if key in fields}


def _write(directory: Path, name: str, payload: object) -> str:
    raw = (canonical(payload) + "\n").encode()
    with os.fdopen(os.open(directory / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(raw)
    return _hash(raw)


def _partition(groups: set[str], registry: dict, seed: int) -> dict[str, str]:
    ordered = sorted(groups, key=lambda g: (digest([registry["split_id"], seed, g]), g))
    # Keep three independent samples whenever there are at least three groups.
    # A single observed reference group remains one calibration table.
    n = len(ordered)
    held = max(1, round(n * 0.2)) if n >= 3 else 0
    stop = n - held - (held if n >= 3 else int(n == 2))
    return {
        group: ("calibration" if i < stop else "validation" if i < n - held else "test")
        for i, group in enumerate(ordered)
    }


def prepare(registry: Path, source: Path, output: Path, *, seed: int = 21) -> dict:
    """Authorize before source access. Only checked and minified records enter the prepared bundle."""
    integer(seed, "split seed", None)
    info = _authorize(_json(_bytes(Path(registry))))
    raw = _bytes(Path(source))
    if _hash(raw) != info["checksum"]:
        raise HBEError("DATA_INVALID", "source checksum differs from approved registry entry")
    observations, quarantine = normalize(raw, info)
    assignment = _partition({g for g, _ in observations}, info, seed)
    grouped: dict[str, list[dict]] = {k: [] for k in SPLITS}
    for group, row in observations:
        grouped[assignment[group]].append(row | {"group_id": group} if info["kind"] == "diary" else row)
    directory = Path(output)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        registry_checksum = _write(directory, "registry.json", info)
        splits = {}
        for name in SPLITS:
            group_ids = sorted(g for g in assignment if assignment[g] == name)
            rows = sorted(grouped[name], key=canonical)
            splits[name] = {
                "rows": len(rows),
                "groups": len(group_ids),
                "sha256": _write(directory, name + ".json", rows),
                "group_sha256": _write(directory, name + ".groups.json", group_ids),
            }
        discarded = _write(directory, "quarantine.json", quarantine)
        result = {
            "normalization_version": VERSION,
            "dataset_id": info["dataset_id"],
            "version": info["version"],
            "kind": info["kind"],
            "synthetic": info["synthetic"],
            "sensitivity": info["sensitivity"],
            "redistribution_allowed": info["redistribution_allowed"],
            "contains_personal_data": info["contains_personal_data"],
            "allowed_uses": info["allowed_uses"],
            "source_checksum": info["checksum"],
            "registry_checksum": registry_checksum,
            "split_id": info["split_id"],
            "seed": seed,
            "splits": splits,
            "quarantined_items": len(quarantine),
            "quarantine_sha256": discarded,
            "valid": bool(observations),
            "empirical_status": "pending",
        }
        result["manifest_checksum"] = digest(result)
        # The manifest is the publication marker. A partial run has no readable prepared dataset.
        _write(directory, ".manifest.tmp", result)
        (directory / ".manifest.tmp").rename(directory / "manifest.json")
        return result
    except BaseException:
        shutil.rmtree(directory)
        raise


def read_metadata(directory: Path) -> dict:
    """Check the frozen permission record and split manifest, without touching any split rows."""
    directory = Path(directory)
    if (directory / "withdrawn.json").exists():
        raise HBEError("DATA_UNAUTHORIZED", "prepared dataset withdrawn")
    registry_bytes = _bytes(directory / "registry.json")
    info = _authorize(_json(registry_bytes))
    manifest = _json(_bytes(directory / "manifest.json"))
    if not isinstance(manifest, dict) or manifest.get("manifest_checksum") != digest(
        {k: v for k, v in manifest.items() if k != "manifest_checksum"}
    ):
        raise HBEError("DATA_INVALID", "prepared manifest checksum differs")
    if (
        manifest.get("normalization_version") != VERSION
        or _hash(registry_bytes) != manifest.get("registry_checksum")
        or manifest.get("source_checksum") != info["checksum"]
        or any(
            manifest.get(k) != info[k]
            for k in (
                "dataset_id",
                "version",
                "kind",
                "synthetic",
                "allowed_uses",
                "split_id",
                "sensitivity",
                "redistribution_allowed",
                "contains_personal_data",
            )
        )
    ):
        raise HBEError("DATA_INVALID", "prepared registry identity differs")
    splits = manifest.get("splits")
    if not isinstance(splits, dict) or set(splits) != set(SPLITS):
        raise HBEError("DATA_INVALID", "unknown split membership")
    for item in splits.values():
        if (
            not isinstance(item, dict)
            or any(type(item.get(k)) is not int or item[k] < 0 for k in ("rows", "groups"))
            or any(
                not isinstance(item.get(k), str) or not _HEX.fullmatch(item[k])
                for k in ("sha256", "group_sha256")
            )
        ):
            raise HBEError("DATA_INVALID", "invalid partition descriptor")
    return manifest


def read_split(directory: Path, name: str, *, expected_manifest: str | None = None) -> list[dict]:
    if name not in SPLITS:
        raise HBEError("DATA_INVALID", "unknown partition")
    directory = Path(directory)
    metadata = read_metadata(directory)
    if expected_manifest is not None and expected_manifest != metadata["manifest_checksum"]:
        raise HBEError("IDENTITY_MISMATCH", "prepared partition belongs to a different dataset release")
    if not metadata["valid"]:
        raise HBEError("DATA_INVALID", "no usable observations; inspect quarantine reasons")
    descriptor = metadata["splits"][name]
    raw = _bytes(directory / f"{name}.json")
    membership = _bytes(directory / f"{name}.groups.json")
    if _hash(raw) != descriptor["sha256"] or _hash(membership) != descriptor["group_sha256"]:
        raise HBEError("DATA_INVALID", "partition checksum differs")
    result, groups = _json(raw), _json(membership)
    if (
        not isinstance(result, list)
        or len(result) != descriptor["rows"]
        or not all(isinstance(r, dict) for r in result)
        or not isinstance(groups, list)
        or len(groups) != descriptor["groups"]
    ):
        raise HBEError("DATA_INVALID", "invalid partition rows or group list")
    return result
