"""The run's calendar: which day of the week sim-day *n* is, and when it starts.

A simulation has its own clock — day 1 is a chosen date, weekends fall on chosen
weekdays, and a step is a chosen number of minutes. Five packages outside
``gaworld/sim`` need to answer "is day 40 a weekend?" (family leave, travel
windows, the forecast's horizon, the dashboard's date label), and they used to
reach into ``gaworld/sim/_utils.py`` to do it, which the architecture contract
forbids.

Nothing here touches simulation state: the inputs are the run config and an
integer day number, the output is a dict of labels. So it lives in ``core``,
next to the other run-level primitives, and both sides can import it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any

__all__ = [
    "WEEKDAY_ORDER",
    "WEEKDAY_ZH",
    "build_weekend_indexes",
    "calendar_from_config",
    "parse_sim_start_date",
    "parse_step_minutes",
    "resolve_day_context",
    "weekday_index",
]

WEEKDAY_ORDER: list[str] = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]
WEEKDAY_ZH: list[str] = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
_WEEKDAY_ALIASES: dict[str, str] = {
    "mon": "monday",
    "tue": "tuesday",
    "wed": "wednesday",
    "thu": "thursday",
    "fri": "friday",
    "sat": "saturday",
    "sun": "sunday",
    "周一": "monday",
    "周二": "tuesday",
    "周三": "wednesday",
    "周四": "thursday",
    "周五": "friday",
    "周六": "saturday",
    "周日": "sunday",
}


def weekday_index(name: Any) -> int | None:
    """Position of a weekday name in Monday-first order, or ``None``.

    Accepts English full names, three-letter abbreviations and the Chinese
    ``周一`` form, because all three appear in configs written by hand.
    """
    key = str(name or "").strip().lower()
    key = _WEEKDAY_ALIASES.get(key, key)
    if key not in WEEKDAY_ORDER:
        return None
    return WEEKDAY_ORDER.index(key)


def build_weekend_indexes(raw_days: Any) -> set[int]:
    """Weekday indexes that count as weekend; Mon/Fri-defaults to Sat+Sun.

    A config that names nothing usable (typo, empty list) falls back to the
    Saturday/Sunday pair rather than to "no weekend at all" — a run where every
    day is a workday is never what the author meant.
    """
    if not isinstance(raw_days, (list, tuple, set)):
        raw_days = [raw_days]
    indexes: set[int] = set()
    for day_name in raw_days:
        idx = weekday_index(day_name)
        if idx is not None:
            indexes.add(idx)
    return indexes or {5, 6}


def parse_sim_start_date(value: Any) -> date:
    """The date sim-day 1 falls on. ``"today"``/empty means the real today."""
    if value is None:
        return date.today()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text or text.lower() == "today":
        return date.today()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return date.today()


def parse_step_minutes(value: Any) -> int | None:
    """Simulation step length in minutes from ``30``, ``"30"``, ``"30m"`` or ``"2h"``."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().lower()
    if not text:
        return None
    match = re.match(r"^(\d+)\s*(m|min|mins|minute|minutes|h|hour|hours)?$", text)
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2)
    if not unit or unit.startswith("m"):
        return amount
    if unit.startswith("h"):
        return amount * 60
    return amount


def calendar_from_config(config: Any) -> dict[str, Any]:
    """The run's calendar, as keyword arguments for :func:`resolve_day_context`.

    Reads ``config["calendar"]`` exactly as the main loop does (start date,
    start weekday, weekend days). Plugins resolve it once, at setup, so that
    ``start_date: "today"`` names one day for the whole run. A config with no
    ``calendar`` block at all (bare unit-test configs) falls back to a Monday
    start with no date.
    """
    cal = config.get("calendar") if isinstance(config, dict) else None
    if not isinstance(cal, dict):
        return {"start_weekday_idx": 0, "weekend_indexes": {5, 6}, "start_date": None}
    idx = weekday_index(cal.get("start_weekday", "monday"))
    return {
        "start_weekday_idx": 0 if idx is None else idx,
        "weekend_indexes": build_weekend_indexes(cal.get("weekend_days", ["saturday", "sunday"])),
        "start_date": parse_sim_start_date(cal.get("start_date", "today")),
    }


def resolve_day_context(
    day_number: Any,
    start_weekday_idx: int = 0,
    weekend_indexes: Iterable[int] | None = None,
    start_date: date | None = None,
) -> dict[str, Any]:
    """Labels for one sim day: date, weekday, and whether it is a weekend.

    ``start_date`` wins when present — a real date implies its own weekday, and
    letting ``start_weekday_idx`` override that would produce a calendar where
    day 1 is a Monday but dates it as a Sunday.
    """
    safe_day = max(1, int(day_number or 1))
    sim_date: date | None = None
    if isinstance(start_date, date):
        sim_date = start_date + timedelta(days=safe_day - 1)
        idx = sim_date.weekday()
    else:
        idx = (int(start_weekday_idx) + safe_day - 1) % 7
    weekend_set = set(weekend_indexes) if weekend_indexes is not None else {5, 6}
    is_weekend = idx in weekend_set
    return {
        "sim_date": sim_date.isoformat() if sim_date else "",
        "sim_date_zh": (f"{sim_date.year}年{sim_date.month:02d}月{sim_date.day:02d}日" if sim_date else ""),
        "weekday_index": idx,
        "weekday_en": WEEKDAY_ORDER[idx],
        "weekday_zh": WEEKDAY_ZH[idx],
        "day_type": "weekend" if is_weekend else "weekday",
        "day_type_zh": "周末" if is_weekend else "工作日",
    }
