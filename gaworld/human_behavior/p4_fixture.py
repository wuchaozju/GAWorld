"""Redistributable whole-day diaries with known synthetic group differences."""

import csv
import hashlib
from datetime import date, timedelta
from pathlib import Path

from .fixture import rng
from .storage import atomic_json

DATASET = "hbe-synthetic-diary-v1"
SPLIT = "household-v1"
BEDTIME = 23 * 60
SLEEP = {"worker": 450, "home": 495, "retired": 510}


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def build(output: Path, seed: int) -> dict:
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    path = output / "diary.csv"
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            (
                "dataset_id",
                "respondent_id_pseudonymous",
                "household_id_pseudonymous",
                "diary_date",
                "start",
                "end",
                "activity_code",
                "weight",
                "stratum",
            )
        )
        for household in range(60):
            household_offset = rng(seed, household, "household-sleep").randint(-15, 15)
            for member in range(2):
                person = 2 * household + member
                stratum = tuple(SLEEP)[person % len(SLEEP)]
                weight = (0.5, 1.0, 1.5, 2.0)[household % 4]
                for day in range(3):
                    wake = (
                        SLEEP[stratum]
                        + household_offset
                        + rng(seed, person, day, "wake").randint(-15, 15)
                        - (1440 - BEDTIME)
                    )
                    day_activity = {"worker": "work_or_study", "home": "housework", "retired": "leisure"}[
                        stratum
                    ]
                    schedule = [
                        (wake, "sleep"),
                        (wake + 30, "personal_care"),
                        (wake + 60, "meal"),
                        (720, day_activity),
                        (765, "meal"),
                        (1020, day_activity),
                        (1080, "housework"),
                        (1140, "meal"),
                        (BEDTIME, "leisure"),
                        (1440, "sleep"),
                    ]
                    start = 0
                    for end, activity in schedule:
                        writer.writerow(
                            (
                                DATASET,
                                f"person-{person:03d}",
                                f"house-{household:03d}",
                                (date(2026, 11, 16) + timedelta(days=day)).isoformat(),
                                _clock(start),
                                _clock(end),
                                activity,
                                weight,
                                stratum,
                            )
                        )
                        start = end
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    atomic_json(
        output / "registry.json",
        {
            "dataset_id": DATASET,
            "version": "1",
            "source_ref": f"generator:p4_fixture/v1/seed/{seed}",
            "retrieved_at": "2026-11-30T00:00:00+08:00",
            "checksum": checksum,
            "license_or_permission_ref": "CC0-1.0; generated synthetic fixture",
            "allowed_uses": ["calibration", "validation", "test"],
            "redistribution_allowed": True,
            "contains_personal_data": False,
            "sensitivity": "public",
            "geographic_population_scope": "synthetic households",
            "time_scope": "2026-11-16 through 2026-11-18",
            "sampling_design": "fixed 60 households, two residents each, three days",
            "weights": "positive synthetic respondent-day weights, constant within each diary",
            "retention_policy": "redistributable synthetic fixture",
            "split_id": SPLIT,
            "limitations": "Synthetic sleep, occupation and activity patterns for software verification only.",
            "approval_status": "approved",
            "kind": "diary",
            "timezone": "Asia/Shanghai",
            "synthetic": True,
        },
    )
    atomic_json(output / "search.json", {"seed": seed, "max_trials": 8, "shrinkage_bounds": [0, 8]})
    atomic_json(
        output / "matrix.json",
        {
            "schema_version": 1,
            "seeds": [21, 22, 23, 24, 25],
            "agents": 6,
            "days": 2,
            "dataset": "prepared",
            "fit": "fit",
        },
    )
    return {
        "valid": True,
        "dataset_id": DATASET,
        "checksum": checksum,
        "households": 60,
        "people": 120,
        "diary_days": 360,
        "empirical_status": "pending",
    }
