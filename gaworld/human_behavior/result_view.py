"""Small read-only pages of committed resident activity in a single authorized run."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from .contracts import HBEError

ARTIFACTS = {
    "mobile_compute": ("mobile_compute.json", "application/json"),
    "p3": ("p3.json", "application/json"),
    "p2": ("p2.json", "application/json"),
    "needs": ("needs.json", "application/json"),
    "model_requests": ("model_requests.json", "application/json"),
    "model_responses": ("model_responses.json", "application/json"),
    "manifest": ("manifest.json", "application/json"),
    "time_use": ("time_use.json", "application/json"),
    "metrics": ("metrics.json", "application/json"),
    "validation": ("validation.json", "application/json"),
    "performance": ("performance.json", "application/json"),
    "report": ("report.md", "text/markdown; charset=utf-8"),
    "episodes": ("episodes.jsonl", "application/x-ndjson"),
    "decisions": ("decisions.jsonl", "application/x-ndjson"),
    "ledger": ("ledger.jsonl", "application/x-ndjson"),
    "receipts": ("receipts.jsonl", "application/x-ndjson"),
    "reservations": ("reservations.jsonl", "application/x-ndjson"),
    "trajectory": ("trajectory_15min.csv", "text/csv; charset=utf-8"),
    "profiles": ("profiles.json", "application/json"),
    "households": ("households.json", "application/json"),
    "obligations": ("obligations.json", "application/json"),
    "parameters": ("parameters.json", "application/json"),
    "provenance": ("provenance.json", "application/json"),
    "capabilities": ("capabilities.json", "application/json"),
}


PAGE_SIZE = 32
SUMMARY_LIMIT = 384 * 1024

LIMITATIONS = {
    "synthetic_only": "合成居民的行为仅反映本次仿真，现实人群验证待完成。",
    "results_pending": "运行尚未发布可读状态，稍后刷新。",
    "archive_downloads_only": "此运行缺少可读的事务数据库，可下载已保存的结果。",
    "summary_unavailable": "部分历史摘要无法在页面中读取，详情见对应下载文件。",
    "detail_unavailable": "当前快照暂时无法提供完整分页明细，可刷新或查看已发布的下载文件。",
}


def _summary(root: Path, name: str, warnings: list[str]) -> dict:
    path = root / name
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        with path.open("rb") as stream:
            raw = stream.read(SUMMARY_LIMIT + 1)
        if len(raw) <= SUMMARY_LIMIT:
            value = json.loads(raw)
            if isinstance(value, dict):
                return value
    except (OSError, UnicodeError, ValueError):
        pass
    warnings.append("summary_unavailable")
    return {}


def _fields(row: dict, names: tuple[str, ...]) -> dict:
    return {k: row.get(k) for k in names}


def _entity(db: sqlite3.Connection, key: str) -> dict:
    hit = db.execute("SELECT value FROM entities WHERE id=?", (key,)).fetchone()
    return json.loads(hit[0]) if hit else {}


def _intentions(db: sqlite3.Connection, agent: str, offset: int) -> list[dict]:
    # Keep one row per intention. Retry/start receipts can exist without a prior proposal.
    rows = db.execute(
        """SELECT json_extract(event,'$.payload.intent'), json_extract(event,'$.payload.intent_id'),
                  json_extract(event,'$.sim_time_s')
           FROM commits c
           WHERE (idempotency_key GLOB 'propose:*' OR idempotency_key GLOB 'start:*' OR idempotency_key GLOB 'reject:*')
             AND coalesce(json_extract(event,'$.payload.intent.agent_id'),json_extract(event,'$.payload.agent_id'))=?
             AND (c.idempotency_key GLOB 'propose:*' OR NOT EXISTS
                  (SELECT 1 FROM commits p WHERE p.idempotency_key='propose:' || json_extract(c.event,'$.payload.intent_id')))
           ORDER BY idx LIMIT ? OFFSET ?""",
        (agent, PAGE_SIZE + 1, offset),
    )
    results = []
    for raw, intent_id, sim_time_s in rows:
        intent = json.loads(raw) if raw else {}
        intent_id = intent.get("intent_id", intent_id)
        if not isinstance(intent_id, str):
            continue
        action = _entity(db, "action:" + intent_id)
        # The range is exact even for synthetic action IDs containing glob metacharacters.
        reject = db.execute(
            "SELECT json_extract(event,'$.payload.reason_codes') FROM commits "
            "WHERE idempotency_key >= ? AND idempotency_key < ? LIMIT 1",
            ("reject:" + intent_id + ":", "reject:" + intent_id + ";"),
        ).fetchone()
        settled = action.get("settled_until_s")
        start = action.get("start_s")
        results.append(
            _fields(intent, ("activity", "duration_s", "decision_mode", "reason_code"))
            | {
                "intent_id": intent_id,
                "sim_time_s": sim_time_s,
                "action_id": action.get("action_id"),
                "outcome": "rejected" if reject else action.get("status", "proposed"),
                "actual_activity": action.get("activity"),
                "actual_start_s": start,
                "actual_end_s": settled
                if start is not None and settled is not None and settled > start
                else None,
                "rejection_reasons": json.loads(reject[0]) if reject and reject[0] else [],
            }
        )
    return results


def _snapshot(path: Path, view: dict, requested: str | None, page: int, status: str) -> None:
    sidecars = [path.with_name(path.name + suffix) for suffix in ("-wal", "-shm", "-journal")]
    if any(p.is_symlink() for p in (path, *sidecars)):
        raise HBEError("NOT_FOUND", "result database not available")
    # Sealed, checkpointed archives can be opened on a read-only volume without SQLite sidecars.
    sealed = status in {"completed", "replayed"} and not any(p.exists() for p in sidecars)
    uri = path.resolve().as_uri() + ("?mode=ro&immutable=1" if sealed else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        agents = [
            r[0][6:]
            for r in db.execute("SELECT id FROM entities WHERE id GLOB 'agent:*' ORDER BY id LIMIT 1000")
        ]
        if requested and agents and requested not in agents:
            raise HBEError("NOT_FOUND", "resident unavailable in this attempt")
        agent = requested or next(iter(agents), None)
        view["agents"], view["agent"] = agents, agent
        view["progress"].update(
            sim_time_s=_entity(db, "meta:time").get("sim_time_s"),
            commit_index=db.execute("SELECT max(idx) FROM commits").fetchone()[0],
            horizon_s=_entity(db, "meta:simulation").get("horizon_s", view["progress"]["horizon_s"]),
        )
        if not agent:
            return
        needs = _entity(db, "physiology:" + agent)
        if needs:
            view["needs"] = _fields(
                needs, ("last_s", "hunger", "fatigue", "stress", "social_need", "valence", "arousal")
            )
        # Legacy stores lack the per-resident indexes. Bound read work as well as returned rows.
        instructions = 0

        def limit_work() -> int:
            nonlocal instructions
            instructions += 1000
            return int(instructions > 2_000_000)

        db.set_progress_handler(limit_work, 1000)
        rows = db.execute(
            """SELECT value FROM entities WHERE id GLOB 'episode:*'
               AND json_extract(value,'$.agent_id')=? AND json_extract(value,'$.primary')=1
               ORDER BY json_extract(value,'$.start_s'),id LIMIT ? OFFSET ?""",
            (agent, PAGE_SIZE + 1, page * PAGE_SIZE),
        )
        episodes = [
            _fields(json.loads(row[0]), ("start_s", "end_s", "activity", "status", "action_id", "location"))
            for row in rows
        ]
        intents = _intentions(db, agent, page * PAGE_SIZE)
        view.update(
            episodes=episodes[:PAGE_SIZE],
            intentions=intents[:PAGE_SIZE],
            has_more=max(len(episodes), len(intents)) > PAGE_SIZE,
        )


def read_view(root: Path, *, agent: str | None, page: int, status: str, config: dict) -> dict[str, Any]:
    if type(page) is not int or not 0 <= page <= 10000:
        raise HBEError("CONFIG_INVALID", "invalid page number")
    if agent is not None and (not isinstance(agent, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", agent)):
        raise HBEError("CONFIG_INVALID", "invalid resident id")
    if root.is_symlink():
        raise HBEError("NOT_FOUND", "result directory not available")
    warnings = ["synthetic_only"]
    manifest = _summary(root, "manifest.json", warnings)
    performance = _summary(root, "performance.json", warnings)
    routing = _summary(root, "p2.json", warnings)
    validation = manifest.get("validation_summary", {})
    if not validation:
        record = _summary(root, "validation.json", warnings)
        validation = {
            **_fields(record, ("valid", "quality_passed")),
            "violation_count": len(record["violations"])
            if isinstance(record.get("violations"), list)
            else None,
            "quality_failure_count": len(record["quality_failures"])
            if isinstance(record.get("quality_failures"), list)
            else None,
        }
    provider = (manifest.get("model") or {}).get("provider") or config.get("llm", {}).get("provider")
    days = config.get("simulation", {}).get("days")
    view = {
        "agent": None,
        "agents": [],
        "page": page,
        "has_more": False,
        "episodes": [],
        "intentions": [],
        "needs": None,
        "progress": {
            "sim_time_s": None,
            "commit_index": None,
            "horizon_s": days * 86400 if type(days) is int else None,
        },
        "model": {
            "provider": provider,
            "network_requests": routing.get("network_requests", performance.get("network_requests")),
            **_fields(routing, ("decision_modes", "fallback_reasons")),
        },
        "performance": _fields(
            performance,
            ("elapsed_s", "peak_rss_bytes", "rss_scope", "model_requests", "network_request_upper_bound"),
        ),
        "validation": validation,
        "empirical_status": "pending",
        "downloads": sorted(
            k
            for k, (name, _) in ARTIFACTS.items()
            if not (root / name).is_symlink() and (root / name).is_file()
        ),
    }
    database = root / "state.sqlite"
    if database.is_file():
        try:
            _snapshot(database, view, agent, page, status)
        except (sqlite3.Error, json.JSONDecodeError):
            warnings.append("detail_unavailable")
    else:
        warnings.append(
            "results_pending" if status in {"queued", "starting", "running"} else "archive_downloads_only"
        )
    codes = list(dict.fromkeys(warnings))
    view.update(limitation_codes=codes, limitations=[LIMITATIONS[code] for code in codes])
    return view
