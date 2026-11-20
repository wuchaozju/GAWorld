"""Matching a bank's signature against the city's own event stream.

A hit is a *literal* match: severity clears the floor AND the event's
type/topic is the one the signature names OR its text carries one of the
signature's words. A suspect is an event that clears the floor but reads
like the same thing without saying so; a model call decides, and a suspect
never counts as a hit — it is reported separately so the reader can see it.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any

#: How many suspect candidates are handed to the judge in one call.
MAX_JUDGE_CANDIDATES = 8

Judge = Callable[[list[dict[str, Any]], dict[str, Any]], list[bool]]


def read_timeline(path: str) -> list[dict[str, Any]]:
    """The day's city-level events the environment generator produced.

    The simulator writes **one line per step**, with the step's events nested
    inside it (``{"scope": "day", "day": 42, "events": [...]}``), so the lines
    are flattened here and every event inherits its step's day number.

    Only ``scope: day`` lines are read: a tick-scoped wobble is not a
    city-level event happening.
    """
    events: list[dict[str, Any]] = []
    if not path or not os.path.exists(path):
        return events
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(payload, dict):
                    continue
                if str(payload.get("scope") or "") != "day":
                    continue
                day = int(payload.get("day") or 0)
                nested = payload.get("events")
                if not isinstance(nested, list):
                    nested = []
                for event in nested:
                    if not isinstance(event, dict):
                        continue
                    item = dict(event)
                    item["day"] = day
                    item.setdefault("date", str(payload.get("date") or ""))
                    events.append(item)
    except OSError:
        return events
    return events


def _severity(event: dict[str, Any]) -> float:
    try:
        return float(event.get("severity", 0.0))
    except (TypeError, ValueError):
        return 0.0


def _day(event: dict[str, Any]) -> int:
    """The sim day an event belongs to.

    A stream that carries no day numbers is one day's events, so they all
    land on day 1 and the earliest hit is the occurrence.
    """
    try:
        day = int(event.get("day") or 0)
    except (TypeError, ValueError):
        day = 0
    return day or 1


def _text(event: dict[str, Any]) -> str:
    return f"{event.get('name') or ''} {event.get('description') or ''}"


def literal_hit(event: dict[str, Any], signature: dict[str, Any]) -> bool:
    """Whether the event matches the signature literally."""
    floor = float(signature.get("min_severity") or 0.0)
    if _severity(event) < floor:
        return False
    wanted_type = str(signature.get("type") or "").strip()
    wanted_topic = str(signature.get("topic") or "").strip()
    domain_ok = (wanted_type and str(event.get("type") or "") == wanted_type) or (
        wanted_topic and str(event.get("topic") or "") == wanted_topic
    )
    if domain_ok:
        return True
    text = _text(event)
    return any(str(word) and str(word) in text for word in (signature.get("keywords") or []))


def _brief(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": str(event.get("name") or ""),
        "type": str(event.get("type") or ""),
        "topic": str(event.get("topic") or ""),
        "severity": _severity(event),
        "day": _day(event),
        "description": str(event.get("description") or "")[:200],
    }


def match_stream(
    events: list[dict[str, Any]],
    signature: dict[str, Any],
    *,
    judge: Judge | None = None,
) -> dict[str, Any]:
    """Match one signature against a city's event stream.

    ``judge`` receives the suspect candidates and the signature and returns
    one boolean per candidate. Without it, nothing is ever suspected — the
    module never guesses on its own.

    Only ``scope: day`` events count: a tick-scoped wobble is not a
    city-level event happening.
    """
    result: dict[str, Any] = {
        "hit": False,
        "matches": [],
        "suspects": [],
        "first_day": None,
        "scanned": len(events),
    }
    if not signature or not signature.get("keywords"):
        return result

    floor = float(signature.get("min_severity") or 0.0)
    candidates: list[dict[str, Any]] = []
    for event in events:
        if str(event.get("scope") or "day") != "day":
            continue
        if literal_hit(event, signature):
            result["matches"].append(_brief(event))
        elif _severity(event) >= floor:
            candidates.append(event)

    if judge and candidates:
        picked = candidates[:MAX_JUDGE_CANDIDATES]
        try:
            verdicts = list(judge([_brief(item) for item in picked], dict(signature)))
        except Exception:  # a failed judgement is not a hit and not a crash
            verdicts = []
        for index, item in enumerate(picked):
            if index < len(verdicts) and bool(verdicts[index]):
                result["suspects"].append(_brief(item))

    if result["matches"]:
        result["hit"] = True
        result["first_day"] = min(int(item.get("day") or 0) for item in result["matches"])
    return result


__all__ = ["MAX_JUDGE_CANDIDATES", "Judge", "literal_hit", "match_stream", "read_timeline"]
