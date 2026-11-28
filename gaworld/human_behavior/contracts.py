"""Strict units, immutable intentions and state boundaries for HBE."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

ACTIVITIES = frozenset(
    {
        "sleep",
        "personal_care",
        "meal",
        "work_or_study",
        "commute",
        "housework",
        "care",
        "shopping",
        "leisure",
        "social",
        "wait",
    }
)
ENTITY_KINDS = frozenset(
    {
        "agent",
        "physiology",
        "profile",
        "household",
        "provenance",
        "parameter",
        "account",
        "location",
        "edge",
        "action",
        "queue",
        "meta",
        "decision",
        "episode",
        "relation",
        "memory",
        "obligation",
        "interaction",
    }
)


class HBEError(ValueError):
    """Stable error code, with a separate human-readable detail."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        super().__init__(f"{code}: {detail}")


def integer(value: Any, name: str, minimum: int | None = 0) -> int:
    if type(value) is not int or (minimum is not None and value < minimum):
        raise HBEError("CONFIG_INVALID", f"{name}: expected integer >= {minimum}")
    return value


def identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise HBEError("CONFIG_INVALID", f"{name}: expected nonempty ID")
    return value


_ENCODER = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def canonical(value: Any) -> str:
    try:
        return _ENCODER.encode(value)
    except (ValueError, TypeError) as exc:
        raise HBEError("CONFIG_INVALID", "non-finite or non-JSON value") from exc


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze(v) for v in value)
    return value


def validate_entity(key: str, value: dict) -> None:
    canonical(value)
    validate_entity_fields(key, value)


def validate_entity_fields(key: str, value: dict) -> None:
    """Validate an entity whose finite JSON representation was already checked."""
    from .schemas import validate_shape

    identifier(key, "entity key")
    kind, separator, name = key.partition(":")
    if not separator or not name or kind not in ENTITY_KINDS or not isinstance(value, dict):
        raise HBEError("SCHEMA_UNSUPPORTED", key)
    schema_version = value.get("schema_version", 1)
    if type(schema_version) is not int or schema_version != 1:
        raise HBEError("SCHEMA_UNSUPPORTED", key)
    if "version" in value:
        integer(value["version"], "version", 1)
    validate_shape(key, value)


@dataclass(frozen=True)
class ActionIntent:
    intent_id: str
    agent_id: str
    activity: str
    location_id: str
    duration_s: int
    cost_minor: int = 0
    reward_minor: int = 0
    route_id: str | None = None
    expected_versions: Mapping[str, int] = field(default_factory=dict)
    schema_version: int = 1
    decision_mode: str = "habit"
    reason_code: str = "HABIT"
    urgency: int = 1
    resume_of: str | None = None
    deferred_for: str | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise HBEError("SCHEMA_UNSUPPORTED", "intent")
        for name in ("intent_id", "agent_id", "location_id"):
            identifier(getattr(self, name), name)
        if self.deferred_for is not None:
            identifier(self.deferred_for, "deferred_for")
            if self.activity != "wait":
                raise HBEError("INTENT_INVALID", "only a wait may own deferred work")
        if self.resume_of is not None:
            identifier(self.resume_of, "resume_of")
            if self.resume_of == self.intent_id:
                raise HBEError("INTENT_INVALID", "continuation requires a new action ID")
        integer(self.duration_s, "duration_s", 1)
        integer(self.cost_minor, "cost_minor")
        integer(self.reward_minor, "reward_minor")
        integer(self.urgency, "urgency")
        if self.urgency > 2:
            raise HBEError("INTENT_INVALID", "urgency must be 0 (urgent), 1 (normal), or 2 (low)")
        if not isinstance(self.activity, str) or not isinstance(self.decision_mode, str):
            raise HBEError("INTENT_INVALID", "activity and decision_mode must be strings")
        if self.activity not in ACTIVITIES or self.decision_mode not in {
            "habit",
            "heuristic",
            "llm",
            "fallback",
        }:
            raise HBEError("INTENT_INVALID", "activity or decision_mode")
        identifier(self.reason_code, "reason_code")
        if self.activity == "commute":
            identifier(self.route_id, "route_id")
        elif self.route_id is not None:
            raise HBEError("INTENT_INVALID", "non-travel intent cannot carry a route")
        if not isinstance(self.expected_versions, Mapping):
            raise HBEError("INTENT_INVALID", "expected_versions must be an object")
        for key, version in self.expected_versions.items():
            identifier(key, "entity")
            kind, separator, name = key.partition(":")
            if not separator or not name or kind not in ENTITY_KINDS:
                raise HBEError("INTENT_INVALID", "expected_versions requires entity keys")
            if kind == "queue":
                raise HBEError("INTENT_INVALID", "internal queue entries cannot be version targets")
            integer(version, "version")
        object.__setattr__(self, "expected_versions", freeze(self.expected_versions))

    @classmethod
    def from_record(cls, value: object) -> ActionIntent:
        if not isinstance(value, dict):
            raise HBEError("INTENT_INVALID", "intent record must be an object")
        try:
            return cls(**value)
        except TypeError as exc:
            raise HBEError("INTENT_INVALID", "intent record has missing or unknown fields") from exc

    def record(self) -> dict:
        return {
            name: (dict(value) if isinstance(value, Mapping) else value)
            for name in self.__dataclass_fields__
            for value in (getattr(self, name),)
        }
