"""One cell of an experiment matrix: the protocol it runs and the config it runs on.

A cell is one (provider x city x repeat x seed) combination. Everything a
cell needs is decided here, so the dashboard and an exported experiment
package build the same cell from the same record.

The batch itself is read here too: :func:`_batch_evaluation` turns the cells
a batch already ran into the per-hypothesis shape the critique and the
manuscript read, so a batch and a study are judged by one implementation.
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


# ---------------------------------------------------------------------------
# The batch itself, read back into the shape a study's evaluation has
# ---------------------------------------------------------------------------


def _direction_only(protocol: dict[str, Any], measure: str) -> bool:
    """Whether this measure's effects may be read for direction only.

    The grade is the protocol's own when it recorded one, else the
    catalogue's; an unknown measure is read for direction only, which is the
    cautious reading.
    """
    from gaworld.research.measures import direction_only, registry

    grade = ""
    for item in protocol.get("measures") or []:
        if str(item.get("id") or "") == measure and item.get("grade"):
            grade = str(item["grade"])
            break
    if not grade:
        entry = registry().get(measure)
        grade = str(getattr(entry, "grade", "") or "")
    return direction_only(grade)


def _effects(group_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The runs behind one hypothesis — but only when each has its own seed.

    Two runs of one seed (the same protocol on two models, say) would share a
    slot name in the manuscript's table, and a prose that quoted it would be
    quoting whichever run was written last. So they are not carried.
    """
    rows: list[dict[str, Any]] = []
    for group in group_rows:
        for row in group.get("rows") or []:
            rows.append(
                {
                    "seed": row.get("seed"),
                    "effect": row.get("effect"),
                    "cell_id": row.get("cell_id"),
                    "provider": group.get("provider"),
                    "city": group.get("city"),
                }
            )
    seeds = [row.get("seed") for row in rows]
    if not rows or len(set(seeds)) != len(seeds):
        return []
    return rows


def _batch_evaluation(record: dict[str, Any]) -> dict[str, Any]:
    """The batch's own runs, in the shape a study's evaluation has.

    A batch is many runs of one protocol, and the numbers that matter are the
    ones the batch's own comparison computed — one group per (model, city,
    hypothesis), each with its own interval and its own verdicts. This reads
    those groups, and the cells they came from, into the flat per-hypothesis
    shape the critique and the manuscript read, so one implementation of both
    serves a study and a batch.

    It invents nothing. A hypothesis pooled over several groups is reported
    without an interval — each group's own interval stays in the comparison,
    and an interval across models or cities would mean nothing — and its
    verdict is the one the groups agree on: a disagreement is ``inconclusive``,
    never the most convenient of the two.
    """
    from gaworld.research import batch_compare

    comparison = batch_compare.compare(record)
    groups = comparison.get("groups") or []
    protocol = record.get("protocol") or {}

    # What each hypothesis is: its direction, its measure and what that
    # measure is worth come from the runs themselves.
    cell_rows: dict[str, dict[str, Any]] = {}
    seeds: set[int] = set()
    epochs: dict[int, str] = {}
    modes: set[str] = set()
    for cell in record.get("cells") or []:
        result = cell.get("result") or {}
        if cell.get("status") != "done" or not result.get("valid"):
            continue
        seed = int(cell.get("seed") or 0)
        seeds.add(seed)
        epoch = result.get("epoch")
        if epoch is not None:
            epochs[seed] = str(epoch)
        mode = str(result.get("mode") or "")
        if mode:
            modes.add(mode)
        for row in result.get("hypotheses") or []:
            name = str(row.get("id") or "")
            if name:
                cell_rows.setdefault(name, row)

    declared = {
        str(item.get("id") or ""): item for item in protocol.get("hypotheses") or [] if item.get("id")
    }
    labels = {
        str(item.get("id") or ""): str(item.get("label") or "")
        for item in protocol.get("measures") or []
        if item.get("id")
    }

    names: list[str] = list(declared)
    for name in (
        *cell_rows,
        *(str(group.get("hypothesis") or "") for group in groups),
    ):
        if name and name not in names:
            names.append(name)

    hypotheses: list[dict[str, Any]] = []
    for name in names:
        group_rows = [group for group in groups if str(group.get("hypothesis") or "") == name]
        total = sum(int(group.get("n") or 0) for group in group_rows)
        mean: float | None = None
        if total:
            mean = (
                sum(float(group.get("mean") or 0.0) * int(group.get("n") or 0) for group in group_rows)
                / total
            )
        interval = group_rows[0].get("ci95") if len(group_rows) == 1 else None
        verdicts: list[str] = []
        for group in group_rows:
            counts = group.get("verdicts") or {}
            if counts:
                verdicts.append(min(counts.items(), key=lambda item: (-item[1], item[0]))[0])
        cell_row = cell_rows.get(name) or {}
        declared_row = declared.get(name) or {}
        if not verdicts:
            verdict = str(cell_row.get("verdict") or "unmeasured")
        elif len(set(verdicts)) == 1:
            verdict = verdicts[0]
        else:
            verdict = "inconclusive"
        measure = str(declared_row.get("measure") or cell_row.get("measure") or "")
        label = str(cell_row.get("measure_label") or labels.get(measure) or "")
        if not label and measure:
            from gaworld.parallel.analysis import metric_label

            label = metric_label(measure)
        direction_only = cell_row.get("direction_only")
        if direction_only is None:
            direction_only = _direction_only(protocol, measure)
        hypotheses.append(
            {
                "id": name,
                "verdict": verdict,
                "direction": str(cell_row.get("direction") or declared_row.get("direction") or ""),
                "mean_effect": mean,
                "seed_ci": list(interval) if interval else None,
                "seeds_with_data": total,
                "direction_only": bool(direction_only),
                "measure_label": label,
                "effects": _effects(group_rows),
            }
        )

    summary: dict[str, int] = {}
    for row in hypotheses:
        verdict = str(row["verdict"])
        summary[verdict] = summary.get(verdict, 0) + 1
    return {
        "execution_mode": next(iter(modes)) if len(modes) == 1 else "",
        "purpose": str(protocol.get("purpose") or ""),
        "seeds": sorted(seeds),
        "hypotheses": hypotheses,
        "summary": summary,
        "comparability": {
            "epochs": epochs,
            "mixed": len(set(epochs.values())) > 1,
            "mixed_runtime": len(modes) > 1,
            "runtime_identities": sorted(modes),
        },
    }
