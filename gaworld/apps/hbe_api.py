"""World-scoped offline synthetic HBE experiments; no model calls."""

import sqlite3

from gaworld.apps.routes import Download
from gaworld.apps.runs import RunConflict
from gaworld.human_behavior import mobile_service, service
from gaworld.human_behavior.contracts import HBEError


def _error(exc):
    if isinstance(exc, RunConflict):
        return {"error": str(exc), "code": "RUN_BUSY"}, 409
    code = getattr(exc, "code", "INVALID_REQUEST")
    status = {"NOT_FOUND": 404, "FORBIDDEN": 403, "RUN_BUSY": 409}.get(code, 400)
    return {"error": str(exc), "code": code}, status


def handle_get(path, query):
    try:
        job_id = (query.get("id") or [None])[0]
        if path == "/api/hbe/runs":
            return {"runs": service.list_runs(), "can_manage": service.can_manage()}, 200
        if path == "/api/hbe/view":
            if set(query) - {"id", "agent", "page"} or any(len(values) != 1 for values in query.values()):
                raise HBEError("CONFIG_INVALID", "invalid result view parameters")
            page = (query.get("page") or ["0"])[0]
            if not isinstance(page, str) or not page.isascii() or not page.isdigit() or len(page) > 5:
                raise HBEError("CONFIG_INVALID", "invalid page number")
            return service.result_view(job_id, (query.get("agent") or [None])[0], int(page)), 200
        if path == "/api/hbe/run":
            return service.status(job_id), 200
        if path == "/api/hbe/download":
            content, media_type, filename = service.artifact(job_id, (query.get("artifact") or [None])[0])
            return Download(content, media_type, filename), 200
        return {"error": "HBE endpoint not found"}, 404
    except (HBEError, ValueError) as exc:
        return _error(exc)


def handle_post(path, payload):
    if not isinstance(payload, dict):
        return {"error": "request must be an object"}, 400
    try:
        if path in {
            "/api/hbe/mobile/invite",
            "/api/hbe/mobile/exchange",
            "/api/hbe/mobile/revoke",
            "/api/hbe/mobile/claim",
            "/api/hbe/mobile/results",
            "/api/hbe/mobile/resume",
            "/api/hbe/mobile/release",
            "/api/hbe/mobile/leave",
            "/api/hbe/mobile/devices",
        }:
            try:
                return mobile_service.handle(path.rsplit("/", 1)[1], payload), 200
            except sqlite3.Error:
                return {"error": "手机任务队列暂时不可用，请稍后重试", "code": "MOBILE_UNAVAILABLE"}, 503
        if path == "/api/hbe/start":
            return service.submit(payload), 202
        if path == "/api/hbe/resume":
            return service.submit(payload, recovery=True), 202
        if path == "/api/hbe/stop":
            if set(payload) != {"id"}:
                raise HBEError("CONFIG_INVALID", "stop requires only id")
            return service.stop(payload["id"]), 200
        return {"error": "HBE endpoint not found"}, 404
    except (HBEError, RunConflict, ValueError) as exc:
        return _error(exc)
