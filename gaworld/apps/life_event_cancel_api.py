"""Cancel a pending life event in the request's active world."""

from __future__ import annotations

from typing import Any

from gaworld.apps.resident_interview import resident_scope
from gaworld.events.life import LifeEventConflict, cancel_life_event, list_life_events
from gaworld.worlds import paths


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if path.rstrip("/") != "/api/life-events/cancel":
        return {"error": "Unknown endpoint"}, 404
    config = paths.life_event_queue_config()
    if "resident_scope" in payload and payload["resident_scope"] != resident_scope():
        return {"error": "世界或城市已切换，请重新载入事件记录。"}, 400
    try:
        event = cancel_life_event(payload.get("id", ""), config)
    except LifeEventConflict as exc:
        return {"error": str(exc)}, 409
    except LookupError as exc:
        return {"error": str(exc)}, 404
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"event": event, "events": list_life_events(config)}, 200
