"""World-scoped public-media reports and queued manual publication.

The read views remain available between simulations. Manual publication uses
the same intervention queue as the kernel dashboard.
"""

from __future__ import annotations

import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any

from gaworld.apps import world_paths
from gaworld.kernel import remote
from gaworld.media import outlets as outlets_impl
from gaworld.media import reporting
from gaworld.media.schema import TOPICS, DisabledOutlet, UnknownOutlet, publication


def _first(query: dict, key: str, default: str = "") -> str:
    values = query.get(key) or [default]
    return str(values[0]).strip()


def _limit(query: dict, default: int) -> int:
    try:
        return min(sys.maxsize, max(1, int(_first(query, "limit", str(default)))))
    except ValueError:
        return default


def _media_dir(config: dict) -> Path:
    return Path(world_paths.REPO_ROOT) / config.get("output_root", "output") / "media"


def _queue_path(config: dict) -> str:
    return str(Path(world_paths.REPO_ROOT) / remote.path_for(config))


def outlets_payload() -> dict[str, Any]:
    """Cumulative reach counts one viewer per item, across settled items only."""
    config = world_paths.effective_config()
    media = config.get("media") or {}
    enabled = bool(media.get("enabled", True))
    manifest = remote.read(_queue_path(config))
    published: Counter[str] = Counter()
    settled: Counter[str] = Counter()
    reached: Counter[str] = Counter()
    for row in reporting.messages(_media_dir(config)):
        key = str(row.get("outlet_id") or "")
        published[key] += 1
        if row["stats"] is not None:
            settled[key] += 1
            reached[key] += row["stats"]["reached"]
    return {
        "enabled": enabled,
        "auto_digest": bool((media.get("auto_digest") or {}).get("enabled", True)),
        "publish_ready": enabled
        and remote.is_running(manifest)
        and "media.publish" in manifest["registered"],
        "topics": list(TOPICS),
        "outlets": [
            {
                **outlet.to_dict(),
                "published": published[outlet.id],
                "settled": settled[outlet.id],
                "reached": reached[outlet.id],
            }
            for outlet in outlets_impl.load_outlets(media.get("outlets"))
        ],
    }


def messages_payload(query: dict) -> dict[str, Any]:
    rows = reporting.messages(_media_dir(world_paths.effective_config()))
    outlet_id = _first(query, "outlet_id")
    day = _first(query, "day")
    kept = [
        row
        for row in reversed(rows)
        if (not outlet_id or str(row.get("outlet_id")) == outlet_id)
        and (not day or str(row.get("day")) == day)
    ]
    return {"total": len(kept), "messages": kept[: _limit(query, 50)]}


def reads_payload(query: dict) -> dict[str, Any]:
    """Keep recent matching reads in memory even for large populations."""
    path = Path(world_paths.records_dir()) / "media.read.jsonl"
    want = {k: _first(query, k) for k in ("message_id", "outlet_id", "agent_id")}
    start = end = None
    ambiguous: dict[str, Any] = {"total": None, "reads": [], "ambiguous": True}
    if "published_day" in query:
        day = reporting.record_day({"day": _first(query, "published_day")})
        if day is None or not want["outlet_id"] or not want["message_id"]:
            raise ValueError("published_day requires a non-negative integer, outlet_id and message_id")
        window = reporting.publication_window(
            _media_dir(world_paths.effective_config()), want["outlet_id"], want["message_id"], day
        )
        if window is None:
            return ambiguous
        start, end = window
    rows: deque[dict] = deque(maxlen=_limit(query, 100))
    total = 0
    for row in reporting.records(path):
        if any(v and str(row.get(k, "")) != v for k, v in want.items()):
            continue
        if start is not None:
            read_day = reporting.record_day(row)
            if read_day is None:
                return ambiguous
            if read_day < start or (end is not None and read_day >= end):
                continue
        rows.appendleft(row)
        total += 1
    result: dict[str, Any] = {"total": total, "reads": list(rows)}
    if "published_day" in query:
        result["ambiguous"] = False
    return result


def stats_payload(query: dict) -> tuple[dict[str, Any], int]:
    """The per-day reach: how many residents each message reached."""
    stats = reporting.daily_stats(_media_dir(world_paths.effective_config()) / "stats.json")
    day = _first(query, "day")
    if day:
        row = stats.get(day)
        if not isinstance(row, dict):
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
        try:
            return reads_payload(query), 200
        except ValueError as exc:
            return {"error": str(exc)}, 400
        except LookupError as exc:
            return {"error": str(exc)}, 404
    if route == "/api/media/stats":
        return stats_payload(query)
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if path.rstrip("/") != "/api/media/publish":
        return {"error": "Unknown endpoint"}, 404
    config = world_paths.effective_config()
    media = config.get("media") or {}
    if not media.get("enabled", True):
        return {"error": "media is disabled in this world"}, 409
    outlets = outlets_impl.by_id(outlets_impl.load_outlets(media.get("outlets")))
    try:
        kwargs = publication(outlets, **payload)
    except UnknownOutlet as exc:
        return {"error": str(exc)}, 404
    except DisabledOutlet as exc:
        return {"error": str(exc)}, 409
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except TypeError:
        return {"error": "expected a publication object with known fields"}, 400
    try:
        item = remote.enqueue(_queue_path(config), "media.publish", kwargs)
    except KeyError:
        return {"error": "media.publish is unavailable in the running simulation"}, 409
    except LookupError as exc:
        return {"error": str(exc)}, 409
    return item, 202
