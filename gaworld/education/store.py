"""Transactional world-local state and audit trail. The records tree follows reset and world cloning."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, day INTEGER, student INTEGER, kind TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS student_events ON events(student,seq);
CREATE TABLE IF NOT EXISTS bills(id TEXT PRIMARY KEY, student INTEGER, data TEXT NOT NULL);
"""


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def init(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with connection(path) as db:
        db.executescript(SCHEMA)


@contextmanager
def connection(path, *, readonly=False):
    uri = Path(path).resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rwc")
    db = sqlite3.connect(uri, uri=True, timeout=20, isolation_level=None)
    try:
        db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def get_meta(db, key, default=None):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put_meta(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, encode(value)))


def students(db):
    return {i: json.loads(data) for i, data in db.execute("SELECT id,data FROM students ORDER BY id")}


def save(db, row):
    db.execute("INSERT OR REPLACE INTO students VALUES(?,?)", (row["id"], encode(row)))


def event(db, day, row, kind, **data):
    data.setdefault("program", row.get("program"))
    data.setdefault("cohort", row.get("cohort"))
    db.execute(
        "INSERT INTO events(day,student,kind,data) VALUES(?,?,?,?)", (day, row["id"], kind, encode(data))
    )


def snapshot(path):
    with connection(path, readonly=True) as db:
        return {
            name: list(db.execute(f"SELECT * FROM {name}"))
            for name in ("meta", "students", "bills", "events")
        }


def restore(path, snapshot):
    init(path)
    with connection(path) as db:
        for table, columns in (("meta", 2), ("students", 2), ("bills", 3), ("events", 5)):
            db.execute(f"DELETE FROM {table}")
            placeholders = ",".join("?" for _ in range(columns))
            db.executemany(f"INSERT INTO {table} VALUES({placeholders})", snapshot.get(table, []))
