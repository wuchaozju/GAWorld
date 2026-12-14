"""Dashboard backend for 研究工作台 — the research workbench panel.

A *delegate* module following the ``interview_api`` precedent: the dashboard
server forwards everything under ``/api/research/`` here.

The workbench itself — jobs, plans, studies, audits, manuscripts — lives in
:mod:`gaworld.research.runtime`. This module is the HTTP shell over it: it
parses the path, forwards the game-family namespaces to their own modules,
and turns a result into ``(body, status)``.

Why the split: two packages outside ``gaworld/apps`` needed pieces of the
workbench (``gaworld/research/batch_execution.py`` and
``gaworld/community/sources.py``), and importing this module to get them meant
a domain package reaching into the HTTP layer. The domain now stands on its
own and this file is only the transport.

An analysis is a **job**, not a request handler. One plan is a single model
call, but it is a long one — the prompt carries the whole capability
catalogue plus up to a paper's worth of text, and the answer is a structured
document of several thousand tokens. On a local model that is minutes, which
no browser request should sit on. Start it, poll it, read the plan when it
lands — the same shape the interview and population panels use.

A **study** carries a plan the rest of the way: compile it into a
pre-registered protocol (a job), wait for approval, run its seeds as
parallel worlds experiments (an independent job per study), score the
predictions, ask the model to read the numbers, and write the report. The
stages live in :mod:`gaworld.research.study`; the runtime only moves a
study between them and keeps the handles to pause and stop a run.
"""

from __future__ import annotations

from typing import Any

from gaworld.research.runtime import (
    INTERRUPTED_MESSAGE,
    JobStorageError,
    StudyBusy,
    StudyNotFound,
    SubmissionConflict,
    _launch_audit,
    _launch_manuscript,
    _launch_run,
    approve_study,
    audit_context,
    check_study_provider,
    context,
    delete,
    delete_study,
    export_markdown,
    export_study_report,
    extract_text,
    job_status,
    pause_study,
    plan_detail,
    plans,
    quick_study,
    reset_study,
    resume_study,
    revise_study,
    start_analysis,
    start_digest,
    start_study,
    stop_study,
    studies,
    study_audit,
    study_audit_result,
    study_detail,
    study_logs,
    study_manuscript_result,
    study_submission,
    update_plan,
    update_study,
)

__all__ = [
    "INTERRUPTED_MESSAGE",
    "StudyBusy",
    "StudyNotFound",
    "approve_study",
    "audit_context",
    "context",
    "delete",
    "delete_study",
    "export_markdown",
    "export_study_report",
    "extract_text",
    "handle_get",
    "handle_post",
    "job_status",
    "pause_study",
    "plan_detail",
    "plans",
    "reset_study",
    "resume_study",
    "start_analysis",
    "start_study",
    "stop_study",
    "studies",
    "study_audit",
    "study_audit_result",
    "study_detail",
    "study_manuscript_result",
    "study_submission",
    "update_study",
]


def _study_route(path: str) -> tuple[str, str]:
    """``/api/research/studies/<id>[/<action>]`` → ``(id, action)``."""
    parts = path.strip("/").split("/")
    return (parts[3] if len(parts) > 3 else "", parts[4] if len(parts) > 4 else "")


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------


def _is_game_path(path: str) -> bool:
    return path == "/api/research/games" or path.startswith("/api/research/games/")


def _is_policy_path(path: str) -> bool:
    return path == "/api/research/policy" or path.startswith("/api/research/policy/")


def _is_governance_path(path: str) -> bool:
    return path == "/api/research/governance" or path.startswith("/api/research/governance/")


def _is_replication_path(path: str) -> bool:
    return path == "/api/research/replication" or path.startswith("/api/research/replication/")


def _is_forecast_path(path: str) -> bool:
    return path == "/api/research/forecast" or path.startswith("/api/research/forecast/")


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    if _is_game_path(path):
        from gaworld.apps import serious_game_api

        return serious_game_api.handle_get(path, query)
    if _is_policy_path(path):
        from gaworld.apps import policy_sim_api

        return policy_sim_api.handle_get(path, query)
    if _is_governance_path(path):
        from gaworld.apps import governance_api

        return governance_api.handle_get(path, query)
    if _is_replication_path(path):
        from gaworld.apps import replication_api

        return replication_api.handle_get(path, query)
    if _is_forecast_path(path):
        from gaworld.apps import forecast_api

        return forecast_api.handle_get(path, query)
    try:
        if path == "/api/research/context":
            request_id = (query or {}).get("request_id") or ""
            if isinstance(request_id, list):
                request_id = request_id[0] if request_id else ""
            return context(str(request_id)), 200
        if path == "/api/research/audit/context":
            return audit_context(), 200
        if path == "/api/research/plans":
            return plans(), 200
        if path.startswith("/api/research/jobs/"):
            record = job_status(path.rsplit("/", 1)[-1])
            if record is None:
                return {"error": "Unknown job"}, 404
            return record, 200
        if path.startswith("/api/research/plans/") and path.endswith("/export"):
            plan_id = path.split("/")[4]
            return export_markdown(plan_id), 200
        if path.startswith("/api/research/plans/"):
            plan_id = path.split("/")[4]
            detail = plan_detail(plan_id)
            if detail is None:
                return {"error": "Unknown plan"}, 404
            return detail, 200
        if path == "/api/research/studies":
            return studies(), 200
        if path.startswith("/api/research/studies/"):
            study_id, action = _study_route(path)
            if action == "report":
                return export_study_report(study_id), 200
            if action == "logs":
                return study_logs(study_id, query or {}), 200
            if action == "audit":
                return study_audit_result(study_id), 200
            if action == "manuscript":
                return study_manuscript_result(study_id), 200
            if action == "submission":
                return study_submission(study_id), 200
            if not action:
                return study_detail(study_id), 200
    except StudyNotFound:
        return {"error": "Unknown study"}, 404
    except LookupError as exc:
        # The critique or the manuscript has not been written yet.
        return {"error": str(exc)}, 404
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    payload = payload if isinstance(payload, dict) else {}
    if _is_game_path(path):
        from gaworld.apps import serious_game_api

        return serious_game_api.handle_post(path, payload)
    if _is_policy_path(path):
        from gaworld.apps import policy_sim_api

        return policy_sim_api.handle_post(path, payload)
    if _is_governance_path(path):
        from gaworld.apps import governance_api

        return governance_api.handle_post(path, payload)
    if _is_replication_path(path):
        from gaworld.apps import replication_api

        return replication_api.handle_post(path, payload)
    if _is_forecast_path(path):
        from gaworld.apps import forecast_api

        return forecast_api.handle_post(path, payload)
    try:
        if path == "/api/research/analyze":
            return start_analysis(payload), 202
        if path == "/api/research/digest":
            return start_digest(payload), 202
        if path == "/api/research/extract":
            return extract_text(payload), 200
        if path == "/api/research/delete":
            return delete(payload), 200
        if path.startswith("/api/research/plans/") and path.endswith("/update"):
            return update_plan(path.split("/")[4], payload), 200
        if path == "/api/research/studies":
            return start_study(payload), 202
        if path.startswith("/api/research/studies/"):
            study_id, action = _study_route(path)
            if action == "quick":
                return quick_study(study_id, payload), 200
            if action == "check-provider":
                return check_study_provider(study_id, payload), 200
            if action == "update":
                return update_study(study_id, payload), 200
            if action == "revise":
                return revise_study(study_id, payload), 200
            if action == "approve":
                result = approve_study(study_id, payload)
                return result, (202 if "run_job_id" in result else 200)
            if action == "run":
                return {"study_id": study_id, "job_id": _launch_run(study_id)}, 202
            if action == "audit":
                return {"study_id": study_id, "job_id": _launch_audit(study_id)}, 202
            if action == "manuscript":
                return {"study_id": study_id, "job_id": _launch_manuscript(study_id)}, 202
            if action == "stop":
                return stop_study(study_id), 200
            if action == "pause":
                return pause_study(study_id), 200
            if action == "resume":
                return resume_study(study_id), 200
            if action == "reset":
                result = reset_study(study_id, payload)
                return result, (202 if "run_job_id" in result else 200)
            if action == "delete":
                return delete_study(study_id), 200
    except StudyNotFound:
        return {"error": "Unknown study"}, 404
    except JobStorageError as exc:
        return {"error": str(exc)}, 503
    except (StudyBusy, SubmissionConflict) as exc:
        return {"error": str(exc)}, 409
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


__all__ = [
    "INTERRUPTED_MESSAGE",
    "StudyBusy",
    "StudyNotFound",
    "approve_study",
    "audit_context",
    "context",
    "delete",
    "delete_study",
    "export_markdown",
    "export_study_report",
    "extract_text",
    "handle_get",
    "handle_post",
    "job_status",
    "pause_study",
    "plan_detail",
    "plans",
    "reset_study",
    "resume_study",
    "start_analysis",
    "start_study",
    "stop_study",
    "studies",
    "study_audit",
    "study_audit_result",
    "study_detail",
    "study_manuscript_result",
    "study_submission",
    "update_study",
]
