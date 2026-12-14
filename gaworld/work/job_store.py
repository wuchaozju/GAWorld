"""World-local job records, immutable deliveries and one payout per accepted job."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from gaworld.accounts import ownership

_INSTANCE = uuid.uuid4().hex
ACTIVE = ("matching", "working")
Job = dict[str, Any]


class Conflict(Exception):
    pass


@contextmanager
def connection(path: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        if write:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, created REAL, data TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS deliveries (job_id TEXT, version INTEGER, body TEXT NOT NULL, "
                "feedback TEXT, delivered REAL, PRIMARY KEY(job_id, version))"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS payouts (job_id TEXT PRIMARY KEY, agent_id INTEGER, "
                "amount INTEGER, title TEXT, paid_at REAL)"
            )
        else:
            db.execute("BEGIN")
        yield db


def _alive(worker: dict[str, Any]) -> bool:
    if worker["pid"] == os.getpid():
        return worker["instance"] == _INSTANCE
    if os.name != "posix":
        return time.time() - worker["started"] < 86400
    try:
        os.kill(worker["pid"], 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read(data: str) -> Job | None:
    job = json.loads(data)
    if not ownership.visible(job):
        return None
    if job["status"] in ACTIVE and not _alive(job["worker"]):
        job.update(status="failed", error="interrupted")
    return job


def _initialized(db: sqlite3.Connection) -> bool:
    # SQLite creates the file before the first publication commits its tables.
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone() is not None


def get(db: sqlite3.Connection, job_id: str) -> Job:
    if not _initialized(db):
        raise LookupError
    row = db.execute("SELECT data FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row or not (job := _read(row[0])):
        raise LookupError
    return job


def list_jobs(db: sqlite3.Connection) -> Iterator[Job]:
    if not _initialized(db):
        return
    fields = ("id", "title", "reward", "format", "status", "version", "created")
    for (data,) in db.execute("SELECT data FROM jobs ORDER BY created DESC"):
        if job := _read(data):
            yield {**{key: job[key] for key in fields}, "name": (job["resident"] or {}).get("name")}


def body(db: sqlite3.Connection, job: Job, version: int) -> str:
    row = db.execute(
        "SELECT body FROM deliveries WHERE job_id=? AND version=?", (job["id"], version)
    ).fetchone()
    if not row:
        raise LookupError
    return row[0]


def detail(db: sqlite3.Connection, job: Job) -> Job:
    versions = db.execute(
        "SELECT version, feedback, delivered FROM deliveries WHERE job_id=? ORDER BY version DESC",
        (job["id"],),
    )
    return {
        **{k: v for k, v in job.items() if k not in ("worker", "owner_id", "owner")},
        "deliveries": [{"version": n, "feedback": feedback, "delivered": t} for n, feedback, t in versions],
        "content": body(db, job, job["version"]) if job["version"] else "",
    }


def _save(db: sqlite3.Connection, job: Job) -> None:
    db.execute(
        "INSERT INTO jobs VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
        (job["id"], job["created"], json.dumps(job, ensure_ascii=False)),
    )


def start(
    db: sqlite3.Connection,
    spec: Job | None = None,
    *,
    job_id: str = "",
    feedback: str | None = None,
    version: object = None,
) -> Job:
    if spec:
        job = {
            **spec,
            **ownership.stamp(),
            "id": uuid.uuid4().hex,
            "created": time.time(),
            "decisions": [],
            "resident": None,
            "version": 0,
            "feedback": "",
        }
    else:
        job = get(db, job_id)
        if feedback is not None:
            _reviewable(job, version)
            job["feedback"] = feedback
        elif job["status"] not in ("unclaimed", "failed"):
            raise Conflict
    job.update(
        status="working" if job["resident"] else "matching",
        worker={"instance": _INSTANCE, "pid": os.getpid(), "started": time.time(), "token": uuid.uuid4().hex},
        error="",
    )
    _save(db, job)
    return job


def progress(path: Path, job: Job, *, content: str | None = None, **changes: Any) -> None:
    with connection(path, write=True) as db:
        saved = get(db, job["id"])
        if saved["worker"] != job["worker"] or saved["status"] not in ACTIVE:
            raise Conflict
        if content is not None:
            version = job["version"] + 1
            db.execute(
                "INSERT INTO deliveries VALUES (?, ?, ?, ?, ?)",
                (job["id"], version, content, job["feedback"], time.time()),
            )
            changes.update(version=version, status="delivered", feedback="")
        job.update(changes)
        _save(db, job)


def _reviewable(job: Job, version: object) -> None:
    # A stale page must never approve an unseen revision.
    if job["status"] != "delivered" or type(version) is not int or version != job["version"]:
        raise Conflict


def accept(db: sqlite3.Connection, job_id: str, version: object) -> Job:
    job = get(db, job_id)
    if job["status"] == "paid" and type(version) is int and job["version"] == version:
        return detail(db, job)
    _reviewable(job, version)
    job.update(status="paid", paid_at=time.time())
    db.execute(
        "INSERT INTO payouts VALUES (?, ?, ?, ?, ?)",
        (job_id, job["resident"]["agent_id"], job["reward"], job["title"], job["paid_at"]),
    )
    _save(db, job)
    return detail(db, job)
