"""Versioned synthetic conditional routine priors, with explicit sparse fallback."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .contracts import digest

PARAMETER_VERSION = "hbe-synthetic-params-v1"
ROUTINE: dict[str, Any] = {
    "wake_min_s": 21600,
    "wake_span_s": 3600,
    "sleep_start_s": 79200,
    "personal_care_s": 1800,
    "breakfast_s": 1800,
    "work_start_s": 30600,
    "work_end_s": 61200,
    "lunch_start_s": 43200,
    "lunch_end_s": 45000,
    "care_start_s": 64800,
    "care_end_s": 66600,
    "dinner_start_s": 66600,
    "dinner_end_s": 68400,
    "flexible_activities": ["leisure", "housework"],
    "duration_s": [900, 1800, 2700],
    "work_weekdays": [0, 1, 2, 3, 4],
    "shift_weekdays": [1, 2, 3, 4, 5],
    "min_wait_s": 60,
    "max_replans_per_trigger": 2,
}


def parameter_record() -> dict:
    values = {"routine": deepcopy(ROUTINE)}
    return {
        "parameter_version": PARAMETER_VERSION,
        "mechanism_version": "hbe-v1",
        "values": values,
        "units": {"*_s": "seconds", "weekday": "Monday=0", "money": "CNY minor unit"},
        "bounds": {"duration_s": [900, 2700], "wake_s": [21600, 25199]},
        "provenance_refs": {"/values": "synthetic-v1"},
        "fit_dataset_ids": [],
        "applicable_population": "synthetic adults; not fitted to humans",
        "uncertainty": "assumed discrete distributions",
        "checksum": digest(values),
    }


def sample_duration(seed: int, agent_id: str, now: int, context: str = "default") -> tuple[int, str]:
    from .fixture import rng

    # Context-specific priors can be registered here; sparse contexts use a declared prior.
    table = {"default": ROUTINE["duration_s"]}
    chosen = context if context in table else "default"
    return rng(seed, agent_id, "duration", now).choice(table[chosen]), chosen
