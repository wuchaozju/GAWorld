"""Versioned event metadata and normalization of operational identity only."""

from __future__ import annotations

from collections.abc import Iterable

from .contracts import HBEError, identifier, integer

EVENT_SCHEMA_VERSION = 3


def event_metadata(run_id: str, index: int, expected: dict, payload: dict, changes: dict) -> dict:
    if not isinstance(payload, dict):
        raise HBEError("CONFIG_INVALID", "event payload must be an object")
    scheduler = payload.get("scheduler", {})
    if not isinstance(scheduler, dict):
        raise HBEError("CONFIG_INVALID", "scheduler must be an object")
    if "intent" in payload:
        from .contracts import ActionIntent

        ActionIntent.from_record(payload["intent"])
    actors = set()
    if isinstance(payload.get("intent"), dict):
        actors.add(payload["intent"]["agent_id"])
    if payload.get("agent_id"):
        actors.add(payload["agent_id"])
    for key, value in changes.items():
        if value is not None and key.startswith("action:"):
            actors.add(value["agent_id"])
    correlation = payload.get("action_id") or payload.get("intent", {}).get("intent_id") or f"tx-{index}"
    return {
        "run_id": run_id,
        "microstep": scheduler.get("microstep", 0),
        "phase": scheduler.get("phase", 0),
        "sequence": scheduler.get("sequence", index),
        "actor_ids": sorted(actors),
        "causation_id": scheduler.get("causation_event_id"),
        "correlation_id": correlation,
        "expected_versions": expected,
        "payload_schema_version": 1,
    }


def validate_envelope(event: dict) -> None:
    if event.get("schema_version") != EVENT_SCHEMA_VERSION:
        raise HBEError("SCHEMA_UNSUPPORTED", "event envelope")
    for field in ("run_id", "event_id", "event_type", "correlation_id", "idempotency_key"):
        identifier(event.get(field), field)
    for field in ("sim_time_s", "microstep", "phase", "sequence"):
        integer(event.get(field), field)
    if (
        event["phase"] > 4
        or type(event.get("payload_schema_version")) is not int
        or event["payload_schema_version"] != 1
    ):
        raise HBEError("SCHEMA_UNSUPPORTED", "event payload/phase")
    if (
        not isinstance(event.get("actor_ids"), list)
        or not isinstance(event.get("expected_versions"), dict)
        or not isinstance(event.get("payload"), dict)
    ):
        raise HBEError("CONFIG_INVALID", "event actors/versions/payload")
    for actor in event["actor_ids"]:
        identifier(actor, "actor_id")
    if len(event["actor_ids"]) != len(set(event["actor_ids"])):
        raise HBEError("CONFIG_INVALID", "duplicate event actors")
    for key, version in event["expected_versions"].items():
        identifier(key, "expected entity")
        integer(version, "expected version")
    from .payloads import validate_payload

    validate_payload(event["event_type"], event["payload"])
    if event.get("causation_id") is not None:
        identifier(event["causation_id"], "causation_id")


def normalized_events(events: Iterable[dict]) -> list[dict]:
    """Exclude only run identity and its hash-chain consequences, never business data."""
    return [
        {
            key: value
            for key, value in event.items()
            if key not in {"run_id", "event_hash", "previous_event_hash"}
        }
        for event in events
    ]
