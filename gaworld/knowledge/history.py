"""Persistent dispatch receipts. Each visible target has its own outcome and frozen roster."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

PAGE_SIZE = 20


def begin(path: Path, mode, materials, targets, owner):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS batches (
            id INTEGER PRIMARY KEY, time TEXT NOT NULL, mode TEXT NOT NULL, materials TEXT NOT NULL,
            owner_id INTEGER, sender TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS targets (
            batch INTEGER NOT NULL, scope TEXT NOT NULL, label TEXT NOT NULL, residents TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', added INTEGER, PRIMARY KEY(batch, scope))""")
        db.execute("CREATE INDEX IF NOT EXISTS targets_by_scope ON targets(scope, batch)")
        metadata = [{k: m[k] for k in ("title", "source")} for m in materials]
        batch = db.execute(
            "INSERT INTO batches(time,mode,materials,owner_id,sender) VALUES(?,?,?,?,?)",
            (
                datetime.now(UTC).isoformat(),
                mode,
                json.dumps(metadata, ensure_ascii=False),
                owner.get("owner_id"),
                owner.get("owner"),
            ),
        ).lastrowid
        db.executemany(
            "INSERT INTO targets(batch,scope,label,residents) VALUES(?,?,?,?)",
            (
                (batch, scope, label, json.dumps(roster, ensure_ascii=False))
                for scope, label, roster in targets
            ),
        )
    return batch


def failed(path: Path, batch: int, scope: str):
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("UPDATE targets SET status='failed' WHERE batch=? AND scope=?", (batch, scope))


def page(path: Path, scopes, before=None):
    if not scopes or not path.is_file():
        return {"items": [], "next_before": None}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='targets'").fetchone():
            return {"items": [], "next_before": None}
        # Materialize current permissions once, even on installations with thousands of worlds.
        db.execute("CREATE TEMP TABLE visible (scope TEXT PRIMARY KEY)")
        db.executemany("INSERT INTO visible VALUES(?)", ((key,) for key in scopes))
        rows = db.execute(
            """SELECT b.* FROM batches b WHERE (? IS NULL OR b.id < ?)
               AND EXISTS(SELECT 1 FROM targets t JOIN visible USING(scope) WHERE t.batch=b.id)
               ORDER BY b.id DESC LIMIT ?""",
            (before, before, PAGE_SIZE + 1),
        ).fetchall()
        items = []
        for row in rows[:PAGE_SIZE]:
            targets = db.execute(
                """SELECT scope,label,residents,status,added FROM targets JOIN visible USING(scope)
                   WHERE batch=? ORDER BY scope""",
                (row["id"],),
            )
            items.append(
                {
                    "id": row["id"],
                    "time": row["time"],
                    "mode": row["mode"],
                    "sender": row["sender"],
                    "materials": json.loads(row["materials"]),
                    "targets": [{**t, "residents": json.loads(t["residents"])} for t in targets],
                }
            )
    return {"items": items, "next_before": items[-1]["id"] if len(rows) > PAGE_SIZE else None}
