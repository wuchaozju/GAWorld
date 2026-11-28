"""Per-person, per-day checks against frozen synthetic fixture contracts."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .quality_gate import validate_gate


def overlap(start: int, end: int, low: int, high: int) -> int:
    return max(0, min(end, high) - max(start, low))


def assess_quality(
    agents: dict[str, dict], episodes: list[dict], decisions: list[dict], simulation: dict, gate: dict
) -> dict[str, Any]:
    gate = validate_gate(gate)
    daily, obligations = gate["daily"], gate["obligations"]
    horizon = simulation["horizon_s"]
    days = horizon // 86400
    fragments: dict[tuple[str, int], list[dict]] = defaultdict(list)
    fallbacks: Counter[tuple[str, int]] = Counter()
    failures: list[dict] = []
    cells: list[dict] = []
    for episode in episodes:
        start, end = episode["start_s"], episode["end_s"]
        if end <= start:
            continue  # Time integrity is reported by the physical checker.
        for day in range(max(0, start // 86400), min(days, (end - 1) // 86400 + 1)):
            fragments[(episode["agent_id"], day)].append(
                episode
                | {
                    "start_s": max(start, day * 86400) - day * 86400,
                    "end_s": min(end, (day + 1) * 86400) - day * 86400,
                }
            )
    for decision in decisions:
        intent = decision.get("intent", {})
        if intent.get("decision_mode") == "fallback":
            fallbacks[(intent["agent_id"], decision["sim_time_s"] // 86400)] += 1
    if horizon % 86400:
        failures.append({"code": "PARTIAL_AGENT_DAY", "horizon_s": horizon})
    for agent_id, agent in agents.items():
        for day in range(days):
            rows = sorted(fragments[(agent_id, day)], key=lambda row: (row["start_s"], row["end_s"]))
            seconds: Counter[str] = Counter()
            sequence: list[str] = []
            for row in rows:
                activity = row["activity"]
                seconds[activity] += row["end_s"] - row["start_s"]
                if not sequence or sequence[-1] != activity:
                    sequence.append(activity)
            weekday = (gate["epoch_weekday"] + day) % 7 < 5
            working = (
                (gate["epoch_weekday"] + day) % 7 in agent.get("work_weekdays", [0, 1, 2, 3, 4])
            ) and agent["occupation"] == "worker"
            closure_day = 0 if simulation["days"] <= 2 else 2
            affected = (
                working and agent["home_id"] == "home0" and simulation["disruption"] and day == closure_day
            )
            group = f"{agent['occupation']}|care={int(agent['care_obligation'])}|{'weekday' if weekday else 'weekend'}"
            work = sum(
                overlap(row["start_s"], row["end_s"], *obligations["work_window_s"])
                - overlap(row["start_s"], row["end_s"], *obligations["work_break_s"])
                for row in rows
                if row["activity"] == "work_or_study"
            )
            care = sum(
                overlap(row["start_s"], row["end_s"], *obligations["care_window_s"])
                for row in rows
                if row["activity"] == "care"
            )
            wake = next((row["start_s"] for row in rows if row["activity"] == "personal_care"), None)
            minimum_work = (
                (obligations["affected_work_min_s"] if affected else obligations["work_required_s"])
                if working
                else 0
            )
            required_care = obligations["care_required_s"] if agent["care_obligation"] else 0
            start_work = next((row["start_s"] for row in rows if row["activity"] == "work_or_study"), None)
            cell: dict[str, Any] = {
                "agent_id": agent_id,
                "day": day,
                "group": group,
                "activity_seconds": dict(seconds),
                "wait_fraction": seconds["wait"] / 86400,
                "activity_categories": len(seconds),
                "transitions": max(0, len(sequence) - 1),
                "fallback_decisions": fallbacks[(agent_id, day)],
                "wake_s": wake,
                "work_s": work,
                "care_s": care,
                "work_required_s": minimum_work,
                "care_required_s": required_care,
                "late_s": max(0, start_work - obligations["work_arrival_due_s"])
                if working and start_work is not None
                else 0,
                "missed_work": working and work < minimum_work,
                "missed_care": bool(required_care and care < required_care),
                "failure_codes": [],
            }

            def fail(code: str, actual: Any, expected: Any, cell: dict = cell) -> None:
                failures.append(
                    {
                        "code": code,
                        "agent_id": cell["agent_id"],
                        "day": cell["day"],
                        "group": cell["group"],
                        "actual": actual,
                        "expected": expected,
                    }
                )
                cell["failure_codes"].append(code)

            if (
                cell["wait_fraction"] > daily["max_wait_fraction"]
                or cell["activity_categories"] < daily["min_activity_categories"]
            ):
                fail(
                    "DEGENERATE_ROUTINE",
                    {"wait_fraction": cell["wait_fraction"], "categories": cell["activity_categories"]},
                    {
                        "max_wait_fraction": daily["max_wait_fraction"],
                        "min_categories": daily["min_activity_categories"],
                    },
                )
            if not daily["transition_range"][0] <= cell["transitions"] <= daily["transition_range"][1]:
                fail("ACTIVITY_TRANSITIONS", cell["transitions"], daily["transition_range"])
            if cell["fallback_decisions"] > daily["max_fallback_decisions"]:
                fail("REPEATED_REJECTION", cell["fallback_decisions"], daily["max_fallback_decisions"])
            if wake is None or abs(wake - agent["wake_s"]) > daily["wake_tolerance_s"]:
                fail("WAKE_ANCHOR", wake, agent["wake_s"])
            for activity in ("sleep", "personal_care", "meal"):
                low, high = daily[f"{activity}_s"]
                if not low <= seconds[activity] <= high:
                    fail("DAILY_ACTIVITY_DURATION", {activity: seconds[activity]}, [low, high])
            if any(
                row["end_s"] - row["start_s"] > gate["episode_max_s"].get(row["activity"], 0) for row in rows
            ):
                fail("ACTIVITY_DURATION", "episode outside allowed duration", gate["episode_max_s"])
            if not minimum_work <= work <= (obligations["work_required_s"] if working else 0):
                fail(
                    "WORK_OBLIGATION", work, [minimum_work, obligations["work_required_s"] if working else 0]
                )
            if seconds["work_or_study"] != work:
                fail("WORK_WINDOW", seconds["work_or_study"], work)
            if care != required_care:
                fail("CARE_OBLIGATION", care, required_care)
            if seconds["care"] != care:
                fail("CARE_WINDOW", seconds["care"], care)
            cells.append(cell)
    expected_unique = min(daily["min_unique_wake_times"], len({agent["wake_s"] for agent in agents.values()}))
    for day in range(days):
        actual_unique = len(
            {cell["wake_s"] for cell in cells if cell["day"] == day and cell["wake_s"] is not None}
        )
        if actual_unique < expected_unique:
            failures.append(
                {
                    "code": "SYNCHRONIZED_ROUTINE",
                    "day": day,
                    "actual": actual_unique,
                    "expected": expected_unique,
                }
            )
    groups: dict[str, dict] = {}
    for cell in cells:
        row = groups.setdefault(
            cell["group"],
            {
                "group": cell["group"],
                "agent_days": 0,
                "failed_agent_days": 0,
                "wait_seconds": 0,
                "work_seconds": 0,
                "care_seconds": 0,
                "fallback_decisions": 0,
            },
        )
        row["agent_days"] += 1
        row["failed_agent_days"] += bool(cell["failure_codes"])
        row["wait_seconds"] += cell["activity_seconds"].get("wait", 0)
        row["work_seconds"] += cell["work_s"]
        row["care_seconds"] += cell["care_s"]
        row["fallback_decisions"] += cell["fallback_decisions"]
    return {
        "passed": not failures,
        "failures": failures,
        "by_agent_day": cells,
        "by_group": [groups[key] for key in sorted(groups)],
    }


def audit_gate(gate: dict) -> dict:
    from .quality_examples import examples

    cases = examples()
    results = {}
    for name, (agents, episodes, simulation) in cases.items():
        result = assess_quality(agents, episodes, [], simulation, gate)
        results[name] = {
            "passed": result["passed"],
            "failure_codes": sorted({row["code"] for row in result["failures"]}),
        }
    positive = results.pop("positive")
    return {
        "passed": positive["passed"] and all(not case["passed"] for case in results.values()),
        "positive": positive,
        "negatives": results,
        "reference": "independent hand-constructed synthetic trajectories",
    }
