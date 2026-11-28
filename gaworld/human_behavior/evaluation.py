"""Independent checks of actual episodes, balances and physical occupancy."""

from collections import Counter, defaultdict
from typing import Any

from .contracts import HBEError, digest
from .history import audit_history, audited_events
from .quality import assess_quality
from .quality_gate import validate_gate
from .storage import Store, replay


def evaluate(store: Store, *, check_replay: bool = True) -> dict[str, Any]:
    state = store.snapshot()
    simulation = state["meta:simulation"]
    horizon = simulation["horizon_s"]
    agents = {key[6:]: value for key, value in state.items() if key.startswith("agent:")}
    episodes = [value for key, value in state.items() if key.startswith("episode:")]
    errors: list[dict] = []
    if check_replay:
        if replay(audited_events(store.events(), errors)) != state:
            errors.append({"code": "REPLAY_MISMATCH"})
    else:
        errors = audit_history(store.events())
    by_agent: dict[str, list[dict]] = defaultdict(list)
    totals: Counter[str] = Counter()
    for episode in episodes:
        by_agent[episode["agent_id"]].append(episode)
        totals[episode["activity"]] += episode["end_s"] - episode["start_s"]
    for agent_id in agents:
        cursor = 0
        for row in sorted(by_agent[agent_id], key=lambda e: (e["start_s"], e["end_s"])):
            if row["start_s"] != cursor or row["end_s"] <= row["start_s"]:
                errors.append(
                    {"code": "TIME_COVERAGE", "agent_id": agent_id, "episode_id": row["episode_id"]}
                )
            cursor = row["end_s"]
        if cursor != horizon:
            errors.append({"code": "TIME_HORIZON", "agent_id": agent_id, "last_s": cursor})
    total = 0
    for key, value in state.items():
        if key.startswith("account:"):
            total += value["balance_minor"]
            if value["balance_minor"] + value["credit_limit_minor"] < value["reserved_minor"]:
                errors.append({"code": "BUDGET", "entity": key})
        if key.startswith("location:"):
            if len(value["occupants"]) + len(value["incoming"]) > value["capacity"]:
                errors.append({"code": "CAPACITY", "entity": key})
            for agent_id in value["occupants"]:
                if agents[agent_id]["location_id"] != key[9:]:
                    errors.append({"code": "LOCATION", "agent_id": agent_id})
    initial = next(iter(store.events()))
    expected_total = sum(
        d["value"]["balance_minor"] for d in initial["state_deltas"] if d["entity_id"].startswith("account:")
    )
    if total != expected_total:
        errors.append({"code": "MONEY_CONSERVATION", "actual": total, "expected": expected_total})
    frozen = state.get("meta:quality_gate", {})
    gate = validate_gate(frozen.get("definition"))
    initial_gate: dict[str, Any] = next(
        (delta["value"] for delta in initial["state_deltas"] if delta["entity_id"] == "meta:quality_gate"), {}
    )
    if frozen.get("hash") != digest(gate) or initial_gate.get("definition") != gate:
        raise HBEError("CONFIG_INVALID", "quality gate differs from initial frozen definition")
    quality = assess_quality(agents, episodes, list(store.snapshot("decision:").values()), simulation, gate)
    return {
        "valid": not errors,
        "violations": errors,
        "quality_passed": quality["passed"],
        "quality_failures": quality["failures"],
        "quality_gate": gate,
        "quality_gate_hash": digest(gate),
        "empirical_status": "pending",
        "reference_status": "synthetic_pipeline_test",
        "metrics": {
            "quality_by_group": quality["by_group"],
            "quality_by_agent_day": quality["by_agent_day"],
            "activity_seconds": dict(totals),
            "agents": len(agents),
            "days": simulation["days"],
            "episode_count": len(episodes),
            "money_total_minor": total,
        },
    }
