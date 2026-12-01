"""Rebuildable, fsynced logical projections; committed SQLite remains authority."""

from __future__ import annotations

import csv
import os
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from .contracts import canonical
from .execution import reservation_records
from .storage import Store, fsync_directory


def fault(point: str) -> None:
    """Fault-injection port; production performs no action."""


@contextmanager
def atomic_output(path: Path) -> Iterator[IO[str]]:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        yield handle
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    fsync_directory(path.parent)


def write_text(path: Path, text: str) -> None:
    with atomic_output(path) as handle:
        handle.write(text)


def run_report(
    result: dict, manifest: dict, provider: str, routing: dict | None, community: dict | None
) -> str:
    metrics = result["metrics"]
    status = "已完成" if manifest["status"] == "completed" else "验证未通过"
    model = "无模型运行" if provider == "none" else f"配置的模型提供方为 {provider}"
    lines = [
        "# HBE 合成居民运行报告",
        "",
        f"{status}。{metrics['agents']} 名居民运行 {metrics['days']} 个模拟日，实际活动片段 {metrics['episode_count']} 段。",
        f"硬约束违规 {len(result['violations'])} 项，合成质量检查失败 {len(result['quality_failures'])} 项。",
        "",
        "## 行动与决策",
        "",
        "逐人的实际起止时间见 `episodes.jsonl`。所选行动、拒绝和决策依据见 `decisions.jsonl`。",
        f"{model}。运行记录模型请求 {manifest['model_requests']} 次。",
    ]
    if manifest.get("response_mode") == "recorded":
        lines.append("本次使用已记录的响应重演，请求计数沿用记录。")
    if routing is not None:
        lines.append(
            f"共记录 {routing['routing_decisions']} 次路由决策，"
            f"其中使用回退策略 {routing['decision_modes'].get('fallback', 0)} 次。"
        )
    if community is not None:
        lines.append(
            f"共同活动共提出 {community['proposals']} 场，各版本累计承诺 {community['commitments']} 人次，"
            f"实际出席 {community['attendances']} 人次。"
        )
    lines.extend(
        ["", "## 证据范围", "", "尚未实证验证。以上计数来自本次合成运行，现实人群行为与干预效果仍待验证。"]
    )
    return "\n".join(lines) + "\n"


def write_exports(
    store: Store,
    directory: Path,
    *,
    trajectory: bool = True,
    observe_event: Callable[[dict], None] | None = None,
) -> dict[str, str]:
    paths = {
        "events": "events.jsonl",
        "ledger": "ledger.jsonl",
        "episodes": "episodes.jsonl",
        "decisions": "decisions.jsonl",
        "state": "state_final.json",
        "report": "report.md",
        "validation": "validation.json",
        "metrics": "metrics.json",
        "performance": "performance.json",
    }
    paths.update(
        {
            "receipts": "receipts.jsonl",
            "reservations": "reservations.jsonl",
            "profiles": "profiles.json",
            "households": "households.json",
            "obligations": "obligations.json",
            "parameters": "parameters.json",
            "provenance": "provenance.json",
            "config": "config.resolved.json",
            "config_yaml": "config.resolved.yaml",
            "capabilities": "capabilities.json",
            "dependencies": "dependencies.json",
            "inputs": "input_manifest.json",
            "fixture": "fixture.json",
            "quality_gate": "synthetic_quality_gate.json",
        }
    )
    accounts: dict[str, dict] = {}
    with (
        atomic_output(directory / "events.jsonl") as events,
        atomic_output(directory / "ledger.jsonl") as ledger,
        atomic_output(directory / "decisions.jsonl") as decisions,
        atomic_output(directory / "receipts.jsonl") as receipts,
    ):
        for encoded, event in store.event_records():
            if observe_event is not None:
                observe_event(event)
            events.write(encoded + "\n")
            if event["event_type"] in {"IntentProposed", "ActionRejected", "RecoverySelected"}:
                decisions.write(
                    canonical(
                        {
                            "event_id": event["event_id"],
                            "event_type": event["event_type"],
                            "sim_time_s": event["sim_time_s"],
                            "causation_id": event["causation_id"],
                            **event["payload"],
                        }
                    )
                    + "\n"
                )
            if event["event_type"] in {
                "ActionStarted",
                "ActionCompleted",
                "ActionInterrupted",
                "ActionCancelled",
                "ActionRejected",
            }:
                payload = event["payload"]
                status = {
                    "ActionStarted": "started",
                    "ActionCompleted": "completed",
                    "ActionInterrupted": "interrupted",
                    "ActionCancelled": "cancelled",
                    "ActionRejected": "rejected",
                }[event["event_type"]]
                receipts.write(
                    canonical(
                        {
                            "action_id": payload.get("action_id"),
                            "intent_id": payload.get("intent_id", payload.get("action_id")),
                            "status": status,
                            "sim_time_s": event["sim_time_s"],
                            "committed_event_ids": [event["event_id"]],
                            "failure_code": payload.get("reason_codes", []),
                            "committed_versions": {
                                d["entity_id"]: d["value"]["version"] if d["value"] else None
                                for d in event["state_deltas"]
                            },
                        }
                    )
                    + "\n"
                )
            for delta in event["state_deltas"]:
                key, value = delta["entity_id"], delta["value"]
                if not key.startswith("account:"):
                    continue
                deleted = value is None
                value = value or {"balance_minor": 0, "reserved_minor": 0}
                old = accounts.get(key, {"balance_minor": 0, "reserved_minor": 0})
                balance = value["balance_minor"] - old["balance_minor"]
                reserved = value["reserved_minor"] - old["reserved_minor"]
                if balance or reserved or event["commit_index"] == 1:
                    ledger.write(
                        canonical(
                            {
                                "schema_version": 1,
                                "entry_id": f"{event['event_id']}:{key}",
                                "event_id": event["event_id"],
                                "sim_time_s": event["sim_time_s"],
                                "account_id": key.removeprefix("account:"),
                                "entry_kind": "opening"
                                if event["commit_index"] == 1
                                else event["event_type"],
                                "balance_delta_minor": balance,
                                "reserved_delta_minor": reserved,
                                "balance_minor": value["balance_minor"],
                                "reserved_minor": value["reserved_minor"],
                                "action_id": event["payload"].get(
                                    "action_id", event["payload"].get("intent", {}).get("intent_id")
                                ),
                            }
                        )
                        + "\n"
                    )
                if deleted:
                    accounts.pop(key, None)
                else:
                    accounts[key] = value
            fault("export_row")
        for action in store.snapshot("action:").values():
            if action["status"] == "started":
                receipts.write(
                    canonical(
                        {
                            "action_id": action["action_id"],
                            "intent_id": action["action_id"],
                            "status": "ongoing_at_horizon",
                            "actual_start_s": action["start_s"],
                            "observed_until_s": action["settled_until_s"],
                            "planned_end_s": action["end_s"],
                            "completed": False,
                        }
                    )
                    + "\n"
                )
    for prefix, filename in (("episode:", "episodes.jsonl"),):
        with atomic_output(directory / filename) as handle:
            for row in store.snapshot(prefix).values():
                handle.write(canonical(row) + "\n")
                fault("export_row")
    for prefix, name in (
        ("profile:", "profiles"),
        ("household:", "households"),
        ("obligation:", "obligations"),
        ("parameter:", "parameters"),
        ("provenance:", "provenance"),
    ):
        write_text(directory / paths[name], canonical(store.snapshot(prefix)))
    with atomic_output(directory / paths["reservations"]) as handle:
        for action in store.snapshot("action:").values():
            if action["status"] == "started":
                for reservation in reservation_records(action):
                    handle.write(canonical(reservation) + "\n")
    if trajectory:
        paths["trajectory"] = "trajectory_15min.csv"
        fields = [
            "agent_id",
            "bucket_start_s",
            "start_s",
            "end_s",
            "duration_s",
            "activity",
            "location",
            "route_id",
            "action_id",
            "episode_id",
            "right_censored",
        ]
        horizon = store.get("meta:simulation")["horizon_s"]
        by_agent = defaultdict(list)
        for episode in store.snapshot("episode:").values():
            by_agent[episode["agent_id"]].append(episode)
        with atomic_output(directory / paths["trajectory"]) as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for agent_id in sorted(by_agent):
                for episode in sorted(by_agent[agent_id], key=lambda e: (e["start_s"], e["episode_id"])):
                    start, end = episode["start_s"], episode["end_s"]
                    while start < end:
                        bucket = start // 900 * 900
                        stop = min(end, bucket + 900)
                        row = {
                            field: episode[field]
                            for field in ("activity", "location", "route_id", "action_id", "episode_id")
                        }
                        writer.writerow(
                            row
                            | {
                                "agent_id": agent_id,
                                "bucket_start_s": bucket,
                                "start_s": start,
                                "end_s": stop,
                                "duration_s": stop - start,
                                "right_censored": episode["status"] == "ongoing" and end == horizon,
                            }
                        )
                        start = stop
                        fault("export_row")
    return paths
