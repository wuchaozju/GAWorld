"""Assign a project to a resident and retain the work and acceptance results in its world."""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import threading
import time
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

from gaworld.accounts import ownership
from gaworld.apps import residents
from gaworld.apps.routes import Download
from gaworld.llm.providers import call_llm
from gaworld.skills.registry import SkillRegistry
from gaworld.work import project_sandbox as sandbox
from gaworld.work import resident_project as project
from gaworld.worlds import paths

_PREFIX = "/api/resident-projects"
_SLOTS = threading.BoundedSemaphore(4)
_INSTANCE = uuid.uuid4().hex


def _database():
    return Path(paths.run_root()) / "resident-projects" / "jobs.sqlite"


def _save(db, row, bundle=None):
    db.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, agent INTEGER, created REAL,"
            " metadata TEXT NOT NULL, bundle BLOB)"
        )
        conn.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
            "metadata=excluded.metadata, bundle=coalesce(excluded.bundle, jobs.bundle)",
            (row["id"], row["agent_id"], row["created"], json.dumps(row, ensure_ascii=False), bundle),
        )


def _view(metadata):
    row = json.loads(metadata)
    pid, instance = row.pop("pid"), row.pop("instance")
    if row["status"] == "running":
        if pid == os.getpid():
            alive = instance == _INSTANCE
        elif os.name != "posix":
            alive = time.time() - row["created"] < 86400
        else:
            try:
                os.kill(pid, 0)
                alive = True
            except ProcessLookupError:
                alive = False
            except PermissionError:
                alive = True
        if not alive:
            row.update(status="interrupted", message="任务进程已退出 / Worker stopped")
    return row


def _archive(row, files, tests):
    stream = io.BytesIO()
    report = {k: row[k] for k in ("id", "agent_id", "name", "brief", "status", "attempts", "message")}
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("report.json", json.dumps(report, ensure_ascii=False, indent=2))
        for group, entries in (("project", files), ("tests", tests)):
            for name, text in entries.items():
                archive.writestr(group + "/" + name, text)
    return stream.getvalue()


def handle_post(path, payload):
    if path != _PREFIX:
        return {"error": "Unknown endpoint"}, 404
    try:
        task = project.spec(payload)
        agent = int(str(payload.get("agent_id")))
    except (ValueError, TypeError) as exc:
        return {"error": str(exc)}, 400
    db = _database()
    detail = residents.agent_detail(agent)
    if not detail:
        return {"error": "找不到该居民 / Unknown resident"}, 404
    registry = SkillRegistry(memory_dir=paths.memory_base_dir())
    resident = project.role(detail, procedures=registry.list_private(agent))
    if not _SLOTS.acquire(blocking=False):
        return {"error": "任务队列已满 / All project workers are busy"}, 429
    row = {
        "id": uuid.uuid4().hex,
        "agent_id": agent,
        "name": detail["identity"]["name"],
        "brief": task["brief"],
        "created": time.time(),
        "attempts": [],
        "status": "running",
        "pid": os.getpid(),
        "instance": _INSTANCE,
        "message": "",
        **ownership.stamp(),
    }

    def update(attempt):
        row["attempts"].append(attempt)
        _save(db, row)

    def model(prompt):
        return call_llm(prompt, task="resident_project", agent_id=agent, max_tokens=10000)

    def work():
        files = task["files"]
        try:
            sandbox.require_runtime()
            result = project.execute(task, resident, model, sandbox.run_tests, update)
            files = result["files"]
            row.update(status=result["status"], message=result["message"])
        except Exception as exc:
            row.update(status="error", message=str(exc)[:2000])
        finally:
            try:
                _save(db, row, _archive(row, files, task["tests"]))
            finally:
                _SLOTS.release()

    try:
        _save(db, row)
        ownership.spawn(work, name="resident-project-" + row["id"])
    except Exception:
        _SLOTS.release()
        row.update(status="error", message="无法启动任务 / Could not start worker")
        _save(db, row)
        raise
    return {"job_id": row["id"]}, 202


def handle_get(path, query):
    db = _database()
    if path == _PREFIX:
        try:
            agent = int(query["agent_id"][0])
        except (KeyError, IndexError, TypeError, ValueError):
            return {"error": "agent_id required"}, 400
        if not db.exists():
            return {"jobs": []}, 200
        with closing(sqlite3.connect(db)) as conn:
            rows = conn.execute("SELECT metadata FROM jobs WHERE agent=? ORDER BY created DESC", (agent,))
            jobs = []
            for (metadata,) in rows:
                row = _view(metadata)
                if ownership.visible(row):
                    jobs.append(row)
                    if len(jobs) >= 30:
                        break
        return {"jobs": jobs}, 200

    match = re.fullmatch(_PREFIX + r"/([a-f0-9]{32})(/download)?", path)
    if not match or not db.exists():
        return {"error": "Unknown project"}, 404
    job, download = match.groups()
    with closing(sqlite3.connect(db)) as conn:
        found = conn.execute("SELECT metadata FROM jobs WHERE id=?", (job,)).fetchone()
        if not found or not ownership.visible(row := _view(found[0])):
            return {"error": "Unknown project"}, 404
        if not download:
            return row, 200
        bundle = conn.execute("SELECT bundle FROM jobs WHERE id=?", (job,)).fetchone()[0]
    if not bundle:
        return {"error": "作品尚未生成 / No delivery available"}, 409
    return Download(bundle, "application/zip", f"resident-{row['agent_id']}-{job[:8]}.zip"), 200
