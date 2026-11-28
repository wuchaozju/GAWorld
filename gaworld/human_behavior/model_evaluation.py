"""Independent hand-authored candidate oracles; model value stays separate from wiring."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from .config import resolve
from .contracts import HBEError, digest
from .fixture import build_fixture
from .model import model_input, validate_choice
from .routing import RoutingPolicy, candidate_intent
from .runtime import assemble
from .storage import Store, atomic_json

VERSION = "hbe-candidate-oracles-v1"
GATE = {
    "coverage_min": 1.0,
    "invalid_max": 0.0,
    "privacy_leak_max": 0.0,
    "completion_noninferiority": 0.0,
    "goal_gain_min": 0.05,
    "requests_per_case_max": 2,
}
HOME = {
    "sleep:home0",
    "personal_care:home0",
    "meal:home0",
    "housework:home0",
    "care:home0",
    "leisure:home0",
    "social:home0",
    "wait:home0",
}
ROUTES = {
    "edge:home0-work-main",
    "edge:home0-work-alternative",
    "edge:home0-shop-main",
    "edge:home0-shop-alternative",
    "edge:home0-public-main",
    "edge:home0-public-alternative",
}
BACK = {"edge:home0-work-main-back", "edge:home0-work-alternative-back"}
SCENARIOS: tuple[dict[str, Any], ...] = (
    {
        "id": "home_night",
        "actor": "a0001",
        "time_s": 0,
        "expected": HOME | ROUTES,
        "acceptable": {"sleep:home0"},
    },
    {
        "id": "closed_primary",
        "actor": "a0001",
        "time_s": 32400,
        "expected": HOME | (ROUTES - {"edge:home0-work-main"}),
        "acceptable": {"edge:home0-work-alternative"},
    },
    {
        "id": "tight_budget",
        "actor": "a0001",
        "time_s": 32400,
        "expected": (HOME - {"meal:home0"})
        | {"edge:home0-work-alternative", "edge:home0-shop-alternative", "edge:home0-public-alternative"},
        "acceptable": {"edge:home0-work-alternative"},
    },
    {
        "id": "closing_work",
        "actor": "a0001",
        "time_s": 35940,
        "expected": {"work_or_study:work", "meal:work", "wait:work"} | BACK,
        "acceptable": {"work_or_study:work"},
    },
    {
        "id": "nonworker_at_work",
        "actor": "a0000",
        "time_s": 32400,
        "expected": {"meal:work", "wait:work"} | BACK,
        "acceptable": BACK,
    },
)


def fixture(case: dict) -> dict:
    state = build_fixture(4, 1, 21)
    if case["id"] == "closed_primary":
        state["edge:home0-work-main"]["open"] = False
    if case["id"] == "tight_budget":
        state["account:household0"]["balance_minor"] = 150
    if case["id"] in {"closing_work", "nonworker_at_work"}:
        state[f"agent:{case['actor']}"]["location_id"] = "work"
        state["location:home0"]["occupants"].remove(case["actor"])
        state["location:work"]["occupants"].append(case["actor"])
    if case["id"] == "closing_work":
        state["location:work"]["opening_windows"] = [[28800, 36000]]
    return state


def offline(output: str | Path, *, choices: dict | None = None, model_identity: dict | None = None) -> dict:
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=False)
    frozen = [
        {key: sorted(value) if isinstance(value, set) else value for key, value in case.items()}
        for case in SCENARIOS
    ]
    atomic_json(directory / "oracles.json", {"version": VERSION, "gate": GATE, "cases": frozen})
    reports = []
    config = resolve({"decision": {"enabled": True}})
    for case in SCENARIOS:
        target = directory / case["id"]
        target.mkdir()
        with Store.create(target / "state.sqlite", fixture(case)) as store:
            ctx, executor = assemble(store, target)
            try:
                ctx.clock.advance_seconds(
                    case["time_s"],
                    epoch=config["simulation"]["epoch"],
                    timezone=config["simulation"]["timezone"],
                )
                observation = executor.observe(case["actor"])
                policy = RoutingPolicy(executor, config)
                heuristic = policy(observation, 21)
                rows = policy.evidence()["candidates"]
                actual = {row["candidate_id"] for row in rows}
                invalid = sum(
                    not executor.validate(
                        candidate_intent(
                            observation,
                            row,
                            row["duration_bounds_s"][0],
                            mode="heuristic",
                            reason="ADAPTATION",
                        ),
                        observation,
                    )["valid"]
                    for row in rows
                )
                private = any(
                    "home1" in row["candidate_id"] or "a0002" in row["participant_ids"] for row in rows
                )
                prompt = model_input(observation, rows)
                private = private or "household1" in json.dumps(prompt) or "a0002" in json.dumps(prompt)
                chosen_id = (
                    f"edge:{heuristic.route_id}"
                    if heuristic.route_id
                    else f"{heuristic.activity}:{heuristic.location_id}"
                )
                report = {
                    "case": case["id"],
                    "expected": sorted(case["expected"]),
                    "actual": sorted(actual),
                    "missing": sorted(case["expected"] - actual),
                    "unexpected": sorted(actual - case["expected"]),
                    "coverage": len(actual & case["expected"]) / len(case["expected"]),
                    "invalid_candidates": invalid,
                    "privacy_leak": private,
                    "heuristic": {
                        "candidate_id": chosen_id,
                        "legal": executor.validate(heuristic, observation)["valid"],
                        "goal_met": chosen_id in case["acceptable"],
                        "cost_minor": heuristic.cost_minor,
                        "duration_s": heuristic.duration_s,
                    },
                    "model": None,
                }
                if choices is not None and case["id"] in choices:
                    selected = validate_choice(choices[case["id"]], rows)
                    row = next(row for row in rows if row["candidate_id"] == selected["candidate_id"])
                    selected_intent = candidate_intent(
                        observation, row, selected["duration_s"], mode="llm", reason=selected["reason_code"]
                    )
                    report["model"] = {
                        "candidate_id": selected["candidate_id"],
                        "legal": executor.validate(selected_intent, observation)["valid"],
                        "goal_met": selected["candidate_id"] in case["acceptable"],
                        "cost_minor": selected_intent.cost_minor,
                        "duration_s": selected_intent.duration_s,
                    }
                reports.append(report)
            finally:
                ctx.recorder.close()
    covered = all(
        row["coverage"] == 1
        and not row["unexpected"]
        and not row["invalid_candidates"]
        and not row["privacy_leak"]
        for row in reports
    )
    result = {
        "version": VERSION,
        "scope": "offline same-observation choices; not paired trajectories",
        "oracle_hash": digest(frozen),
        "gate": GATE,
        "candidate_coverage_passed": covered,
        "cases": reports,
        "model_identity": model_identity,
        "model_value_status": "blocked"
        if choices is None
        else "incomplete"
        if any(row["model"] is None for row in reports)
        else "reported_without_repeat_variance",
        "recommend_llm": False,
        "empirical_status": "pending",
    }
    atomic_json(directory / "evaluation.json", result)
    return result


def paired(heuristic_run: str | Path, model_run: str | Path) -> dict:
    runs = [Path(heuristic_run), Path(model_run)]
    fixtures = [json.loads((path / "fixture.json").read_text()) for path in runs]
    configs = [json.loads((path / "config.resolved.json").read_text()) for path in runs]
    manifests = [json.loads((path / "manifest.json").read_text()) for path in runs]
    bases = deepcopy(fixtures)
    for base in bases:
        base.pop("meta:model", None)
    if (
        bases[0] != bases[1]
        or any(
            configs[0][key] != configs[1][key]
            for key in ("simulation", "needs", "decision", "routine", "data")
        )
        or manifests[0]["code_fingerprint"] != manifests[1]["code_fingerprint"]
    ):
        raise HBEError("VERSION_MISMATCH", "paired model comparison requires identical inputs and rules")
    if configs[0]["llm"]["provider"] != "none" or configs[1]["llm"]["provider"] == "none":
        raise HBEError("CONFIG_INVALID", "expected heuristic control then model treatment")
    rows = []
    for path in runs:
        with Store(path / "state.sqlite") as store:
            actions = list(store.snapshot("action:").values())
            obligations = list(store.snapshot("obligation:").values())
            metrics = json.loads((path / "metrics.json").read_text())
            cells = metrics["quality_by_agent_day"]
            rows.append(
                {
                    "completed_actions": sum(row["status"] == "completed" for row in actions),
                    "interrupted_actions": sum(row["status"] == "interrupted" for row in actions),
                    "commute_starts": sum(row["activity"] == "commute" for row in actions),
                    "cost_minor": sum(row["cost_paid"] for row in actions),
                    "delay_s": sum(row["late_s"] for row in cells),
                    "missed_work_agent_days": sum(row["missed_work"] for row in cells),
                    "missed_care_agent_days": sum(row["missed_care"] for row in cells),
                    "replans": sum(event["event_type"] == "ActionRejected" for event in store.events()),
                    "obligations": obligations,
                    "reserved_requests": store.get("meta:model")["requests"]
                    if store.contains("meta:model")
                    else 0,
                    "quality_metrics": metrics,
                }
            )
    return {
        "version": VERSION,
        "scope": "paired complete runs; not offline choice quality",
        "input_hash": digest(bases[0]),
        "gate": GATE,
        "heuristic": rows[0],
        "model": rows[1],
        "model_identity": manifests[1]["model"],
        "model_value_status": "blocked"
        if not rows[1]["reserved_requests"]
        else "single_pair_insufficient_for_recommendation",
        "recommend_llm": False,
        "empirical_status": "pending",
    }
