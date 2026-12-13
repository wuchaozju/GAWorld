"""Workspace-scoped jobs for the research workbench's governance experiments."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from gaworld.apps.game_jobs import JobStore
from gaworld.research import base_config, governance, model_provenance, workspaces
from gaworld.research.governance import library
from gaworld.research.governance.store import Store

PREFIX = "/api/research/governance"
_JOBS = JobStore("governance")
_TASK = "research.governance.decision"


class _RunControl:
    """A stop accepted before publication discards the partial comparison."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requested = False
        self.finished = False

    def stop(self) -> bool:
        with self.lock:
            if self.finished:
                return False
            self.requested = True
            return True

    def checkpoint(self, *, finish: bool = False) -> None:
        with self.lock:
            if finish:
                self.finished = True
            if self.requested:
                raise InterruptedError("实验已停止，本次数据未保存。")


def _providers() -> list[dict[str, Any]]:
    """Keep endpoint URLs and credentials out of the catalogue."""
    return [
        {key: row.get(key) for key in ("name", "type", "model", "is_default")}
        for row in base_config.providers()
    ]


def _model(requested: str, control: _RunControl) -> tuple[dict[str, Any], Callable[[str], str]]:
    from gaworld.llm import providers
    from gaworld.llm.chatgpt_subscription import ChatGPTSubscriptionProvider

    selectable = {row["name"] for row in _providers()}
    if not selectable or not providers.LLM_ROUTER.providers:
        raise ValueError("没有可用的模型，请先配置模型或切换到离线演示。")

    name = providers.resolve_provider(task=_TASK, provider=requested or None)
    backend = providers.LLM_ROUTER.providers.get(name)
    if backend is None or name not in selectable:
        raise ValueError("该模型不可用，请重新选择已配置的模型。")
    details = model_provenance.provider_details(name)
    settings: dict[str, Any] = {"allow_fallback": False}
    # The subscription CLI chooses its own sampling settings and may not expose a model id.
    if not isinstance(backend, ChatGPTSubscriptionProvider):
        settings.update(temperature=0.7, max_tokens=512)

    def decide(prompt: str) -> str:
        control.checkpoint()
        if (
            providers.LLM_ROUTER.providers.get(name) is not backend
            or model_provenance.provider_details(name) != details
        ):
            raise RuntimeError("实验期间模型配置有变化，请固定配置后重新运行。")
        try:
            return str(providers.call_llm(prompt, task=_TASK, provider=name, **settings))
        except Exception:
            # Provider exceptions can contain a request URL or a private response.
            raise RuntimeError("模型调用失败，实验已停止。请检查模型连接和可用额度。") from None

    return {**details, **settings}, decide


def start_run(payload: dict[str, Any]) -> dict[str, str]:
    if not isinstance(payload, dict) or {"library_rule", "library_sources"} & payload.keys():
        raise ValueError("请提供实验设计。制度内容和来源由系统读取。")
    archive = Store()
    rule = ""
    sources: list[dict[str, Any]] = []
    ids = payload.get("library_ids", [])
    if ids != []:
        if payload.get("mode") != "llm" or payload.get("custom_rule", "") != "":
            raise ValueError("制度库只能用于模型复验，不能同时提交手写约定。")
        rule, sources = library.resolve(ids, archive=archive)
    config = governance.validate(payload, library_rule=rule)
    control = _RunControl()
    model, decide = None, None
    if config["mode"] == "llm":
        model, decide = _model(config["provider"], control)
        config["provider"] = model["provider"]

    def work(progress: Callable[[float, str], None]) -> dict[str, str]:
        def advance(fraction: float, message: str) -> None:
            control.checkpoint()
            progress(fraction, message)

        try:
            result = governance.run(config, decide=decide, progress=advance, library_rule=rule)
        finally:
            control.checkpoint(finish=True)
        if sources:
            result["library_sources"] = sources
            result["config"]["library_ids"] = [item["id"] for item in sources]
        if model:
            result["model"] = model
        try:
            return {"run_id": archive.save(result)}
        except OSError:
            raise RuntimeError("实验结果保存失败，请检查存储空间和写入权限。") from None

    job_id = _JOBS.run(work)
    _JOBS.update(job_id, _control=control, **workspaces.stamp())
    return {"job_id": job_id}


def _job(job_id: str) -> dict[str, Any] | None:
    job = _JOBS.status(job_id)
    return job if job and "_control" in job and workspaces.visible(job) else None


def _parts(path: str) -> list[str]:
    # Do not collapse internal empty segments. Only the exact run route is quota-gated.
    return path.rstrip("/").removeprefix(PREFIX).split("/")[1:]


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    parts = _parts(path)
    if not parts or parts == ["library"]:
        archive = Store()
        runs = archive.history()
        data = {"library": library.entries(archive, runs), "max_library_ids": library.MAX_LIBRARY_IDS}
        if parts:
            return data, 200
        return {
            **data,
            "scenarios": governance.catalog(),
            "max_calls": governance.MAX_CALLS,
            "providers": _providers(),
            "runs": runs,
        }, 200
    if len(parts) == 2 and parts[0] == "jobs":
        job = _job(parts[1])
        if job:
            job["stop_requested"] = job.pop("_control").requested
            return job, 200
        return {"error": "Unknown job"}, 404
    if len(parts) == 1:
        run = Store().load(parts[0])
        return (run, 200) if run else ({"error": "Unknown governance run"}, 404)
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    parts = _parts(path)
    try:
        if parts == ["library"]:
            return library.save(payload), 201
        if len(parts) == 3 and parts[0] == "library" and parts[2] == "delete":
            if library.delete(parts[1]):
                return {"deleted": True, "id": parts[1]}, 200
            return {"error": "找不到制度。"}, 404
        if parts == ["run"]:
            return start_run(payload), 202
    except LookupError as exc:
        return {"error": str(exc)}, 404
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except OSError:
        return {"error": "无法访问实验记录，请检查存储空间和权限。"}, 503
    if len(parts) == 3 and parts[0] == "jobs" and parts[2] == "stop":
        job = _job(parts[1])
        if not job:
            return {"error": "Unknown job"}, 404
        if not job["_control"].stop():
            return {"error": "实验已结束。"}, 409
        return {"stop_requested": True}, 202
    if len(parts) == 2 and parts[1] == "delete":
        if Store().delete(parts[0]):
            return {"deleted": True, "run_id": parts[0]}, 200
        return {"error": "Unknown governance run"}, 404
    return {"error": "Unknown endpoint"}, 404
