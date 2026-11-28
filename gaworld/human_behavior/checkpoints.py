"""Committed snapshots with checksummed, atomically published provenance."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .contracts import HBEError
from .storage import Store, atomic_json

IDENTITY_FIELDS = (
    "run_id",
    "world_id",
    "owner_id",
    "mechanism_version",
    "code_fingerprint",
    "config_hash",
    "input_hash",
    "quality_gate_hash",
)
KEEP = 2


def checksum(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def entries(directory: Path) -> list[dict[str, Any]]:
    index = directory / "checkpoints" / "index.json"
    if not index.exists():
        return []
    try:
        data = json.loads(index.read_text())
        rows = data["checkpoints"]
        if data["schema_version"] != 1 or not isinstance(rows, list) or not rows:
            raise ValueError("index schema")
        if any(not isinstance(row, dict) for row in rows):
            raise ValueError("entry schema")
        return rows
    except (ValueError, KeyError, TypeError) as exc:
        raise HBEError("CORRUPT_CHECKPOINT", "invalid published index") from exc


def create_checkpoint(
    store: Store,
    directory: Path,
    manifest: dict,
    reason: str,
    *,
    fault: Callable[[str], None] = lambda _: None,
) -> dict[str, Any]:
    if store.db.in_transaction:
        raise HBEError("CONFIG_INVALID", "checkpoint requires a committed boundary")
    head = store.head()
    folder = directory / "checkpoints"
    folder.mkdir(exist_ok=True)
    filename = f"checkpoint-{head['commit_index']:012d}.sqlite"
    rows = entries(directory)
    current = next((row for row in rows if row["file"] == filename), None)
    if current is None:
        store.checkpoint(folder / filename, fault=fault)
        current = {key: manifest.get(key) for key in IDENTITY_FIELDS} | {
            "file": filename,
            "sha256": checksum(folder / filename),
            "commit_index": head["commit_index"],
            "event_hash": head["event_hash"],
            "state_hash": head["after_state_hash"],
            "sim_time_s": head["sim_time_s"],
        }
    else:
        if checksum(folder / filename) != current["sha256"]:
            raise HBEError("CORRUPT_CHECKPOINT", "existing checkpoint checksum differs")
        rows = [row for row in rows if row["file"] != filename]
    current = current | {"reason": reason}
    rows.append(current)
    fault("before_checkpoint_index")
    atomic_json(folder / "index.json", {"schema_version": 1, "checkpoints": rows[-KEEP:]})
    fault("after_checkpoint_index")
    # Only files removed from the successfully published index are pruned.
    for old in rows[:-KEEP]:
        if re.fullmatch(r"checkpoint-[0-9]{12}\.sqlite", old["file"]):
            (folder / old["file"]).unlink(missing_ok=True)
    return current


def verify_latest(store: Store, directory: Path, manifest: dict) -> dict[str, Any] | None:
    rows = entries(directory)
    if not rows:
        return None  # Unpublished .tmp/orphan files are not recovery points.
    item = rows[-1]
    try:
        filename = item["file"]
        if not isinstance(filename, str) or re.fullmatch(r"checkpoint-[0-9]{12}\.sqlite", filename) is None:
            raise ValueError("checkpoint file")
        path = directory / "checkpoints" / filename
        if path.is_symlink() or checksum(path) != item["sha256"]:
            raise ValueError("checksum")
        if any(manifest.get(key) != item.get(key) for key in IDENTITY_FIELDS):
            raise ValueError("frozen identity")
        row = store.db.execute("SELECT event FROM commits WHERE idx=?", (item["commit_index"],)).fetchone()
        if row is None:
            raise ValueError("checkpoint beyond source log")
        source_head = json.loads(row[0])
        with Store(path) as snapshot:
            snapshot.verify()
            if snapshot.head() != source_head:
                raise ValueError("checkpoint differs from source prefix")
        if (source_head["event_hash"], source_head["after_state_hash"], source_head["sim_time_s"]) != (
            item["event_hash"],
            item["state_hash"],
            item["sim_time_s"],
        ):
            raise ValueError("checkpoint head")
        return item
    except (OSError, ValueError, KeyError, TypeError, HBEError) as exc:
        raise HBEError("CORRUPT_CHECKPOINT", "published checkpoint verification failed") from exc
