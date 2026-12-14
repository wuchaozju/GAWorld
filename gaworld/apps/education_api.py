"""World-scoped read views of the simulation's education records."""

from __future__ import annotations

from pathlib import Path

from gaworld.apps import world_paths
from gaworld.education.reporting import report, university_report


def handle_get(path, query):
    path = path.rstrip("/")
    file = Path(world_paths.records_dir()) / "education.sqlite"
    try:
        if path == "/api/education/schools":
            cohort = int(query["cohort"][0]) if query.get("cohort") else None
            view = query.get("view", [""])[0]
            if view == "university":
                program = query.get("program", [None])[0]
                config = world_paths.effective_config().get("education") or {}
                data = university_report(file, config, cohort=cohort, program=program)
                if program is not None and not data["programs"]:
                    return {"error": "Unknown university program"}, 404
                return data, 200
            if view or "program" in query:
                return {"error": "Use view=university to select a university program"}, 400
            data = report(file, cohort=cohort, school_summary=True)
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
                "eligible_programs": data["eligible_programs"],
                "events": data["events"],
                "bills": data["bills"],
                "date": data["date"],
                "next_opening": data["next_opening"],
            }, 200
    except (ValueError, IndexError):
        return {"error": "Expected an integer resident id or cohort"}, 400
    return {"error": "Unknown endpoint"}, 404
