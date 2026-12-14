"""World-local public view of the run's resident registry, including archived residents."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from gaworld.health.model import status as health_status
from gaworld.population.lifecycle import needs_caregiver

SNAPSHOT = "resident_lifecycle.json"

SUMMARY_FIELDS = (
    "id",
    "name",
    "age",
    "gender",
    "job",
    "birth_day",
    "death_day",
    "death_age",
    "death_rule",
    "removed_day",
)


def capture_health(agent, day, events, actions):
    """Keep health transitions and care, including multiple distinct events in one day."""
    if not events and not actions:
        return
    ledger = agent.setdefault("resident_lifecycle", {}).setdefault("health_history", [])
    known = []
    for prior in reversed(ledger):
        if prior["day"] != day:
            break
        known.append(prior)
    for event in (*events, *actions):
        row = {
            "day": int(day),
            **{
                k: event[k]
                for k in ("kind", "label", "severity", "cost", "times", "caregiver_id")
                if k in event
            },
        }
        if row not in known:
            ledger.append(row)
            known.append(row)


def _card(agent):
    life = agent.get("resident_lifecycle", {})
    ext = agent.get("ext") or {}
    family = ext.get("family") or {}
    return {
        **{
            k: agent[k]
            for k in ("id", "name", "age", "gender", "job", "employment", "residence")
            if k in agent
        },
        **{
            k: life[k]
            for k in ("birth_day", "death_day", "death_age", "death_rule", "removed_day")
            if k in life
        },
        "playable": "death_day" not in life and "removed_day" not in life and not needs_caregiver(agent),
        "health_history": life.get("health_history", []),
        "health": health_status(agent) if ext.get("health") else {},
        "family": {
            **{k: family[k] for k in ("household_id", "household_type", "marital_status") if k in family},
            "members": [
                {k: m[k] for k in ("agent_id", "name", "role", "age", "coresident", "deceased") if k in m}
                for m in family.get("members", [])
            ],
        },
    }


def write_snapshot(records_dir, day, residents):
    """Atomically publish the settled roster. Concurrent readers see one complete day."""
    root = Path(records_dir)
    root.mkdir(parents=True, exist_ok=True)
    cards = sorted((_card(agent) for agent in residents), key=lambda row: row["id"])
    dead = sum(row.get("death_day") is not None for row in cards)
    snapshot = {
        "day": int(day),
        "living": sum(row.get("death_day") is None and row.get("removed_day") is None for row in cards),
        "deceased": dead,
        "births": sum(row.get("birth_day") is not None for row in cards),
        "residents": cards,
    }
    with tempfile.NamedTemporaryFile(mode="w", dir=root, encoding="utf-8", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(snapshot, stream, ensure_ascii=False, separators=(",", ":"))
            stream.close()
            os.replace(temporary, root / SNAPSHOT)
        finally:
            temporary.unlink(missing_ok=True)


def read_snapshot(records_dir):
    try:
        with (Path(records_dir) / SNAPSHOT).open(encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return {"day": None, "living": 0, "deceased": 0, "births": 0, "residents": []}
