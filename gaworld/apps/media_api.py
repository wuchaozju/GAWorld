"""Read-only HTTP view of the public-media layer, plus publishing.

Everything the GET endpoints return is read from files the plugin already
writes — the published messages (``output/media/messages.jsonl``), the daily
reach (``output/media/stats.json``) and the ``media.read`` record table — so
the endpoints work whether or not a run is in progress.

Publishing goes through the kernel: ``POST /api/media/publish`` queues the
``media.publish`` intervention, which the running simulator applies at its
next tick. Nothing here writes into a world's files directly.
"""

from __future__ import annotations

import json
import os
from typing import Any

from gaworld.apps import world_paths
from gaworld.kernel import remote


def _cfg() -> dict[str, Any]:
    return dict(((_ds().CONFIG.get("media") or {}) or {}))


def _ds():
    from gaworld.apps import dashboard_server

    return dashboard_server


def _repo(path: str) -> str:
    return path if os.path.isabs(path) else os.path.join(world_paths.REPO_ROOT, path)


def _first(query: dict, key: str, default: str = "") -> str:
    values = query.get(key) or [default]
    return str(values[0]).strip()


def _int(query: dict, key: str, default: int) -> int:
    try:
        return max(1, int(_first(query, key, str(default))))
    except ValueError:
        return default


def _media_dir() -> str:
    root = world_paths.effective_config().get("output_root", "output")
    return _repo(os.path.join(root, "media"))


def _read_jsonl(path: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except OSError:
        return rows
    return rows


def _read_json(path: str) -> dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def outlets_payload() -> dict[str, Any]:
    """The city's media, with how much each of them has carried."""
    from gaworld.media import outlets as outlets_impl

    outlets = outlets_impl.load_outlets(_cfg().get("outlets"))
    messages = _read_jsonl(os.path.join(_media_dir(), "messages.jsonl"))
    stats = _read_json(os.path.join(_media_dir(), "stats.json"))
    reached: dict[str, int] = {}
    for day_row in stats.values():
        for row in day_row.get("messages") or []:
            key = str(row.get("message_id") or "")
            reached[key] = int(reached.get(key, 0)) + int(row.get("reached") or 0)
    published: dict[str, int] = {}
    for row in messages:
        key = str(row.get("outlet_id") or "")
        published[key] = published.get(key, 0) + 1
    return {
        "outlets": [
            {
                **outlet.to_dict(),
                "published": published.get(outlet.id, 0),
                "reached": sum(
                    int(row.get("reached") or 0)
                    for day_row in stats.values()
                    for row in day_row.get("messages") or []
                    if str(row.get("outlet_id") or "") == outlet.id
                ),
            }
            for outlet in outlets
        ]
    }


def messages_payload(query: dict) -> dict[str, Any]:
    rows = _read_jsonl(os.path.join(_media_dir(), "messages.jsonl"))
    outlet_id = _first(query, "outlet_id")
    day = _first(query, "day")
    limit = _int(query, "limit", 50)
    kept = []
    for row in rows:
        if outlet_id and str(row.get("outlet_id") or "") != outlet_id:
            continue
        if day and str(row.get("day") or "") != day:
            continue
        kept.append(row)
    kept.reverse()
    return {"total": len(kept), "messages": kept[:limit]}


def reads_payload(query: dict) -> dict[str, Any]:
    """Recent ``media.read`` rows, newest first."""
    path = os.path.join(world_paths.records_dir(), "media.read.jsonl")
    want = {k: _first(query, k) for k in ("message_id", "outlet_id", "agent_id")}
    limit = _int(query, "limit", 100)
    rows = []
    for row in _read_jsonl(path):
        if all(not v or str(row.get(k, "")) == v for k, v in want.items()):
            rows.append(row)
    rows.reverse()
    return {"total": len(rows), "reads": rows[:limit]}


def stats_payload(query: dict) -> dict[str, Any]:
    """The per-day reach: how many residents each message reached."""
    stats = _read_json(os.path.join(_media_dir(), "stats.json"))
    day = _first(query, "day")
    if day:
        row = stats.get(day)
        if row is None:
            return {"error": f"no media stats for day {day}"}, 404
        return {"day": day, **row}, 200
    return {"days": stats}, 200


def handle_get(path: str, query: dict) -> tuple[dict[str, Any], int]:
    route = path.rstrip("/")
    if route == "/api/media/outlets":
        return outlets_payload(), 200
    if route == "/api/media/messages":
        return messages_payload(query), 200
    if route == "/api/media/reads":
        return reads_payload(query), 200
    if route == "/api/media/stats":
        return stats_payload(query)
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if path.rstrip("/") != "/api/media/publish":
        return {"error": "Unknown endpoint"}, 404
    body = payload if isinstance(payload, dict) else {}
    title = str(body.get("title", "") or "").strip()
    if not title:
        return {"error": "publish requires a `title`"}, 400
    kwargs = {
        "outlet": str(body.get("outlet", "") or ""),
        "title": title,
        "body": str(body.get("body", "") or ""),
        "topic": str(body.get("topic", "") or "社会"),
        "tone": body.get("tone", 0.0),
        "importance": body.get("importance", 0.5),
        "broadcast": bool(body.get("broadcast", False)),
    }
    queue_path = os.path.join(world_paths.REPO_ROOT, remote.path_for(world_paths.effective_config()))
    try:
        item = remote.enqueue(queue_path, "media.publish", kwargs)
    except KeyError:
        registered = remote.read(queue_path).get("registered", [])
        return {"error": "unknown intervention `media.publish`", "registered": registered}, 404
    except LookupError as exc:
        return {"error": str(exc)}, 409
    return item, 202
