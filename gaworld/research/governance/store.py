"""Completed governance trials in the workspace that submitted the job."""

from __future__ import annotations

import json
import re
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from gaworld.research import workspaces
from gaworld.worlds import paths

_RUN_ID = re.compile(r"gov-[a-f0-9]{24}")


def _read(path: Path) -> dict[str, Any] | None:
    if not _RUN_ID.fullmatch(path.stem) or path.is_symlink():
        return None
    try:
        run = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (
        isinstance(run, dict)
        and run.get("id") == path.stem
        and isinstance(run.get("config"), dict)
        and isinstance(run.get("created_at"), (int, float))
        and isinstance(run.get("model", {}), dict)
    ):
        return run
    return None


@lru_cache(maxsize=1024)
def _summary(path: Path, modified_ns: int, size: int) -> dict[str, Any] | None:
    """Cache only immutable metadata. Visibility is checked on every list request."""
    run = _read(path)
    if run is None:
        return None
    fields = ("scenario", "interventions", "mode", "team_size", "trials", "seed", "provider")
    return {
        **{key: run.get(key) for key in ("id", "created_at", "owner_id", "world_id")},
        **{key: run["config"].get(key) for key in fields},
        "model": run.get("model", {}).get("model", ""),
    }


class Store:
    """Capture the output root before spawning, even if the selected city changes."""

    def __init__(self) -> None:
        self.root = Path(paths.run_root()) / "research" / "governance"

    def save(self, result: dict[str, Any]) -> str:
        run_id = "gov-" + uuid.uuid4().hex[:24]
        record = {**result, "id": run_id, "created_at": time.time(), **workspaces.stamp()}
        self.root.mkdir(parents=True, exist_ok=True)
        temp = self.root / f"{run_id}.tmp"
        try:
            temp.write_text(json.dumps(record, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            temp.replace(self.root / f"{run_id}.json")
        finally:
            temp.unlink(missing_ok=True)
        return run_id

    def load(self, run_id: str) -> dict[str, Any] | None:
        if not _RUN_ID.fullmatch(run_id):
            return None
        run = _read(self.root / f"{run_id}.json")
        return run if workspaces.visible(run) else None

    def delete(self, run_id: str) -> bool:
        if self.load(run_id) is None:
            return False
        try:
            (self.root / f"{run_id}.json").unlink()
        except FileNotFoundError:
            return False
        return True

    def history(self) -> list[dict[str, Any]]:
        records = []
        for path in self.root.glob("gov-*.json"):
            try:
                stat = path.stat()
            except OSError:
                continue
            row = _summary(path, stat.st_mtime_ns, stat.st_size)
            if row and workspaces.visible(row):
                records.append(row.copy())
        return sorted(records, key=lambda row: row["created_at"], reverse=True)
