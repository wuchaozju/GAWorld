"""World-scoped offline synthetic HBE experiments; no model calls."""

from gaworld.apps.routes import Download
from gaworld.apps.runs import RunConflict
from gaworld.human_behavior import service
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
            return {"runs": service.list_runs()}, 200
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
