"""The verdict, computed by code.

Nothing here asks a model whether an event will happen. The mechanism track
counts how many of the quiet worlds grew the event on their own; the
resident track counts how many residents expected it; the band is a lookup
on the first number.

The number is an *empirical frequency under these seeds, this model and
this setup* — not a calibrated probability, and the report says so.
"""

from __future__ import annotations

from typing import Any

#: ``(lower bound inclusive, key, label)``, highest first.
BANDS: tuple[tuple[float, str, str], ...] = (
    (0.8, "near_certain", "几乎必然发生"),
    (0.5, "likely", "更可能发生"),
    (0.2, "risk", "存在风险"),
    (0.0, "unlikely", "在本次设定下不太可能"),
)

#: Below this many surviving quiet worlds the frequency is not worth a band.
MIN_WORLDS_FOR_A_BAND = 2


def band_table() -> list[dict[str, Any]]:
    """The bands, with the numbers that decide them.

    The page shows the reader where a run landed and what each band
    means. The thresholds come from here so the table cannot drift away
    from the bands the verdict actually uses.
    """
    rows: list[dict[str, Any]] = []
    for index, (lower, key, label) in enumerate(BANDS):
        upper = 1.0 if index == 0 else BANDS[index - 1][0]
        if index == 0:
            range_label = f"{round(lower * 100)}% 以上"
        elif index == len(BANDS) - 1:
            range_label = f"{round(upper * 100)}% 以下"
        else:
            range_label = f"{round(lower * 100)}%–{round(upper * 100)}%"
        rows.append({"key": key, "label": label, "range_label": range_label, "lower": lower})
    rows.append(
        {
            "key": "insufficient",
            "label": "证据不足",
            "range_label": f"跑完的安静世界少于 {MIN_WORLDS_FOR_A_BAND} 个",
            "lower": None,
        }
    )
    return rows


def band(frequency: float | None, *, ok_worlds: int = 0, seeds: int = 0) -> dict[str, Any]:
    """The verdict band for a mechanism frequency."""
    if frequency is None:
        return {"key": "insufficient", "label": "证据不足", "frequency": None}
    if seeds and ok_worlds < MIN_WORLDS_FOR_A_BAND:
        return {"key": "insufficient", "label": "证据不足", "frequency": frequency}
    for lower, key, label in BANDS:
        if frequency >= lower:
            return {"key": key, "label": label, "frequency": frequency}
    return {"key": "unlikely", "label": "在本次设定下不太可能", "frequency": frequency}


def mechanism_frequency(worlds: list[dict[str, Any]], *, seeds: int) -> dict[str, Any]:
    """How often the city grew the event by itself.

    Only the **quiet** worlds count: a shocked world has the event injected
    into it, so it always "hits" and says nothing about the city.
    """
    quiet = [world for world in worlds if world.get("role") == "baseline"]
    alive = [world for world in quiet if world.get("status") == "done"]
    hits = [world for world in alive if (world.get("matched") or {}).get("hit")]
    suspects = sum(len((world.get("matched") or {}).get("suspects") or []) for world in alive)
    frequency = (len(hits) / len(alive)) if alive else None
    return {
        "hits": len(hits),
        "ok_worlds": len(alive),
        "quiet_worlds": len(quiet),
        "seeds": int(seeds),
        "frequency": frequency,
        "suspects": suspects,
        # The near-misses themselves, so the reader can see what the city
        # said instead of the event's words.
        "suspect_events": [
            {
                "world_id": world.get("world_id"),
                "suspects": (world.get("matched") or {}).get("suspects") or [],
            }
            for world in alive
            if (world.get("matched") or {}).get("suspects")
        ],
        "hit_events": [
            {
                "world_id": world.get("world_id"),
                "first_day": (world.get("matched") or {}).get("first_day"),
                "matches": (world.get("matched") or {}).get("matches") or [],
            }
            for world in hits
        ],
    }


def resident_rate(rehearsal: dict[str, Any] | None) -> dict[str, Any]:
    """What the residents expected, as its own number."""
    if not rehearsal:
        return {"rate": None, "n": 0, "invalid": 0}
    return {
        "rate": rehearsal.get("rate"),
        "n": rehearsal.get("n", 0),
        "invalid": rehearsal.get("invalid", 0),
        "mean_confidence": rehearsal.get("mean_confidence"),
        "forms": rehearsal.get("forms") or {},
        "responses": rehearsal.get("responses") or {},
        # The reader's words for the codes, so nothing is shown raw.
        "labels": rehearsal.get("labels") or {},
        # Each resident's own sentence, so the page can show what they
        # actually said instead of only the share who said yes.
        "answers": rehearsal.get("answers") or [],
    }


def agreement(mechanism: float | None, resident: float | None) -> str:
    """Whether the two tracks read the same way.

    Same side of one half = consistent; opposite sides = divergent; a
    missing reading = unknown.
    """
    if mechanism is None or resident is None:
        return "unknown"
    return "consistent" if (mechanism >= 0.5) == (resident >= 0.5) else "divergent"


__all__ = [
    "BANDS",
    "MIN_WORLDS_FOR_A_BAND",
    "agreement",
    "band",
    "band_table",
    "mechanism_frequency",
    "resident_rate",
]
