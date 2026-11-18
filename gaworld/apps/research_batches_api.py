"""Workspace-private model/city/repetition batches; no global city switching."""

from __future__ import annotations

import copy
import json
import shutil
import threading
from pathlib import Path
from typing import Any

from gaworld.city.bundle import list_cities, resolve_city
from gaworld.city.config import city_overrides
from gaworld.core.comparability import CURRENT_EPOCH
from gaworld.research import batch_compare, batch_inputs, batches, workspaces
from gaworld.research.editing import protocol_edit
from gaworld.research.protocol import Protocol
from gaworld.settings.overrides import deep_update

_LOCK = threading.RLock()
_ACTIVE: dict[str, dict[str, Any]] = {}
PREFIX = "/api/research/batches"


def _research() -> Any:
    from gaworld.apps import research_api

    return research_api


def read(batch_id: str) -> dict[str, Any]:
    record = batches.load(batch_id)
    if not workspaces.visible(record):
        raise LookupError("找不到此批次")
    if record["status"] in {"running", "paused", "stopping"} and batch_id not in _ACTIVE:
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


def _batch_dir(record: dict[str, Any]) -> Path:
    return batches.directory(record["id"])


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


def batch_audit(record: dict[str, Any]) -> dict[str, Any]:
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
    directory = _batch_dir(record)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (directory / "audit.md").write_text(str(result.get("markdown") or ""), encoding="utf-8")
    return result


def batch_manuscript(record: dict[str, Any]) -> dict[str, Any]:
    """The manuscript of one batch: its critique first, then the prose."""
    from gaworld.research import manuscript

    context = _batch_audit_context(record)
    evaluation = context.evaluation or {}
    comparison = context.comparison or {}
    audit_result = batch_audit(record)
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
    directory = _batch_dir(record)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "manuscript.md").write_text(str(result["markdown"]), encoding="utf-8")
    (directory / "manuscript.json").write_text(
        json.dumps(
            {
                "sections": result["sections"],
                "verdict": result["verdict"],
                "warnings": result["warnings"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return result


def batch_audit_result(record: dict[str, Any]) -> dict[str, Any]:
    """The critique the last run left behind. It is read, never recomputed."""
    path = _batch_dir(record) / "audit.json"
    if not path.is_file():
        raise LookupError("还没有审计结果，请先运行审计")
    return json.loads(path.read_text(encoding="utf-8"))


def batch_manuscript_result(record: dict[str, Any]) -> dict[str, Any]:
    """The manuscript the last run left behind. It is read, never recomputed."""
    path = _batch_dir(record) / "manuscript.md"
    if not path.is_file():
        raise LookupError("还没有论文，请先生成论文")
    return {"batch_id": record["id"], "markdown": path.read_text(encoding="utf-8")}


def batch_submission(record: dict[str, Any]) -> dict[str, Any]:
    """The submission draft. A batch its own critique blocked cannot ship."""
    result = batch_manuscript_result(record)
    audit_result = batch_audit_result(record)
    verdict = str(audit_result.get("verdict") or "")
    if verdict == "not_publishable":
        raise ValueError("评审判定为不建议发表，不能导出投稿稿；请先处理评审提出的问题")
    banner = ""
    if verdict == "major_revision":
        banner = "> **本稿的评审判定为「需大修」。** 这是未经修订的初稿，请勿直接投稿。\n\n"
    return {
        "filename": f"{record['id']}-submission.md",
        "markdown": banner + str(result.get("markdown") or ""),
    }


def _launch_batch_audit(record: dict[str, Any]) -> str:
    """Run the batch's critique as a job: the model layer is the slow part."""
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
    job_id = _research()._new_job("batch_manuscript")
    _research()._update_job(job_id, batch_id=record["id"])

    def work(report: Any) -> dict[str, Any]:
        report(0.1, "正在整理审计…")
        result = batch_manuscript(record)
        report(0.95, "完成")
        return result

    _research()._run_in_background(job_id, work)
    return job_id


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    try:
        with _LOCK:
            if path == PREFIX:
                return {"batches": batches.listing()}, 200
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
    except (LookupError, _research().StudyNotFound):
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
    except (LookupError, _research().StudyNotFound):
        return {"error": "Unknown batch or study"}, 404
    except _research().StudyBusy as exc:
        return {"error": str(exc)}, 409
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except (ValueError, OSError) as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404
