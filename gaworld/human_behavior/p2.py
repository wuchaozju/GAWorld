"""P2 evidence exports and network-free recorded-response re-execution."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .contracts import HBEError, digest
from .storage import Store, atomic_json


class RoutingAudit:
    """Accumulate gate counts and verify recorded scores in commit order."""

    def __init__(self) -> None:
        self.modes: Counter[str] = Counter()
        self.fallback: Counter[str] = Counter()
        self.score_error = False

    def observe(self, event: dict) -> None:
        trace = event["payload"].get("routing")
        if not trace:
            return
        self.modes[trace["actual_mode"]] += 1
        if trace.get("fallback_reason"):
            self.fallback[trace["fallback_reason"]] += 1
        calculated = sum(trace["features"][key] * trace["weights"][key] for key in trace["features"])
        if abs(calculated - trace["score"]) > 1e-12:
            self.score_error = True


def export(
    store: Store,
    directory: Path,
    config: dict,
    *,
    recorded: bool = False,
    routing: RoutingAudit | None = None,
) -> dict[str, str]:
    paths = {"p2": "p2.json", "needs": "needs.json", "model_requests": "model_requests.json"}
    needs = store.snapshot("physiology:")
    requests = store.snapshot("meta:model_request:")
    errors = []
    counts: Counter = Counter()
    attempts: Counter = Counter()
    for value in requests.values():
        counts[(value["agent_id"], value["day_index"])] += 1
        attempts[value["cache_key"]] += 1
    if any(value > config["llm"]["max_requests_per_agent_day"] for value in counts.values()):
        errors.append("agent_day_request_budget")
    if any(value > config["llm"]["max_attempts_total"] for value in attempts.values()):
        errors.append("decision_request_budget")
    total = store.get("meta:model")["requests"] if store.contains("meta:model") else 0
    if total != len(requests) or total > config["llm"]["max_requests_per_run"]:
        errors.append("run_request_budget")
    if routing is None:
        routing = RoutingAudit()
        for event in store.events():
            routing.observe(event)
    if routing.score_error:
        errors.append("gate_score")
    report = {
        "schema_version": 1,
        "kind": "synthetic-program-evidence",
        "valid": not errors,
        "errors": sorted(set(errors)),
        "needs_enabled": config["needs"]["enabled"],
        "routing_decisions": sum(routing.modes.values()),
        "decision_modes": dict(routing.modes),
        "fallback_reasons": dict(routing.fallback),
        "reserved_requests": total,
        "network_requests": 0 if recorded or total == 0 else None,
        "network_request_upper_bound": 0 if recorded else total,
        "request_statuses": dict(Counter(row["status"] for row in requests.values())),
        "model_identity": store.get("meta:model")["identity"]
        if store.contains("meta:model")
        else {"provider": "none", "status": "disabled"},
        "empirical_status": "pending",
        "model_incremental_value": "not_evaluated",
    }
    atomic_json(directory / paths["p2"], report)
    atomic_json(directory / paths["needs"], needs)
    atomic_json(directory / paths["model_requests"], requests)
    if config["llm"]["record_responses"]:
        paths["model_responses"] = "model_responses.json"
        atomic_json(
            directory / paths["model_responses"],
            {
                "schema_version": 1,
                "identity": report["model_identity"],
                "timeouts": store.snapshot("meta:model_timeout:"),
                "requests": {
                    key: {"choice": row["choice"], "error": row["error"], "status": row["status"]}
                    for key, row in requests.items()
                },
            },
        )
    return paths


def reexecute(source: str | Path, output: str | Path) -> dict:
    from .runtime import code_fingerprint, run

    source = Path(source)
    manifest = json.loads((source / "manifest.json").read_text())
    config = json.loads((source / "config.resolved.json").read_text())
    fixture = json.loads((source / "fixture.json").read_text())
    path = source / "model_responses.json"
    if not path.is_file():
        raise HBEError("RECORDED_RESPONSE_MISSING", "model_responses.json")
    responses = json.loads(path.read_text())
    if (
        manifest["code_fingerprint"] != code_fingerprint()
        or manifest["input_hash"] != digest(fixture)
        or manifest["config_hash"] != digest(config)
    ):
        raise HBEError("VERSION_MISMATCH", "recorded response input/code/config")
    if responses["identity"] != manifest["model"]:
        raise HBEError("MODEL_CHANGED", "recorded response identity")
    if any(row["status"] != "completed" for row in responses["requests"].values()):
        raise HBEError("RECORDED_RESPONSE_MISSING", "cannot re-execute indeterminate responses")
    # Check the exported responses against authoritative durable receipts.
    with Store(source / "state.sqlite") as store:
        store.verify()
        authoritative = {
            key: {field: row[field] for field in ("choice", "error", "status")}
            for key, row in store.snapshot("meta:model_request:").items()
        }
        if authoritative != responses["requests"] or responses.get("timeouts", {}) != store.snapshot(
            "meta:model_timeout:"
        ):
            raise HBEError("RECORDED_RESPONSE_MISMATCH", "response file differs from receipts")
    return run(
        output,
        config=config,
        disruption=fixture["meta:simulation"]["disruption"],
        recorded=responses | {"fixture": fixture},
    )
