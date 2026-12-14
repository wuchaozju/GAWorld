"""Normalize survey CSV observations without reconstructing individual behavior from marginals."""

from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from .contracts import ACTIVITIES, HBEError, digest

REQUIRED_DIARY = {"dataset_id", "respondent_id_pseudonymous", "diary_date", "start", "end", "activity_code"}
REQUIRED_AGGREGATE = {
    "dataset_id",
    "reference_group",
    "activity_code",
    "metric",
    "value",
    "unit",
    "denominator",
}
CLOCK = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
MISSING = {"", "na", "n/a", "unknown", "not_applicable"}
UNIT_BY_METRIC = {
    "participation_rate": "proportion",
    "time_share": "proportion",
    "mean_duration": "minutes",
    "participant_mean_duration": "minutes",
}


def pseudonym(registry: dict, kind: str, value: str) -> str:
    return digest([registry["dataset_id"], registry["version"], kind, value.strip()])


def _minute(value: str, *, end: bool = False) -> int:
    if end and value == "24:00":
        return 1440
    m = CLOCK.fullmatch(value)
    if not m:
        raise ValueError("clock")
    return int(m[1]) * 60 + int(m[2])


def _number(value: str, reason: str) -> float:
    try:
        n = float(value)
    except ValueError:
        raise ValueError(reason) from None
    if not math.isfinite(n):
        raise ValueError(reason)
    return n


def _activity(text: str, registry: dict) -> str:
    if text.lower() in MISSING:
        raise ValueError(
            "activity_not_applicable" if text.lower() in {"n/a", "not_applicable"} else "activity_missing"
        )
    code = registry.get("activity_mapping", {}).get(text, text)
    if code not in ACTIVITIES:
        raise ValueError("activity_unmapped")
    return code


class ConnectedGroups:
    """Join all household and respondent keys observed, including changing households."""

    def __init__(self) -> None:
        self.parents: dict[str, str] = {}

    def root(self, key: str) -> str:
        self.parents.setdefault(key, key)
        while self.parents[key] != key:
            self.parents[key] = self.parents[self.parents[key]]
            key = self.parents[key]
        return key

    def add(self, person: str, house: str | None) -> None:
        a = self.root(person)
        if house:
            b = self.root(house)
            self.parents[max(a, b)] = min(a, b)


def _fields(row: dict, registry: dict) -> None:
    if None in row or None in row.values():
        raise ValueError("column_count")
    if row["dataset_id"] != registry["dataset_id"]:
        raise ValueError("dataset_mismatch")


def _civil_date(text: str) -> date:
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise ValueError("diary_date") from None
    if day.isoformat() != text or day == date.max:
        raise ValueError("diary_date")
    return day


def _day_minutes(day: date, zone: ZoneInfo) -> float:
    # Ambiguous or skipped local minutes cannot be disambiguated by HH:MM.
    if day == date.max:
        return 0.0
    start = datetime.combine(day, time.min, zone)
    end = datetime.combine(day + timedelta(days=1), time.min, zone)
    return 1440 - (end.utcoffset() - start.utcoffset()).total_seconds() / 60  # type: ignore[operator]


def _diaries(reader: csv.DictReader, registry: dict) -> tuple[list[tuple[str, dict]], list[dict]]:
    grouped: dict[tuple[str, date], list[dict]] = defaultdict(list)
    rejected: dict[tuple[str, date], set[str]] = defaultdict(set)
    quarantine: list[dict] = []
    links = ConnectedGroups()
    zone = ZoneInfo(registry["timezone"])
    for index, row in enumerate(reader, 2):
        raw_person = row.get("respondent_id_pseudonymous") or ""
        if raw_person.strip().lower() in MISSING:
            quarantine.append({"record": index, "reasons": ["respondent_missing"]})
            continue
        person = pseudonym(registry, "person", raw_person)
        raw_house = row.get("household_id_pseudonymous") or ""
        house = (
            pseudonym(registry, "household", raw_house) if raw_house.strip().lower() not in MISSING else None
        )
        links.add(person, house)
        try:
            day = _civil_date(row.get("diary_date") or "")
        except ValueError:
            quarantine.append({"record": index, "reasons": ["diary_date"]})
            continue
        key = (person, day)
        affected = [key]
        try:
            _fields(row, registry)
            start, end = _minute(row["start"]), _minute(row["end"], end=True)
            if start == end:
                raise ValueError("zero_duration")
            spans = [(day, start, end)]
            if end < start:
                spans = [(day, start, 1440)]
                if end > 0:
                    spans.append((day + timedelta(days=1), 0, end))
                    affected.append((person, day + timedelta(days=1)))
            weight_value = row.get("weight", "")
            if not weight_value and registry["weights"] == "unweighted":
                weight_value = "1"
            weight = _number(weight_value, "weight")
            # Keep products, sums and relative weights representable throughout study statistics.
            if not 1e-100 <= weight <= 1e100:
                raise ValueError("weight")
            act = _activity(row["activity_code"], registry)
            for actual_day, lo, hi in spans:
                grouped[person, actual_day].append(
                    {
                        "dataset_id": registry["dataset_id"],
                        "respondent_id": person,
                        "household_id": house,
                        "diary_date": actual_day.isoformat(),
                        "activity_code": act,
                        "start_min": lo,
                        "end_min": hi,
                        "duration_min": hi - lo,
                        "stratum": row.get("stratum", "") or "unspecified",
                        "weight": weight,
                    }
                )
        except ValueError as exc:
            for affected_key in affected:
                rejected[affected_key].add(str(exc))
    result: list[tuple[str, dict]] = []
    for person, day in sorted(grouped.keys() | rejected.keys()):
        key = (person, day)
        episodes = sorted(grouped[key], key=lambda r: (r["start_min"], r["end_min"]))
        cursor = 0
        for episode in episodes:
            if episode["start_min"] != cursor:
                rejected[key].add("gap" if episode["start_min"] > cursor else "overlap")
            cursor = max(cursor, episode["end_min"])
        if cursor != 1440:
            rejected[key].add("gap")
        if _day_minutes(day, zone) != 1440:
            rejected[key].add("clock_offset_transition")
        if len({(e["weight"], e["stratum"], e["household_id"]) for e in episodes}) > 1:
            rejected[key].add("inconsistent_day_metadata")
        if rejected[key]:
            quarantine.append(
                {"day_ref": digest([person, day.isoformat()]), "reasons": sorted(rejected[key])}
            )
        else:
            result.extend((links.root(person), e) for e in episodes)
    return result, quarantine


def _aggregates(reader: csv.DictReader, registry: dict) -> tuple[list[tuple[str, dict]], list[dict]]:
    entries = []
    quarantine = []
    for index, row in enumerate(reader, 2):
        try:
            _fields(row, registry)
            group = row["reference_group"]
            if not group.strip():
                raise ValueError("reference_group")
            metric, unit = row["metric"], row["unit"]
            if metric not in UNIT_BY_METRIC or unit != UNIT_BY_METRIC[metric]:
                raise ValueError("metric_or_unit")
            if row["value"].lower() in MISSING:
                raise ValueError(
                    "not_applicable" if row["value"].lower() in {"n/a", "not_applicable"} else "unknown_value"
                )
            value = _number(row["value"], "value")
            denominator = _number(row["denominator"], "denominator")
            if denominator <= 0:
                raise ValueError("no_denominator")
            if not 0 <= value <= (1 if unit == "proportion" else 1440):
                raise ValueError("value_range")
            group = pseudonym(registry, "aggregate", group)
            entries.append(
                (
                    group,
                    {
                        "dataset_id": registry["dataset_id"],
                        "reference_group": group,
                        "activity_code": _activity(row["activity_code"], registry),
                        "metric": metric,
                        "unit": unit,
                        "value": value,
                        "denominator": denominator,
                        "stratum": row.get("stratum", "") or "unspecified",
                    },
                )
            )
        except ValueError as exc:
            quarantine.append({"record": index, "reasons": [str(exc)]})
    return entries, quarantine


def normalize(data: bytes, registry: dict) -> tuple[list[tuple[str, dict]], list[dict]]:
    try:
        reader = csv.DictReader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        required = REQUIRED_DIARY if registry["kind"] == "diary" else REQUIRED_AGGREGATE
        header = reader.fieldnames or []
        if len(header) != len(set(header)) or not required <= set(header):
            raise HBEError("DATA_INVALID", "missing or duplicate CSV headings")
        return _diaries(reader, registry) if registry["kind"] == "diary" else _aggregates(reader, registry)
    except (UnicodeError, csv.Error) as exc:
        raise HBEError("DATA_INVALID", "invalid UTF-8 CSV") from exc
