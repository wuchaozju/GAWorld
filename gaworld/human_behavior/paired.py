"""Paired synthetic traffic outcomes, grouped by pre-intervention exposure."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .comparison import manifest_for_comparison
from .contracts import HBEError, digest
from .evaluation import evaluate
from .fixture import paired_base
from .quality import audit_gate
from .quality_gate import PAIRED_METRICS, frozen_gate
from .storage import Store, replay

PAIR_DIFFERENCE = ["meta:simulation.disruption", "queue:external:close", "queue:external:reopen"]


def _contract(treatment: Path, control: Path) -> tuple[dict, dict, dict, dict]:
    a, b = manifest_for_comparison(treatment), manifest_for_comparison(control)
    for field in (
        "code_fingerprint",
        "mechanism_version",
        "config_hash",
        "quality_gate_hash",
        "metric_schema_version",
        "comparability_epoch",
        "capability_manifest_hash",
        "dependency_lock_hash",
    ):
        if a[field] != b[field]:
            raise HBEError("VERSION_MISMATCH", f"pair differs in {field}")
    inputs = [json.loads((directory / "fixture.json").read_text()) for directory in (treatment, control)]
    treated, baseline = inputs
    common = paired_base(treated)
    if (
        treated["meta:simulation"]["disruption"] is not True
        or baseline["meta:simulation"]["disruption"] is not False
        or common != baseline
    ):
        raise HBEError("VERSION_MISMATCH", "pair differs beyond the registered intervention")
    day = 0 if baseline["meta:simulation"]["days"] <= 2 else 2
    for name, when, available in (("close", 27000, False), ("reopen", 36000, True)):
        expected = {
            "time_s": day * 86400 + when,
            "microstep": 0,
            "phase": 1,
            "sequence": 0,
            "kind": "external",
            "edge_id": "home0-work-main",
            "open": available,
        }
        if treated.get(f"queue:external:{name}") != expected:
            raise HBEError("VERSION_MISMATCH", "closure differs from registered intervention")
    for manifest in (a, b):
        if (
            manifest.get("paired_base_hash") != digest(common)
            or manifest.get("allowed_pair_difference") != PAIR_DIFFERENCE
        ):
            raise HBEError("VERSION_MISMATCH", "pair provenance differs")
    return a, b, treated, baseline


def _read_arm(directory: Path, fixture: dict) -> dict[str, Any]:
    with Store(directory / "state.sqlite") as store:
        initial = replay([next(iter(store.events()))])
        if initial != {key: value | {"schema_version": 1, "version": 1} for key, value in fixture.items()}:
            raise HBEError("VERSION_MISMATCH", "pair database differs from frozen input")
        store.verify()
        validation = evaluate(store, check_replay=False)
        daily: dict[tuple[str, int], dict] = {}
        for cell in validation["metrics"]["quality_by_agent_day"]:
            daily[(cell["agent_id"], cell["day"])] = dict.fromkeys(PAIRED_METRICS, 0) | {
                "work_s": cell["work_s"],
                "late_s": cell["late_s"],
                "late_count": int(cell["late_s"] > 0),
                "missed_work_days": int(cell["missed_work"]),
                "missed_care_days": int(cell["missed_care"]),
            }
        for episode in store.snapshot("episode:").values():
            if episode["activity"] != "commute":
                continue
            for day in range(episode["start_s"] // 86400, (episode["end_s"] - 1) // 86400 + 1):
                key = (episode["agent_id"], day)
                if key in daily:
                    daily[key]["travel_s"] += min(episode["end_s"], (day + 1) * 86400) - max(
                        episode["start_s"], day * 86400
                    )
        for action in store.snapshot("action:").values():
            key = (action["agent_id"], action["start_s"] // 86400)
            if key not in daily:
                continue
            if action["activity"] == "commute":
                daily[key]["fare_minor"] += action["cost_paid"]
                daily[key]["cancelled_trips"] += int(action["status"] == "interrupted")
            elif action["activity"] == "work_or_study":
                daily[key]["wage_minor"] += action["reward_paid"]
        balances = {
            key.removeprefix("account:"): value["balance_minor"]
            for key, value in store.snapshot("account:household").items()
        }
    residents: dict[str, dict] = {}
    for (aid, _day), values in daily.items():
        total = residents.setdefault(aid, dict.fromkeys(PAIRED_METRICS, 0))
        for key, value in values.items():
            total[key] += value
    return {
        "daily": daily,
        "residents": residents,
        "balances": balances,
        "summary": {
            "valid": validation["valid"],
            "quality_passed": validation["quality_passed"],
            "violations": validation["violations"],
            "quality_failures": validation["quality_failures"],
            "quality_by_group": validation["metrics"]["quality_by_group"],
            "performance": json.loads((directory / "performance.json").read_text()),
        },
    }


def paired_report(treatment: Path, control: Path) -> dict[str, Any]:
    a, b, treated, baseline = _contract(treatment, control)
    gate = frozen_gate(treatment)
    audit = audit_gate(gate)
    arms = {"treatment": _read_arm(treatment, treated), "control": _read_arm(control, baseline)}
    agents = {
        key.removeprefix("agent:"): value for key, value in baseline.items() if key.startswith("agent:")
    }
    route_exposed = {
        aid
        for aid, agent in agents.items()
        if agent["occupation"] == "worker" and agent["home_id"] == "home0"
    }
    affected_households = {agents[aid]["household_id"] for aid in route_exposed}
    failures: list[dict] = []
    if not route_exposed:
        failures.append({"code": "NO_ROUTE_EXPOSURE"})
    residents, day_rows, households = [], [], []
    groups: dict[str, dict] = {}
    for aid, agent in sorted(agents.items()):
        exposure = (
            "route_exposed"
            if aid in route_exposed
            else "household_only"
            if agent["household_id"] in affected_households
            else "unexposed"
        )
        left, right = (arms[arm]["residents"][aid] for arm in ("treatment", "control"))
        delta = {key: left[key] - right[key] for key in sorted(PAIRED_METRICS)}
        expected = gate["paired_delta_ranges"]["route_exposed" if aid in route_exposed else "unexposed"]
        for key, value in delta.items():
            if not expected[key][0] <= value <= expected[key][1]:
                failures.append(
                    {
                        "code": "PAIR_DELTA",
                        "agent_id": aid,
                        "metric": key,
                        "actual": value,
                        "expected": expected[key],
                    }
                )
        residents.append(
            {
                "agent_id": aid,
                "occupation": agent["occupation"],
                "care_obligation": agent["care_obligation"],
                "household_id": agent["household_id"],
                "exposure": exposure,
                "treatment": left,
                "control": right,
                "delta": delta,
            }
        )
        group_name = f"{exposure}|{agent['occupation']}|care={int(agent['care_obligation'])}"
        group = groups.setdefault(
            group_name, {"group": group_name, "residents": 0, "total_delta": dict.fromkeys(PAIRED_METRICS, 0)}
        )
        group["residents"] += 1
        for key, value in delta.items():
            group["total_delta"][key] += value
        closure_day = 0 if baseline["meta:simulation"]["days"] <= 2 else 2
        for day in range(baseline["meta:simulation"]["days"]):
            daily_left, daily_right = (arms[arm]["daily"][(aid, day)] for arm in ("treatment", "control"))
            day_rows.append(
                {
                    "agent_id": aid,
                    "day": day,
                    "exposure": exposure,
                    "period": "before" if day < closure_day else "during" if day == closure_day else "after",
                    "treatment": daily_left,
                    "control": daily_right,
                    "delta": {key: daily_left[key] - daily_right[key] for key in sorted(PAIRED_METRICS)},
                }
            )
    for household in sorted(arms["control"]["balances"]):
        left, right = (arms[arm]["balances"][household] for arm in ("treatment", "control"))
        exposed = household in affected_households
        bounds = gate["paired_delta_ranges"][
            "exposed_household_balance_minor" if exposed else "unexposed_household_balance_minor"
        ]
        if not bounds[0] <= left - right <= bounds[1]:
            failures.append(
                {
                    "code": "HOUSEHOLD_DELTA",
                    "household_id": household,
                    "actual": left - right,
                    "expected": bounds,
                }
            )
        households.append(
            {
                "household_id": household,
                "exposed": exposed,
                "treatment_balance_minor": left,
                "control_balance_minor": right,
                "delta_balance_minor": left - right,
            }
        )
    period_totals: dict[str, dict] = {}
    for row in day_rows:
        group = period_totals.setdefault(
            row["period"],
            {
                "period": row["period"],
                "agent_days": 0,
                "treatment": dict.fromkeys(PAIRED_METRICS, 0),
                "control": dict.fromkeys(PAIRED_METRICS, 0),
            },
        )
        group["agent_days"] += 1
        for arm in ("treatment", "control"):
            for key, value in row[arm].items():
                group[arm][key] += value
    passed = (
        not failures
        and audit["passed"]
        and all(arm["summary"]["valid"] and arm["summary"]["quality_passed"] for arm in arms.values())
    )
    return {
        "schema_version": 1,
        "passed": passed,
        "empirical_status": "pending",
        "evidence_kind": "synthetic_paired_mechanism_test",
        "quality_gate_hash": a["quality_gate_hash"],
        "paired_base_hash": a["paired_base_hash"],
        "input_hashes": {"treatment": a["input_hash"], "control": b["input_hash"]},
        "allowed_pair_difference": PAIR_DIFFERENCE,
        "gate_audit": audit,
        "failures": failures,
        "arms": {arm: value["summary"] for arm, value in arms.items()},
        "residents": residents,
        "agent_days": day_rows,
        "households": households,
        "exposure_groups": [groups[key] for key in sorted(groups)],
        "period_descriptions": [
            period_totals[key] for key in ("before", "during", "after") if key in period_totals
        ],
    }
