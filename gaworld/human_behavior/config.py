"""Strict, versioned configuration for the currently implemented offline stage."""

from copy import deepcopy
from typing import Any

from .contracts import HBEError, canonical, integer
from .quality_gate import GATE_ID
from .routing import DEFAULT_DECISION

DEFAULTS: dict[str, Any] = {
    "schema_version": 1,
    "human_behavior": {"enabled": True, "engine_version": "hbe-v1"},
    "simulation": {
        "clock_resolution_s": 1,
        "report_interval_s": 900,
        "max_events": 2000000,
        "determinism": "strict",
        "agents": 100,
        "days": 30,
        "seed": 20261115,
        "checkpoint_every_events": 10000,
        "checkpoint_at_day_boundary": True,
        "max_microsteps_per_timestamp": 100,
        "epoch": "2026-11-16T00:00:00+08:00",
        "timezone": "Asia/Shanghai",
    },
    "data": {
        "mode": "synthetic",
        "dataset_id": "hbe-synthetic-v1",
        "parameter_version": "hbe-synthetic-params-v1",
        "allow_private_prompt_data": False,
    },
    "routine": {"model": "conditional_semi_markov", "min_wait_s": 60, "max_replans_per_trigger": 2},
    "output": {
        "root": "artifacts/hbe",
        "episode_format": "jsonl",
        "write_15min_projection": True,
        "include_raw_prompts": False,
    },
    "evaluation": {"synthetic_quality_gate": GATE_ID, "invariants": "strict", "empirical_status": "pending"},
    "decision": deepcopy(DEFAULT_DECISION),
    "needs": {
        "enabled": False,
        "integration_method": "piecewise_analytic",
        "threshold_enter": 0.85,
        "threshold_exit": 0.65,
    },
    "norms": {"enabled": False},
    "subsidy": {
        "enabled": False,
        "amount_minor": 800,
        "eligibility": "care_obligation",
        "delivery": "automatic",
        "opens_s": 18000,
        "expires_s": 86400,
    },
    "social": {
        "enabled": False,
        "max_invitations_per_agent_day": 3,
        "honorarium_minor": 0,
        "required_participants": 2,
        "optional_participants": 0,
    },
    "learning": {"enabled": False, "cadence": "daily"},
    "llm": {
        "provider": "none",
        "base_url": "http://localhost:11434",
        "model": "gemma3n:e4b",
        "temperature": 0,
        "num_predict": 256,
        "connect_timeout_s": 3,
        "request_timeout_s": 60,
        "decision_timeout_s": 120,
        "max_attempts_total": 2,
        "max_concurrency": 1,
        "max_requests_per_agent_day": 2,
        "max_requests_per_run": 600,
        "circuit_failures": 3,
        "strict_required": False,
        "cache_scope": "agent",
        "record_responses": False,
    },
}


def resolve(config: object = None) -> dict[str, Any]:
    """Reject unsupported and misspelled requests before creating outputs."""
    result = deepcopy(DEFAULTS)

    def merge(base: dict[str, Any], patch: object, path: str) -> None:
        if not isinstance(patch, dict):
            raise HBEError("CONFIG_INVALID", f"{path}: expected object")
        for key, value in patch.items():
            if key not in base:
                raise HBEError("CONFIG_INVALID", f"unknown key {path}.{key}")
            default = base[key]
            if isinstance(default, dict):
                merge(default, value, f"{path}.{key}")
            elif type(value) is not type(default):
                raise HBEError("CONFIG_INVALID", f"{path}.{key}: wrong type")
            else:
                base[key] = value

    merge(result, {} if config is None else config, "config")
    if result["evaluation"]["synthetic_quality_gate"] != GATE_ID:
        raise HBEError("UNSUPPORTED_FEATURE", "synthetic quality gate version")
    if result["norms"]["enabled"] and not result["social"]["enabled"]:
        raise HBEError("CONFIG_INVALID", "norms requires social.enabled")
    if result["schema_version"] != 1:
        raise HBEError("SCHEMA_UNSUPPORTED", "config")
    if result["human_behavior"] != DEFAULTS["human_behavior"]:
        raise HBEError("UNSUPPORTED_FEATURE", "HBE mode/version")
    integer(result["social"]["max_invitations_per_agent_day"], "invitation cap")
    integer(result["social"]["honorarium_minor"], "meeting honorarium")
    required = integer(
        result["social"]["required_participants"], "required participants including initiator", 2
    )
    optional = integer(result["social"]["optional_participants"], "optional participants")
    if required + optional > 8:
        raise HBEError("CONFIG_INVALID", "at most eight invited participants")
    subsidy = result["subsidy"]
    integer(subsidy["amount_minor"], "grant amount", 1)
    integer(subsidy["opens_s"], "grant opens")
    integer(subsidy["expires_s"], "grant expires", subsidy["opens_s"] + 1)
    if subsidy["eligibility"] not in {"care_obligation", "all_households"}:
        raise HBEError("CONFIG_INVALID", "grant eligibility")
    if subsidy["delivery"] not in {"automatic", "application"}:
        raise HBEError("CONFIG_INVALID", "grant delivery")
    if result["learning"]["cadence"] != "daily":
        raise HBEError("UNSUPPORTED_FEATURE", "learning cadence")
    llm = result["llm"]
    if llm["provider"] not in {"none", "ollama", "existing"}:
        raise HBEError("UNSUPPORTED_FEATURE", "model provider")
    if llm["provider"] != "none" and not result["decision"]["enabled"]:
        raise HBEError("CONFIG_INVALID", "model provider requires decision.enabled")
    for key in (
        "num_predict",
        "connect_timeout_s",
        "request_timeout_s",
        "decision_timeout_s",
        "max_attempts_total",
        "max_requests_per_agent_day",
        "max_requests_per_run",
        "circuit_failures",
    ):
        integer(llm[key], key, 1)
    if llm["max_attempts_total"] > 2 or llm["max_concurrency"] != 1 or llm["cache_scope"] != "agent":
        raise HBEError("UNSUPPORTED_FEATURE", "at most two attempts, serial agent-scoped models")
    if not 0 <= llm["temperature"] <= 2:
        raise HBEError("CONFIG_INVALID", "temperature")
    decision = result["decision"]
    weights = decision["weights"]
    if any(weight < 0 for weight in weights.values()) or abs(sum(weights.values()) - 1.0) > 1e-9:
        raise HBEError("CONFIG_INVALID", "decision weights must be nonnegative and sum to one")
    if not 0 <= decision["threshold"] <= 1:
        raise HBEError("CONFIG_INVALID", "decision threshold")
    integer(decision["cooldown_s"], "cooldown_s")
    needs = result["needs"]
    if needs["integration_method"] != "piecewise_analytic":
        raise HBEError("UNSUPPORTED_FEATURE", "needs integration method")
    if not 0 <= needs["threshold_exit"] < needs["threshold_enter"] <= 1:
        raise HBEError("CONFIG_INVALID", "needs hysteresis thresholds")
    simulation = result["simulation"]
    for key in ("agents", "days"):
        integer(simulation[key], key, 1)
    integer(simulation["max_events"], "max_events", 1)
    for field in ("clock_resolution_s", "report_interval_s", "determinism"):
        if simulation[field] != DEFAULTS["simulation"][field]:
            raise HBEError("UNSUPPORTED_FEATURE", f"unsupported simulation.{field}")
    if result["data"] != DEFAULTS["data"]:
        raise HBEError("UNSUPPORTED_FEATURE", "unsupported data parameters")
    routine = result["routine"]
    if routine != DEFAULTS["routine"]:
        if routine != DEFAULTS["routine"] | {"model": "needs_first"}:
            raise HBEError("UNSUPPORTED_FEATURE", "unsupported routine parameters")
        if not needs["enabled"] or decision["enabled"]:
            raise HBEError("CONFIG_INVALID", "needs_first requires needs and an inactive deliberation gate")
    if result["output"]["episode_format"] != "jsonl" or result["output"]["include_raw_prompts"]:
        raise HBEError("UNSUPPORTED_FEATURE", "output format/raw prompts")
    if (
        result["evaluation"]["invariants"] != "strict"
        or result["evaluation"]["empirical_status"] != "pending"
    ):
        raise HBEError("CONFIG_INVALID", "evaluation contract cannot be weakened")
    integer(simulation["checkpoint_every_events"], "checkpoint_every_events", 1)
    integer(simulation["max_microsteps_per_timestamp"], "max_microsteps_per_timestamp", 1)
    if simulation["max_microsteps_per_timestamp"] > 100:
        raise HBEError("CONFIG_INVALID", "max_microsteps_per_timestamp exceeds 100")
    integer(simulation["seed"], "seed", None)
    for key in ("epoch", "timezone"):
        if simulation[key] != DEFAULTS["simulation"][key]:
            raise HBEError("UNSUPPORTED_FEATURE", f"synthetic fixture uses fixed {key}")
    canonical(result)
    return result
