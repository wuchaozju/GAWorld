"""Workspace-private model/city/repetition batches; no global city switching.

This used to be ``gaworld/apps/research_batches_api.py``, which was mostly
domain: a batch is a matrix of model × city × repetition cells, each one a
pre-registered study, and the module decided what the cells are, what config
they run under, and whether they may start.

Two packages outside ``gaworld/apps`` drive that machinery —
``gaworld/research/batch_execution.py`` runs the cells and
``gaworld/research/batch_export.py`` ships them — and they had to import an
HTTP module to reach it. The machinery lives here now;
``gaworld/apps/research_batches_api.py`` is the HTTP shell over it.
"""

from __future__ import annotations

import copy
import shutil
import threading
from typing import Any

from gaworld.city.bundle import resolve_city
from gaworld.city.config import city_overrides
from gaworld.core.comparability import CURRENT_EPOCH
from gaworld.research import batch_compare, batch_inputs, batches, workspaces
from gaworld.research.editing import protocol_edit
from gaworld.research.protocol import Protocol
from gaworld.research.review_artifacts import ReviewFiles
from gaworld.settings.overrides import deep_update

_LOCK = threading.RLock()
_ACTIVE: dict[str, dict[str, Any]] = {}
PREFIX = "/api/research/batches"


def _research() -> Any:
    """The workbench runtime this batch rides on."""
    from gaworld.research import runtime

    return runtime


def _interrupted(record: dict[str, Any]) -> bool:
    return record["status"] in {"running", "paused", "stopping"} and record["id"] not in _ACTIVE


def history() -> list[dict[str, Any]]:
    records = batches.listing()
    for record in records:
        if _interrupted(record):
            record["status"] = "interrupted"
    return records


def read(batch_id: str) -> dict[str, Any]:
    record = batches.load(batch_id)
    if not workspaces.visible(record):
        raise LookupError("找不到此批次")
    if _interrupted(record):
        record["status"] = "interrupted"
        for cell in record["cells"]:
            if cell["status"] in {"running", "queued"}:
                cell.update(status="interrupted", error="服务重启或批次执行中断，保留原子研究")
        batches.save(record)
    return record


def cell_protocol(record: dict[str, Any], cell: dict[str, Any]) -> Protocol:
    from gaworld.research import batch_plan

    return batch_plan.cell_protocol(record, cell)


def cell_config(record: dict[str, Any], cell: dict[str, Any]) -> dict[str, Any]:
    from gaworld.research import batch_plan

    return batch_plan.cell_config(record, cell, base_config=_research()._base_config())


def preflight(record: dict[str, Any]) -> dict[str, Any]:
    from gaworld.research import batch_plan

    return batch_plan.preflight(
        record,
        base_config=_research()._base_config(),
        repo_root=_research()._repo_root(),
        # The protocol-level check is asked of the layer that keeps the
        # caller's own quota, so the dashboard's member budget still applies.
        preflight_fn=lambda protocol, config: _research()._preflight(protocol, base_config=config),
    )


def create(payload: dict[str, Any]) -> dict[str, Any]:
    source = _research()._load_study(str(payload.get("study_id") or ""))
    protocol = protocol_edit(Protocol.from_dict(source.protocol).to_dict(), {}).to_dict()
    batch_inputs.validate_portable_protocol(protocol)
    record = batches.new(protocol, payload, source_id=source.id)
    config = _research()._base_config()
    providers = (config.get("llm") or {}).get("providers") or {}
    if any(name not in providers for name in record["matrix"]["providers"]):
        raise ValueError("批次包含未配置的模型")
    record["models"] = {
        name: batch_inputs.public_model(providers[name]) for name in record["matrix"]["providers"]
    }
    record["model_fingerprints"] = {
        name: batch_inputs.model_fingerprint(providers[name]) for name in record["matrix"]["providers"]
    }
    record["epoch"] = CURRENT_EPOCH
    record["sample_size"] = payload.get("sample_size", len(protocol["sample"].get("agent_ids") or []))
    if type(record["sample_size"]) is not int or not 0 <= record["sample_size"] <= 100_000:
        raise ValueError("每城样本数须为 0–100000 的整数（0 表示全体）")
    try:
        for index, city in enumerate(record["matrix"]["cities"]):
            selected_config = copy.deepcopy(config)
            if city:
                try:
                    bundle = resolve_city(city, _research()._repo_root())
                except LookupError as exc:
                    raise ValueError("所选城市不存在") from exc
                if not bundle.state_csv_path.is_file():
                    raise ValueError("所选城市没有居民 CSV")
                deep_update(selected_config, city_overrides(bundle.slug, _research()._repo_root()))
                selected_config["agent_ids"] = []
            record["inputs"][city] = batch_inputs.snapshot(
                selected_config,
                record["id"],
                city,
                index,
                _research()._repo_root(),
                agent_ids=protocol["sample"].get("agent_ids")
                if not city and "sample_size" not in payload
                else None,
                sample_size=record["sample_size"],
                seed=record["matrix"]["seed"],
            )
        record["preflight"] = preflight(record)
        batches.save(record)
    except Exception:
        shutil.rmtree(batches.directory(record["id"]), ignore_errors=True)
        raise
    return record


def detail(record: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(record)
    active = _ACTIVE.get(record["id"])
    completed = sum(c["status"] in {"done", "failed", "interrupted", "stopped"} for c in record["cells"])
    progress = completed / len(record["cells"])
    if active:
        current = next((c for c in result["cells"] if c["status"] == "running"), None)
        if current and current.get("job_id"):
            job = _research().job_status(current["job_id"]) or {}
            current["run_status"] = job
            progress += float(job.get("progress") or 0) / len(record["cells"])
        result["timing"] = active["timing"].snapshot(progress)
    result["progress"] = progress
    result["comparison"] = batch_compare.compare(record)
    return result


# ---------------------------------------------------------------------------
# The critique and the manuscript
#
# The batch's own runs are judged the same way a study's are: the code's
# checks first, the reviewer model annotating them, and the verdict the
# code's. The GET readers read what the last POST wrote.
# ---------------------------------------------------------------------------


def _critic_provider(record: dict[str, Any]) -> str:
    """The reviewer model: the configured one, else the batch's own first model."""
    limits = _research()._base_config().get("research_workbench") or {}
    configured = str(limits.get("audit_provider") or "")
    if configured:
        return configured
    providers = (record.get("matrix") or {}).get("providers") or []
    return str(providers[0]) if providers else ""


def _batch_audit_context(record: dict[str, Any]) -> Any:
    """Everything the critique of one batch is allowed to look at."""
    from gaworld.research import audit
    from gaworld.research.batch_plan import _batch_evaluation

    return audit.Context(
        scope="batch",
        protocol=record["protocol"],
        evaluation=_batch_evaluation(record),
        comparison=batch_compare.compare(record),
        batch=record,
        interpretation={},
    )


def _compute_audit(record: dict[str, Any]) -> dict[str, Any]:
    """The critique of one batch, with the reviewer model asked to annotate it."""
    from gaworld.research import audit

    context = _batch_audit_context(record)
    checks = audit.run_checks(context)
    provider = _critic_provider(record)
    critique_result = audit.critique(context, checks, _research()._llm(provider, audit.MAX_TOKENS))
    verdict, counts = audit.verdict_for(checks, critique_result, evaluation=context.evaluation or {})
    result = {
        "batch_id": record["id"],
        "checks": checks,
        **critique_result,
        "verdict": verdict,
        "severity_counts": counts,
        "critic_provider": provider,
        "markdown": audit.markdown(checks, critique_result, verdict=verdict, counts=counts),
    }
    return result


def _save_review(record: dict[str, Any], audit: dict[str, Any], paper: dict[str, Any] | None = None) -> None:
    with _LOCK:
        files = ReviewFiles.batch(record)
        files.check_current(ReviewFiles.batch(read(record["id"])))
        files.save(audit, paper)


def batch_audit(record: dict[str, Any]) -> dict[str, Any]:
    result = _compute_audit(record)
    _save_review(record, result)
    return result


def batch_manuscript(record: dict[str, Any]) -> dict[str, Any]:
    """The manuscript of one batch: its critique first, then the prose."""
    from gaworld.research import manuscript

    context = _batch_audit_context(record)
    evaluation = context.evaluation or {}
    comparison = context.comparison or {}
    audit_result = _compute_audit(record)
    slots = manuscript.build_slots(record["protocol"], evaluation, comparison, audit_result)
    provider = _critic_provider(record)
    prose = manuscript.write_prose(
        record["protocol"],
        evaluation,
        slots,
        _research()._llm(provider, manuscript.MAX_TOKENS),
    )
    result = manuscript.build(
        record["protocol"],
        evaluation,
        comparison,
        _research()._manuscript_audit(audit_result),
        prose=prose,
    )
    _save_review(record, audit_result, result)
    return result


def batch_audit_result(record: dict[str, Any]) -> dict[str, Any]:
    return ReviewFiles.batch(record).audit()


def batch_manuscript_result(record: dict[str, Any]) -> dict[str, Any]:
    return ReviewFiles.batch(record).manuscript()


def batch_submission(record: dict[str, Any]) -> dict[str, Any]:
    return ReviewFiles.batch(record).submission()


def _require_results(record: dict[str, Any]) -> None:
    if not any(
        cell["status"] == "done" and (cell.get("result") or {}).get("valid") for cell in record["cells"]
    ):
        raise ValueError("批次还没有有效的已完成实验，请先运行批次")


def _launch_batch_audit(record: dict[str, Any]) -> str:
    """Run the batch's critique as a job: the model layer is the slow part."""
    _require_results(record)
    job_id = _research()._new_job("batch_audit")
    _research()._update_job(job_id, batch_id=record["id"])

    def work(report: Any) -> dict[str, Any]:
        report(0.1, "正在跑代码检查…")
        result = batch_audit(record)
        report(0.95, "完成")
        return result

    _research()._run_in_background(job_id, work)
    return job_id


def _launch_batch_manuscript(record: dict[str, Any]) -> str:
    """Write the batch's manuscript as a job: the critique first, then the prose."""
    _require_results(record)
    job_id = _research()._new_job("batch_manuscript")
    _research()._update_job(job_id, batch_id=record["id"])

    def work(report: Any) -> dict[str, Any]:
        report(0.1, "正在整理审计…")
        result = batch_manuscript(record)
        report(0.95, "完成")
        return result

    _research()._run_in_background(job_id, work)
    return job_id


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
    "history",
    "preflight",
    "read",
]
