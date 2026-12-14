"""Read published items and attach the latest recorded audience for each item."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any


def records(path: Path) -> Iterator[dict[str, Any]]:
    """A reader can catch an append in progress, even mid UTF-8 character."""
    try:
        with path.open("rb") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def last_sequence(path: Path) -> int:
    """Resume the manual sequence once per process, without replaying old items."""
    last = 0
    for row in records(path):
        key = str(row.get("id", ""))
        if key.startswith("m") and key[1:].isdecimal():
            try:
                last = max(last, int(key[1:]))
            except ValueError:
                continue
    return last


def daily_stats(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record_day(row: dict) -> int | None:
    """Accept legacy string dates and the recorder's clock stamp."""
    value = row.get("day", row.get("_day"))
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isdecimal():
        try:
            return int(value)
        except ValueError:
            return None
    return None


def publication_window(
    directory: Path, outlet: str, message: str, published_day: int
) -> tuple[int | None, int | None] | None:
    """Half-open window for a reused id. None means the evidence is ambiguous.

    A resident can see a programme on a later day. Only the next publication
    of the same id at this outlet rules out a read of the previous programme.
    Unique ids need no date filter, even when a legacy read lacks its day.
    """
    days = []
    for row in records(directory / "messages.jsonl"):
        if row.get("outlet_id") != outlet or row.get("id") != message:
            continue
        day = record_day(row)
        if day is None:
            return None
        days.append(day)
    if published_day not in days:
        raise LookupError("no such message on the given publication day")
    if len(days) == 1:
        return None, None
    if days.count(published_day) > 1 or days != sorted(days):
        return None
    index = days.index(published_day)
    return published_day, days[index + 1] if index + 1 < len(days) else None


def _snapshots(path: Path) -> Iterator[tuple[tuple[str, str], str, dict[str, Any]]]:
    """Older records only store population on the daily summary."""
    for key_day, summary in daily_stats(path).items():
        if not isinstance(summary, dict) or not isinstance(summary.get("messages"), list):
            continue
        try:
            day = int(key_day)
        except ValueError:
            continue
        for item in summary["messages"]:
            if not isinstance(item, dict):
                continue
            try:
                reached = int(item["reached"])
                population = int(item.get("population", summary.get("population")) or 0)
            except (TypeError, ValueError, KeyError, OverflowError):
                continue
            if reached < 0 or population < 0:
                continue
            key = (str(item.get("outlet_id")), str(item.get("message_id")))
            rate = round(reached / population, 4) if population and reached <= population else None
            yield (
                key,
                str(item.get("title") or ""),
                {
                    "day": day,
                    "reached": reached,
                    "population": population,
                    "reach_rate": rate,
                },
            )


def _publication(candidates: list[tuple[int, dict]], title: str, day: int) -> dict | None:
    """Match snapshots conservatively when an old run reused message ids."""
    # A coarse step can drain at the period's clock time and settle the
    # first chunk earlier. Only reused ids need a day match.
    if len(candidates) == 1:
        row = candidates[0][1]
        return row if not title or row.get("title") == title else None
    latest = max((date for date, _ in candidates if date <= day), default=None)
    matches = [row for date, row in candidates if date == latest and (not title or row.get("title") == title)]
    return matches[0] if len(matches) == 1 else None


def messages(directory: Path) -> list[dict[str, Any]]:
    """Join by outlet, message and publication date across normal and coarse runs.

    The publication day and the end of a coarse period may differ. Earlier
    runs sometimes repeated cumulative snapshots on quiet days or reused ids
    on resume. Assign each snapshot to the latest matching publication
    at that time. A missing settlement remains distinct from zero viewers.
    """
    rows = list(records(directory / "messages.jsonl"))
    published: dict[tuple[str, str], list[tuple[int, dict]]] = defaultdict(list)
    for row in rows:
        row["stats"] = None
        day = record_day(row) or 0
        published[str(row.get("outlet_id")), str(row.get("id"))].append((day, row))

    for key, title, stats in _snapshots(directory / "stats.json"):
        msg = _publication(published.get(key, []), title, stats["day"])
        if msg and (msg["stats"] is None or msg["stats"]["day"] < stats["day"]):
            msg["stats"] = stats
    return rows
