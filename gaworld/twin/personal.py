"""Private profile and daybook. Device pairing determines ownership, independently of resident IDs."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from datetime import date
from pathlib import Path

PROFILE = {"nickname": 60, "routine": 500, "interests": 500, "goals": 1000}
DAILY = {"mood": 40, "note": 1000}
_TABLE = """CREATE TABLE IF NOT EXISTS personal (
    owner TEXT NOT NULL, key TEXT NOT NULL, revision INTEGER NOT NULL,
    updated INTEGER NOT NULL, value TEXT NOT NULL, PRIMARY KEY(owner, key),
    UNIQUE(owner, revision))"""


def _connect(root):
    directory = Path(root) / "personal"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "personal.sqlite")
    db.row_factory = sqlite3.Row
    db.execute(_TABLE)
    return db


def _record(row):
    return {
        "key": row["key"],
        "revision": row["revision"],
        "updated": row["updated"],
        "value": json.loads(row["value"]),
    }


def changes(root, owner, since):
    with closing(_connect(root)) as db:
        rows = db.execute(
            "SELECT * FROM personal WHERE owner=? AND revision>? ORDER BY revision", (owner, since)
        )
        return [_record(row) for row in rows]


def _validate(key, value):
    if key != "profile" and (not isinstance(key, str) or date.fromisoformat(key).isoformat() != key):
        raise ValueError("日期应使用 YYYY-MM-DD。")
    if not isinstance(value, dict):
        raise ValueError("缺少记录内容。")
    limits = PROFILE if key == "profile" else DAILY
    clean = {}
    for field, item in value.items():
        if field in limits and isinstance(item, str) and len(item) <= limits[field]:
            if item.strip():
                clean[field] = item.strip()
        elif key != "profile" and (
            (field == "steps" and type(item) is int and 0 <= item <= 200000)
            or (field == "sleep" and type(item) in (float, int) and 0 <= item <= 24)
        ):
            clean[field] = item
        else:
            raise ValueError("字段或数值超出范围。")
    return clean


def save(root, owner, payload):
    if not isinstance(payload, dict):
        raise ValueError("缺少同步记录。")
    key, revision = payload.get("key"), payload.get("revision")
    if type(revision) is not int or revision < 0:
        raise ValueError("版本号无效。")
    value = _validate(key, payload.get("value"))
    with closing(_connect(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM personal WHERE owner=? AND key=?", (owner, key)).fetchone()
        current = _record(row) if row else {"key": key, "revision": 0, "updated": 0, "value": {}}
        # Retries after a lost acknowledgement are safe, including a clear.
        if current["value"] == value:
            return current, 200
        if current["revision"] != revision:
            return current, 409
        next_revision = db.execute(
            "SELECT COALESCE(MAX(revision),0)+1 FROM personal WHERE owner=?", (owner,)
        ).fetchone()[0]
        updated = int(time.time())
        db.execute(
            "INSERT OR REPLACE INTO personal VALUES(?,?,?,?,?)",
            (owner, key, next_revision, updated, json.dumps(value, ensure_ascii=False)),
        )
        return {"key": key, "revision": next_revision, "updated": updated, "value": value}, 200
