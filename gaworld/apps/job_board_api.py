"""Publish, review and pay for resident work in the active world."""

from __future__ import annotations

import csv
import re
import threading
from pathlib import Path
from typing import Any

from gaworld.accounts import ownership, policy
from gaworld.accounts.context import USER
from gaworld.apps import job_candidates
from gaworld.apps.routes import Download
from gaworld.llm.providers import call_llm
from gaworld.logging_setup import get_logger
from gaworld.work import job_board, job_import, job_matching
from gaworld.work import job_store as store
from gaworld.work.job_payouts import ledger_path
from gaworld.worlds import paths

_PREFIX = "/api/job-board"
_BUSY = threading.BoundedSemaphore(4)
_IMPORTS = threading.BoundedSemaphore(4)
_LOG = get_logger(__name__)
_MISSING = ({"error": "找不到这份任务或交付 / Job or delivery not found"}, 404)


def _scope() -> str:
    world = paths.current_world()
    return world["id"] if world else "city:" + (paths.effective_config().get("city") or "")


def _path() -> Path:
    return ledger_path(paths.run_root())


def _with_receipt(job: store.Job) -> store.Job:
    """An accepted order is final. Show whether the persisted account has booked it yet."""
    if job["status"] == "paid":
        config = paths.effective_config()
        economy = config.get("economy") or {}
        status = "income" if economy.get("enabled", True) else "economyOff"
        if not config.get("stateful", True):
            status = "stateless"
        else:
            agent_id = job["resident"]["agent_id"]
            prefix = economy.get("state_file_prefix", "agent_")
            suffix = economy.get("state_file_suffix", "_economy.json")
            path = Path(paths.memory_base_dir()) / f"{prefix}{agent_id}{suffix}"
            account = paths.read_json_file(str(path), {})
            receipts = account.get("job_board_receipts") if isinstance(account, dict) else None
            if isinstance(receipts, dict) and receipts.get(job["id"]) == job["reward"]:
                status = "credited"
        job["income_status"] = status
    return job


def handle_get(path: str, query: dict[str, list[str]]) -> tuple[dict[str, Any] | Download, int]:
    database = _path()
    if path == _PREFIX:
        jobs = []
        if database.is_file():
            with store.connection(database) as db:
                jobs = list(store.list_jobs(db))
        user = USER.get()
        return {
            "jobs": jobs,
            "scope": _scope(),
            "can_post": user is None or policy.allows(user, "world", paths.current_world()),
        }, 200

    match = re.fullmatch(_PREFIX + r"/([a-f0-9]{32})(/download)?", path)
    if not match or not database.is_file():
        return _MISSING
    job_id, download = match.groups()
    try:
        with store.connection(database) as db:
            job = store.get(db, job_id)
            if not download:
                return _with_receipt(store.detail(db, job)), 200
            version = query.get("version", [str(job["version"])])[0]
            if not re.fullmatch(r"[1-9][0-9]{0,8}", version):
                return _MISSING
            content = store.body(db, job, int(version)).encode("utf-8")
            filename = f"job-{job_id[:8]}-v{version}.{job['format']}"
            return Download(content, "application/octet-stream", filename), 200
    except LookupError:
        return _MISSING


def _choose(prompt: str, agent_id: int) -> str:
    return call_llm(prompt, agent_id=agent_id, task="job_board_choice", max_tokens=800)


def _produce(prompt: str, agent_id: int) -> str:
    return call_llm(prompt, agent_id=agent_id, task="job_board_delivery", max_tokens=10000)


def _work(database: Path, job: store.Job) -> None:
    try:
        if not job["resident"]:
            candidates = job_candidates.roster()
            if database != _path():
                store.progress(database, job, status="failed", error="world")
                return
            winner, decisions = job_matching.choose(
                job,
                candidates,
                _choose,
                on_decision=lambda decisions: store.progress(database, job, decisions=decisions),
            )
            if not winner:
                store.progress(database, job, status="unclaimed", decisions=decisions)
                return
            keys = ("agent_id", "name", "job", "skills", "interests", "reason")
            resident = {key: winner[key] for key in keys}
            store.progress(database, job, status="working", decisions=decisions, resident=resident)
        previous = ""
        if job["version"]:
            with store.connection(database) as db:
                previous = store.body(db, job, job["version"])
        content = job_board.deliver(job, previous, _produce)
        store.progress(database, job, content=content)
    except store.Conflict:
        # A superseded worker has no authority to overwrite a newer attempt.
        return
    except Exception as exc:
        _LOG.warning("Job %s failed during %s (%s)", job["id"], job["status"], type(exc).__name__)
        invalid = isinstance(exc, ValueError | SyntaxError | csv.Error)
        store.progress(database, job, status="failed", error="invalid" if invalid else "model")
    finally:
        _BUSY.release()


def _launch(database: Path, **options: Any) -> tuple[dict[str, Any], int]:
    if not _BUSY.acquire(blocking=False):
        return {"error": "介绍所正忙，请稍后再试 / Workers busy"}, 429
    try:
        with store.connection(database, write=True) as db:
            job = store.start(db, **options)
        try:
            ownership.spawn(_work, database, job, name="job-board-" + job["id"])
        except Exception:
            store.progress(database, job, status="failed", error="interrupted")
            raise
    except Exception:
        _BUSY.release()
        raise
    return {"job_id": job["id"]}, 202


def _read_tasks(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if not _IMPORTS.acquire(blocking=False):
        return {"error": "同时读取的网页过多，请稍后再试 / Import busy"}, 429
    try:
        if path == _PREFIX + "/import":
            return job_import.preview(payload.get("url")), 200

        def model(prompt: str) -> str:
            try:
                return call_llm(prompt, task="job_board_extract", max_tokens=6000)
            except Exception as exc:
                raise RuntimeError("Model unavailable") from exc

        return job_import.extract(payload, model), 200
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except Exception as exc:
        _LOG.warning("Job preview failed (%s)", type(exc).__name__)
        return {"error": "读取失败，请核对网址或手动填写委托 / Could not read tasks"}, 502
    finally:
        _IMPORTS.release()


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if not isinstance(payload, dict):
        return {"error": "Invalid request"}, 400
    if "scope" in payload and payload["scope"] != _scope():
        return {"error": "世界已变更，请刷新页面 / Active world changed"}, 409
    if path in (_PREFIX + "/import", _PREFIX + "/extract"):
        return _read_tasks(path, payload)
    database = _path()
    try:
        if path == _PREFIX:
            return _launch(database, spec=job_board.specification(payload))
        match = re.fullmatch(_PREFIX + r"/([a-f0-9]{32})/([a-z]+)", path)
        if not match or match[2] not in ("accept", "revise", "retry") or not database.is_file():
            return _MISSING
        job_id, action = match.groups()
        if action == "retry":
            return _launch(database, job_id=job_id)
        version = payload.get("version")
        if action == "revise":
            feedback = job_board.field(payload.get("feedback"), 2000)
            return _launch(database, job_id=job_id, feedback=feedback, version=version)
        with store.connection(database, write=True) as db:
            receipt = store.accept(db, job_id, version)
        return _with_receipt(receipt), 200
    except LookupError:
        return _MISSING
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except store.Conflict:
        return {"error": "任务状态或版本已变化，请刷新 / Job state or version changed"}, 409
