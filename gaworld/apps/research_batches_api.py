"""HTTP shell for the workspace-private research batches.

The batch machinery — the cell matrix, the preflight, the critique and the
manuscript — lives in :mod:`gaworld.research.batches_api`. This module only
routes: it turns a request into a call on that module and the result into
``(body, status)``.

The dashboard dispatches to it by module name
(``Route("research_batches_api", "/api/research/batches", bare=True)``), so
the name stays.
"""

from __future__ import annotations

from typing import Any

from gaworld.city.bundle import list_cities
from gaworld.research import batch_compare, batches
from gaworld.research.batches_api import (
    _LOCK,
    PREFIX,
    _launch_batch_audit,
    _launch_batch_manuscript,
    _research,
    batch_audit,
    batch_audit_result,
    batch_manuscript,
    batch_manuscript_result,
    batch_submission,
    cell_config,
    cell_protocol,
    create,
    detail,
    history,
    preflight,
    read,
)
from gaworld.research.runtime import StudyBusy, StudyNotFound

__all__ = [
    "PREFIX",
    "batch_audit",
    "batch_audit_result",
    "batch_manuscript",
    "batch_manuscript_result",
    "batch_submission",
    "cell_config",
    "cell_protocol",
    "create",
    "detail",
    "handle_get",
    "handle_post",
    "preflight",
    "read",
]


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    try:
        with _LOCK:
            if path == PREFIX:
                return {"batches": history()}, 200
            if path == PREFIX + "/context":
                return {
                    "providers": _research()._providers(),
                    "cities": [c.summary() for c in list_cities(_research()._repo_root())],
                    "max_cells": batches.MAX_CELLS,
                    "max_repeats": batches.MAX_REPEATS,
                }, 200
            parts = path[len(PREFIX) :].strip("/").split("/")
            record = read(parts[0])
            if len(parts) == 1:
                return detail(record), 200
            if parts[1:] == ["report"]:
                comparison = batch_compare.compare(record)
                return {
                    "filename": record["id"] + "-report.md",
                    "markdown": batch_compare.markdown(record, comparison),
                }, 200
            if parts[1:] == ["export"]:
                from gaworld.research.batch_export import export_zip

                return export_zip(record), 200
            if parts[1:] == ["audit"]:
                return batch_audit_result(record), 200
            if parts[1:] == ["manuscript"]:
                return batch_manuscript_result(record), 200
            if parts[1:] == ["submission"]:
                return batch_submission(record), 200
    except (LookupError, StudyNotFound):
        return {"error": "Unknown batch"}, 404
    except (ValueError, OSError) as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    from gaworld.research import batch_execution

    if not isinstance(payload, dict):
        return {"error": "请求内容须为对象"}, 400
    try:
        with _LOCK:
            if path == PREFIX:
                return create(payload), 201
            if path == PREFIX + "/import":
                from gaworld.research.batch_export import import_bundle

                return import_bundle(payload), 201
            parts = path[len(PREFIX) :].strip("/").split("/")
            record = read(parts[0])
            if parts[1:] == ["compare"]:
                return batch_compare.compare(record, payload.get("cells")), 200
            if parts[1:] == ["run"]:
                return batch_execution.start(record, payload), 202
            if parts[1:] == ["audit"]:
                return {"batch_id": record["id"], "job_id": _launch_batch_audit(record)}, 202
            if parts[1:] == ["manuscript"]:
                return {"batch_id": record["id"], "job_id": _launch_batch_manuscript(record)}, 202
            if len(parts) == 2 and parts[1] in {"pause", "resume", "stop"}:
                return batch_execution.control(record, parts[1]), 200
    except (LookupError, StudyNotFound):
        return {"error": "Unknown batch or study"}, 404
    except StudyBusy as exc:
        return {"error": str(exc)}, 409
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except (ValueError, OSError) as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404
