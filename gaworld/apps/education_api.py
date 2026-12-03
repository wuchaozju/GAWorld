"""World-scoped read views of the simulation's education records."""

from __future__ import annotations

from pathlib import Path

from gaworld.apps import world_paths
from gaworld.education.reporting import report


def handle_get(path, query):
    path = path.rstrip("/")
    file = Path(world_paths.records_dir()) / "education.sqlite"
    try:
        if path == "/api/education/schools":
            cohort = int(query["cohort"][0]) if query.get("cohort") else None
            data = report(file, cohort=cohort)
            return {k: data[k] for k in ("date", "day", "next_opening", "programs", "cohorts")}, 200
        if path == "/api/education/resident":
            raw = int(query.get("id", [""])[0])
            if not 0 < raw < 2**63:
                raise ValueError
            data = report(file, resident_id=raw)
            if not data["students"]:
                return {"error": "No education record for this resident"}, 404
            return {
                "student": data["students"][0],
                "events": data["events"],
                "bills": data["bills"],
                "date": data["date"],
                "next_opening": data["next_opening"],
            }, 200
    except (ValueError, IndexError):
        return {"error": "Expected an integer resident id or cohort"}, 400
    return {"error": "Unknown endpoint"}, 404
