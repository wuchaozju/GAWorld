"""Byte-bounded, retryable uploads of a node's append-only Recorder files."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass

MAX_BODY = 1024 * 1024


@dataclass(frozen=True)
class Batch:
    body: bytes
    offsets: dict[str, int]
    count: int
    resume_at: str


def prepare(
    files: list[tuple[str, str]],
    offsets: dict[str, int],
    run_id: str,
    resume_at: str,
    log: Callable[[str], object],
    limit: int = MAX_BODY,
) -> Batch:
    """Keep the exact bytes until acknowledged, even if the files grow meanwhile.

    Recorder emits UTF-8 JSONL. Measuring a file slice then passing parsed rows
    through requests' ASCII-escaped JSON encoder can double the size in transit.
    Count the envelope, table names, separators and rows as actually sent.
    """
    batch_id = uuid.uuid4().hex
    header = json.dumps({"run_id": run_id, "batch_id": batch_id}).encode("ascii")
    prefix = header[:-1] + b',"tables":{'
    capacity = limit - len(prefix) - 2
    remaining = capacity
    tables: list[bytes] = []
    advanced: dict[str, int] = {}
    count = 0
    start = next((i for i, (name, _) in enumerate(files) if name == resume_at), 0)
    resume_at = ""
    for index, (name, path) in enumerate(files[start:] + files[:start], start):
        key = json.dumps(name).encode("ascii") + b":["
        overhead = len(key) + 1  # closing bracket
        rows: list[bytes] = []
        with open(path, "rb") as handle:
            handle.seek(offsets.get(name, 0))
            while True:
                line = handle.readline(limit + 1)
                if not line:
                    break
                if not line.endswith(b"\n"):
                    if len(line) <= limit:
                        break  # the simulator has not finished this row
                    # Never load an arbitrarily large row into memory.
                    while line and not line.endswith(b"\n"):
                        line = handle.readline(limit)
                    if not line:
                        break
                    log(f"⚠ {name} 的一条记录超过上传上限，已保留在本机")
                    advanced[name] = handle.tell()
                    continue
                row = line.strip()
                if len(row) + overhead > capacity:
                    log(f"⚠ {name} 的一条记录超过上传上限，已保留在本机")
                    advanced[name] = handle.tell()
                    continue
                cost = len(row) + (1 if rows else overhead + bool(tables))
                if cost > remaining:
                    # Give later tables a turn even when one is always backlogged.
                    resume_at = files[(index + 1) % len(files)][0] if rows else name
                    break
                try:
                    valid = isinstance(json.loads(row), dict)
                except ValueError:
                    valid = False
                if valid:
                    rows.append(row)
                    remaining -= cost
                    count += 1
                else:
                    log(f"⚠ {name} 的一条记录格式不正确，已保留在本机")
                advanced[name] = handle.tell()
        if rows:
            tables.append(key + b",".join(rows) + b"]")
        if resume_at:
            break
    body = prefix + b",".join(tables) + b"}}" if count else b""
    return Batch(body, advanced, count, resume_at)
