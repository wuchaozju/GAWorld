"""Strict synthetic gate definitions and immutable run snapshots."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .contracts import ACTIVITIES, HBEError, digest

GATE_ID = "hbe-synthetic-quality-v2"
PAIRED_METRICS = frozenset(
    {
        "travel_s",
        "fare_minor",
        "work_s",
        "wage_minor",
        "late_s",
        "late_count",
        "cancelled_trips",
        "missed_work_days",
        "missed_care_days",
    }
)


def validate_gate(value: object) -> dict[str, Any]:
    def fail(message: str) -> None:
        raise HBEError("CONFIG_INVALID", f"synthetic quality gate: {message}")

    def keys(obj: object, expected: set[str] | frozenset[str], name: str) -> dict:
        if not isinstance(obj, dict) or set(obj) != expected:
            fail(f"{name}: missing or unknown fields")
        return obj  # type: ignore[return-value]

    def number(raw: object, name: str, *, minimum: int = 0) -> None:
        if type(raw) is not int or raw < minimum:
            fail(f"{name}: expected integer >= {minimum}")

    def bounds(raw: object, name: str, *, signed: bool = False) -> None:
        if not isinstance(raw, list) or len(raw) != 2:
            fail(f"{name}: expected [min, max]")
        assert isinstance(raw, list)
        for item in raw:
            number(item, name, minimum=-(10**12) if signed else 0)
        if raw[0] > raw[1]:
            fail(f"{name}: reversed range")

    gate = keys(
        value,
        {
            "schema_version",
            "id",
            "fixture_version",
            "reference",
            "denominator",
            "epoch_weekday",
            "daily",
            "obligations",
            "episode_max_s",
            "paired_delta_ranges",
        },
        "gate",
    )
    if (
        type(gate["schema_version"]) is not int
        or gate["schema_version"] != 1
        or gate["id"] != GATE_ID
        or gate["fixture_version"] != "hbe-synthetic-v1"
    ):
        fail("unsupported version")
    if type(gate["epoch_weekday"]) is not int or gate["epoch_weekday"] != 0:
        fail("fixture epoch must be Monday")
    for field in ("reference", "denominator"):
        if not isinstance(gate[field], str) or not gate[field].strip():
            fail(f"{field}: required explanation")
    daily = keys(
        gate["daily"],
        {
            "max_wait_fraction",
            "min_activity_categories",
            "transition_range",
            "max_fallback_decisions",
            "wake_tolerance_s",
            "min_unique_wake_times",
            "sleep_s",
            "personal_care_s",
            "meal_s",
        },
        "daily",
    )
    fraction = daily["max_wait_fraction"]
    if type(fraction) not in (int, float) or not 0 <= fraction <= 1 or not math.isfinite(fraction):
        fail("max_wait_fraction: expected finite fraction")
    for field in (
        "min_activity_categories",
        "max_fallback_decisions",
        "wake_tolerance_s",
        "min_unique_wake_times",
    ):
        number(daily[field], field)
    for field in ("transition_range", "sleep_s", "personal_care_s", "meal_s"):
        bounds(daily[field], field)
    obligations = keys(
        gate["obligations"],
        {
            "work_window_s",
            "work_break_s",
            "work_required_s",
            "affected_work_min_s",
            "work_arrival_due_s",
            "care_window_s",
            "care_required_s",
        },
        "obligations",
    )
    for field in ("work_window_s", "work_break_s", "care_window_s"):
        bounds(obligations[field], field)
        if not 0 <= obligations[field][0] < obligations[field][1] <= 86400:
            fail(f"{field}: invalid daily window")
    for field in ("work_required_s", "affected_work_min_s", "work_arrival_due_s", "care_required_s"):
        number(obligations[field], field)
    if not 0 <= obligations["affected_work_min_s"] <= obligations["work_required_s"] <= 86400:
        fail("work durations")
    maxima = keys(gate["episode_max_s"], ACTIVITIES, "episode maxima")
    for field, duration in maxima.items():
        number(duration, field, minimum=1)
    paired = keys(
        gate["paired_delta_ranges"],
        {
            "route_exposed",
            "unexposed",
            "exposed_household_balance_minor",
            "unexposed_household_balance_minor",
        },
        "paired",
    )
    for group in ("route_exposed", "unexposed"):
        for field, interval in keys(paired[group], PAIRED_METRICS, group).items():
            bounds(interval, field, signed=True)
    for field in ("exposed_household_balance_minor", "unexposed_household_balance_minor"):
        bounds(paired[field], field, signed=True)
    return json.loads(json.dumps(gate, allow_nan=False))


def load_gate() -> dict[str, Any]:
    try:
        return validate_gate(json.loads(Path(__file__).with_name("synthetic_quality_gate.json").read_text()))
    except (OSError, ValueError) as exc:
        raise HBEError("CONFIG_INVALID", "synthetic quality gate unavailable") from exc


def frozen_gate(directory: Path) -> dict[str, Any]:
    try:
        gate = validate_gate(json.loads((directory / "synthetic_quality_gate.json").read_text()))
        manifest = json.loads((directory / "manifest.json").read_text())
        if digest(gate) != manifest.get("quality_gate_hash"):
            raise HBEError("CONFIG_INVALID", "frozen quality gate hash differs")
        return gate
    except (OSError, ValueError) as exc:
        raise HBEError("CONFIG_INVALID", "frozen synthetic quality gate missing or invalid") from exc
