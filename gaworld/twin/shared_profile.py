"""Explicitly shared context. The private daybook is never read by simulation."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from gaworld.twin import binding

MAX_CHARS = 4000


def _path(root):
    return Path(root) / "personal" / "shared.sqlite"


def _read(db, owner, agent_id):
    row = db.execute(
        "SELECT revision, text FROM profiles WHERE owner=? AND agent=?", (owner, agent_id)
    ).fetchone()
    return {"agent_id": agent_id, "revision": row[0] if row else 0, "text": row[1] if row else ""}


def read(root, owner, agent_id):
    path = _path(root)
    if not path.is_file():
        return {"agent_id": agent_id, "revision": 0, "text": ""}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='profiles'").fetchone():
            return {"agent_id": agent_id, "revision": 0, "text": ""}
        return _read(db, owner, agent_id)


def save(root, owner, agent_id, payload):
    if not isinstance(payload, dict) or type(payload.get("bound_agent")) is not int:
        raise ValueError("请指定当前绑定对象")
    if payload["bound_agent"] != agent_id:
        return {"ok": False, "status": 409, "error": "resident binding changed"}
    revision, text = payload.get("revision"), payload.get("text")
    if type(revision) is not int or revision < 0 or not isinstance(text, str) or len(text) > MAX_CHARS:
        raise ValueError(f"请核对版本和资料内容，最多 {MAX_CHARS} 字")
    text = text.strip()
    path = _path(root)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS profiles (
            owner TEXT NOT NULL, agent INTEGER NOT NULL, revision INTEGER NOT NULL,
            text TEXT NOT NULL, PRIMARY KEY(owner,agent))""")
        db.execute("BEGIN IMMEDIATE")
        current = _read(db, owner, agent_id)
        if current["text"] == text:
            return {"ok": True, **current}
        if current["revision"] != revision:
            return {"ok": False, "status": 409, "error": "profile changed"}
        db.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?,?)", (owner, agent_id, revision + 1, text))
        return {"ok": True, "agent_id": agent_id, "revision": revision + 1, "text": text}


def context(root, agent_id, bindings_path):
    """Only a single, still-authorized owner can contribute to this resident."""
    if not _path(root).is_file():
        return ""
    owner = binding.unique_owner(agent_id, bindings_path)
    return read(root, owner, agent_id)["text"] if owner else ""
