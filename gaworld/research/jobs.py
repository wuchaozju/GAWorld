"""Durable outcomes for planning jobs; access checks belong to research_api."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from gaworld.research import workbench

_SAFE = re.compile(r"^(plan|digest|study)-[a-f0-9]{8}$")


def _path(job_id: str) -> Path | None:
    if not _SAFE.fullmatch(job_id):
        return None
    return workbench.plans_root() / "jobs" / f"{job_id}.json"


def save(record: dict[str, Any]) -> None:
    path = _path(str(record.get("id") or ""))
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    public = {key: value for key, value in record.items() if not key.startswith("_")}
    # Private fingerprint is needed for idempotent retries after a restart.
    if record.get("_request_hash"):
        public["_request_hash"] = record["_request_hash"]
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(public, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def load(job_id: str) -> dict[str, Any] | None:
    path = _path(job_id)
    if path is None:
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=2048)
def _summary(path: Path, modified_ns: int, size: int) -> dict[str, Any] | None:
    """Cache only the small lookup fields. Atomic replacements invalidate by stat."""
    record = load(path.stem)
    if not record or record.get("id") != path.stem:
        return None
    keys = (
        "id",
        "kind",
        "request_id",
        "status",
        "message",
        "started_at",
        "owner_id",
        "world_id",
        "_request_hash",
    )
    return {key: record.get(key) for key in keys}


def recent() -> list[dict[str, Any]]:
    records = []
    for path in (workbench.plans_root() / "jobs").glob("*.json"):
        try:
            stat = path.stat()
        except OSError:
            continue
        if item := _summary(path, stat.st_mtime_ns, stat.st_size):
            records.append(item.copy())
    return sorted(records, key=lambda record: record.get("started_at") or 0, reverse=True)
