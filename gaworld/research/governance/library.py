"""Reusable rules with frozen evidence from one completed, owned comparison.

Removing the original run does not remove a saved rule. Removing the rule
prevents new selections, without rewriting experiments already submitted.
"""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

from gaworld.research import workspaces
from gaworld.worlds import paths

from .store import Store
from .transfer import guidance

MAX_LIBRARY_IDS = 4
_ID = re.compile(r"rule-[a-f0-9]{24}")
_UNKNOWN = "找不到制度，可能已删除或不在当前工作区。"


def _metrics(run: dict[str, Any], arm: str) -> list[dict[str, Any]]:
    """Follow the outcome order and preference directions of the saved experiment."""
    design, summary = run["design"], run["summary"]
    return [
        {
            "key": key,
            "label": label,
            "lower": key in design.get("lower", ()),
            "neutral": key in design.get("neutral", ()),
            "unit": design.get("units", {}).get(key, "number" if key.endswith("_count") else "ratio"),
            "control": summary["control"][key]["mean"],
            **{field: summary[arm][key][field] for field in ("mean", "delta", "interval", "better", "worse")},
        }
        for key, label in design["metrics"].items()
    ]


def _failures(run: dict[str, Any], arm: str, metrics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One worst observed pair per outcome, primary first. Ties are not failures."""
    examples = []
    for metric in metrics:
        if metric["neutral"]:
            continue
        key = metric["key"]
        sign = 1 if metric["lower"] else -1
        worst = 0.0
        example = None
        for pair in run["trials"]:
            control = pair["metrics"]["control"][key]
            value = pair["metrics"][arm][key]
            loss = sign * (value - control)
            if loss > worst:
                worst = loss
                example = {"seed": pair["seed"], "metric": key, "control": control, "value": value}
        if example:
            examples.append(example)
    return examples


def _snapshot(run: dict[str, Any], arm: str, note: str) -> dict[str, Any]:
    config, design = run["config"], run["design"]
    if arm == "control" or arm not in config["interventions"]:
        raise ValueError("只能保存这次实验中已运行的干预组。")
    if not run["trials"] or len(run["trials"]) != config["trials"]:
        raise ValueError("实验数据不完整，无法保存制度。")
    metrics = _metrics(run, arm)
    model = run.get("model", {})
    return {
        "id": "rule-" + uuid.uuid4().hex[:24],
        "created_at": time.time(),
        "note": note,
        "run_id": run["id"],
        "source_created_at": run["created_at"],
        "source": run.get("source", ""),
        "source_ids": config.get("library_ids", []) if arm == "custom" else [],
        "arm": arm,
        "title": design["arms"][arm],
        "rule": design["instructions"][arm],
        "guidance": guidance(config["scenario"], arm, design["instructions"][arm]),
        "control_rule": design["instructions"]["control"],
        "scenario_title": design["title"],
        "hypothesis": design.get("hypothesis", ""),
        **{key: design[key] for key in ("setup", "question", "theory", "rounds")},
        **{key: config[key] for key in ("scenario", "mode", "team_size", "seed", "trials", "provider")},
        "model": model.get("model", ""),
        "model_hash": model.get("config_hash", ""),
        "offline": design["offline"] if config["mode"] == "offline" else "",
        "decisions": run["decisions"],
        "metrics": metrics,
        "label_effects": run.get("label_effects") if arm != "custom" else None,
        "adverse": [
            m["key"] for m in metrics[1:] if not m["neutral"] and m["delta"] * (1 if m["lower"] else -1) > 0
        ],
        "failures": _failures(run, arm, metrics),
        "caveat": (
            "离线演示只反映预设行为。" if config["mode"] == "offline" else "结果只适用于本次模型和任务设置。"
        )
        + "复验只传递文字约定，原场景的强制约束不随之迁移。更换场景、团队或模型后需要重新检验。",
    }


def save(payload: dict[str, Any]) -> dict[str, Any]:
    """Only the note may be supplied by the user. Evidence comes from the archive."""
    if not isinstance(payload, dict) or payload.keys() - {"run_id", "arm", "note"}:
        raise ValueError("请选择已有实验和干预组，证据由系统读取。")
    run_id, arm, note = payload.get("run_id"), payload.get("arm"), payload.get("note", "")
    if not isinstance(run_id, str) or not isinstance(arm, str) or not run_id or not arm:
        raise ValueError("请选择实验记录和干预组。")
    if not isinstance(note, str) or len(note) > 200:
        raise ValueError("制度备注最多 200 字。")
    archive = Store()
    run = archive.load(run_id)
    if run is None:
        raise LookupError("找不到原实验。")
    try:
        item = _snapshot(run, arm, note.strip())
    except (KeyError, TypeError, AttributeError):
        raise ValueError("原实验缺少完整的配对结果。") from None
    path = archive.root / "library" / f"{item['id']}.json"
    paths.atomic_write_json(str(path), {**item, **workspaces.stamp()})
    return {**item, "source_available": True}


def _read(archive: Store, identifier: str) -> dict[str, Any] | None:
    if not _ID.fullmatch(identifier):
        return None
    path = archive.root / "library" / f"{identifier}.json"
    if path.is_symlink():
        return None
    item = paths.read_json_file(str(path))
    if (
        not isinstance(item, dict)
        or item.get("id") != identifier
        or not isinstance(item.get("run_id"), str)
        or not isinstance(item.get("rule"), str)
        or not item["rule"].strip()
        or not isinstance(item.get("created_at"), (int, float))
        or not workspaces.visible(item)
    ):
        return None
    return {key: value for key, value in item.items() if key not in ("owner", "owner_id", "world_id")}


def entries(archive: Store, runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    available = {run["id"] for run in runs}
    items = []
    for path in (archive.root / "library").glob("rule-*.json"):
        if item := _read(archive, path.stem):
            item["source_available"] = item["run_id"] in available
            items.append(item)
    return sorted(items, key=lambda row: row["created_at"], reverse=True)


def delete(identifier: str) -> bool:
    archive = Store()
    if _read(archive, identifier) is None:
        return False
    try:
        (archive.root / "library" / f"{identifier}.json").unlink()
    except FileNotFoundError:
        return False
    return True


def resolve(library_ids: list[str], *, archive: Store | None = None) -> tuple[str, list[dict[str, Any]]]:
    """Freeze authorized entries in request order. Only rule text goes to agents."""
    if (
        not isinstance(library_ids, list)
        or not 1 <= len(library_ids) <= MAX_LIBRARY_IDS
        or not all(isinstance(identifier, str) for identifier in library_ids)
        or len(set(library_ids)) != len(library_ids)
    ):
        raise ValueError(f"请选择 1 至 {MAX_LIBRARY_IDS} 条不同的制度。")
    archive = archive or Store()
    items = []
    for identifier in library_ids:
        item = _read(archive, identifier)
        if item is None:
            raise LookupError(_UNKNOWN)
        items.append(item)
    rule = "\n".join(item.get("guidance", item["rule"]) for item in items)
    if len(rule) > 1800:
        raise ValueError("组合制度最多 1800 字，请减少选择。")
    return rule, items
