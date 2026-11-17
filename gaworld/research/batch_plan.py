"""One cell of an experiment matrix: the protocol it runs and the config it runs on.

A cell is one (provider x city x repeat x seed) combination. Everything a
cell needs is decided here, so the dashboard and an exported experiment
package build the same cell from the same record.
"""

from __future__ import annotations

import copy
from typing import Any

from gaworld.research import batch_inputs
from gaworld.research.protocol import DEFAULT_CALL_BUDGET, Protocol

__all__ = ["cell_config", "cell_protocol", "preflight"]


def cell_protocol(record: dict[str, Any], cell: dict[str, Any]) -> Protocol:
    """The protocol for one cell: its provider, its seed and its frozen sample."""
    data = copy.deepcopy(record["protocol"])
    entry = record["inputs"][cell["city"]]
    data["sim_provider"] = cell["provider"]
    data.setdefault("validity", {})["seeds"] = [cell["seed"]]
    data["sample"] = {
        "city": entry["city"],
        "agent_ids": entry["agent_ids"],
        "seed_identity": {"city": entry["city"], "sha256": entry["assets"]["csv_path"]["sha256"]},
    }
    return Protocol.from_dict(data)


def cell_config(
    record: dict[str, Any], cell: dict[str, Any], *, base_config: dict[str, Any]
) -> dict[str, Any]:
    """The engine config for one cell, with the frozen inputs applied.

    The model is checked against the fingerprint the batch was frozen with:
    a model that moved since the export is refused, never silently used.
    """
    config = batch_inputs.materialize(base_config, record["inputs"][cell["city"]])
    provider = (config.get("llm", {}).get("providers") or {}).get(cell["provider"])
    if (
        not provider
        or batch_inputs.public_model(provider) != record["models"][cell["provider"]]
        or batch_inputs.model_fingerprint(provider) != record["model_fingerprints"][cell["provider"]]
    ):
        raise ValueError("模型配置已变化或本机缺少对应模型，请恢复配置或创建新批次")
    return config


def preflight(
    record: dict[str, Any],
    *,
    base_config: dict[str, Any],
    repo_root: str,
    preflight_fn: Any = None,
) -> dict[str, Any]:
    """Everything that must hold before the batch may run.

    *preflight_fn* is the protocol-level check, asked of the layer that
    knows the caller's quota: the dashboard passes the one that applies the
    member's own call budget; an exported package runs with no server and
    has no member budget to apply, so it takes the default.
    """
    from gaworld.core.comparability import CURRENT_EPOCH
    from gaworld.research import preflight as pf
    from gaworld.research.provider_check import inspect_provider

    def check_protocol(protocol: Protocol, config: dict[str, Any]) -> dict[str, Any]:
        if preflight_fn is not None:
            return preflight_fn(protocol, config)
        return pf.preflight(protocol, base_config=config, repo_root=repo_root)

    errors, warnings, checks = [], [], []
    provider_checks = {}
    total = 0
    if record["epoch"] != CURRENT_EPOCH:
        errors.append("实验包的代码可比性版本与本机不同，请使用对应版本的 GAWorld")
    for provider in record["matrix"]["providers"]:
        result = inspect_provider(base_config, provider, local=True)
        provider_checks[provider] = result
        if result["status"] in {"unconfigured", "missing_key", "connection_failed", "model_missing"}:
            errors.append(f"模型 {provider}: {result['status']}")
    if any((base_config.get(key) or {}).get("enabled") for key in ("news", "city_news", "real_work")):
        warnings.append("外部新闻、网络及真实工作数据可能随时间变化；冻结配置不能保证外部数据完全复现。")
    for cell in record["cells"]:
        try:
            config = cell_config(record, cell, base_config=base_config)
            protocol = cell_protocol(record, cell)
            pf.check_runtime_compatibility(protocol, config, repo_root)
            check = check_protocol(protocol, config)
            total += check["budget"]["estimated_calls"]
            errors.extend(f"{cell['id']}: {error}" for error in check["errors"])
            warnings.extend(check["warnings"])
            checks.append({"cell_id": cell["id"], **check})
        except (ValueError, OSError) as exc:
            errors.append(f"{cell['id']}: {exc}")
    limit = int((base_config.get("research_workbench") or {}).get("batch_call_budget", DEFAULT_CALL_BUDGET))
    if total > limit:
        errors.append(f"批次估算调用量 {total:,} 超过上限 {limit:,}，请减少重复次数、样本或天数")
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": list(dict.fromkeys(warnings)),
        "estimated_calls": total,
        "limit": limit,
        "tasks": len(record["cells"]),
        "worlds": len(record["cells"]) * len(record["protocol"]["conditions"]),
        "checks": checks,
        "provider_checks": provider_checks,
    }
