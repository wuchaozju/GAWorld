"""Compare day-aligned work observations without mixing minutes into state scores."""

from __future__ import annotations

import json
from pathlib import Path


def read_work_days(directory: Path) -> list[dict]:
    path = directory / "records" / "technology.daily.jsonl"
    try:
        with path.open(encoding="utf-8") as stream:
            by_day = {}
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:  # The live recorder may still be writing the tail.
                    continue
                if isinstance(row, dict) and type(row.get("day")) is int:
                    by_day[row["day"]] = row
    except FileNotFoundError:
        return []
    return [by_day[day] for day in sorted(by_day)]


def compare_work(report: dict, directories: dict[str, Path]) -> None:
    days = {key: read_work_days(directory) for key, directory in directories.items()}
    if not any(days.values()):
        return
    baseline = {row["day"]: row for row in days.get(report["baseline_id"], []) if row.get("observed")}
    comparisons = []
    for world in report["worlds"]:
        rows = days.get(world["id"], [])
        observed = [row for row in rows if row.get("observed")]
        if not observed:
            report["summary"].append(f"{world['label']}：没有逐步工作任务记录。")
            continue
        for row in observed:
            base = baseline.get(row["day"])
            rate = row["adoption_rate"]
            mean_minutes = row["completed_minutes"] / row["completed"] if row["completed"] else None
            base_minutes = (
                base["completed_minutes"] / base["completed"] if base and base["completed"] else None
            )
            comparisons.append(
                {
                    "world_id": world["id"],
                    **{k: v for k, v in row.items() if not k.startswith("_")},
                    "mean_completed_minutes": mean_minutes,
                    "mean_completed_minutes_delta": mean_minutes - base_minutes
                    if mean_minutes is not None and base_minutes is not None
                    else None,
                    "completed_delta": row["completed"] - base["completed"] if base else None,
                    "adoption_rate_delta": rate - base["adoption_rate"]
                    if base and rate is not None and base["adoption_rate"] is not None
                    else None,
                }
            )
        last = observed[-1]
        started = sum(r["started"] for r in observed)
        completed = sum(r["completed"] for r in observed)
        minutes = sum(r["completed_minutes"] for r in observed)
        rate = last["adoption_rate"]
        adoption = (
            f"{rate:.1%}（{last['adopters']}/{last['eligible']} 人）" if rate is not None else "无可使用者"
        )
        timing = f"，已完成任务平均 {minutes / completed:.1f} 工作分钟" if completed else ""
        report["summary"].append(
            f"{world['label']}：第 {last['day']} 天采用率 {adoption}。"
            f"观测期内启动 {started} 项，完成 {completed} 项，期末未完 {last['unfinished']} 项{timing}。"
        )
    report["technology_daily"] = comparisons
