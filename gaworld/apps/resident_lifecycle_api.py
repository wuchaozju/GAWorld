"""Read the population of the request's active world, including former residents."""

from __future__ import annotations

from gaworld.apps import world_paths
from gaworld.population.lifecycle_report import SUMMARY_FIELDS, read_snapshot


def handle_get(path, query):
    if path.rstrip("/") != "/api/resident-lifecycle":
        return {"error": "Unknown endpoint"}, 404
    snapshot = read_snapshot(world_paths.records_dir())
    if "id" in query:
        try:
            wanted = int(query["id"][0])
        except (ValueError, TypeError, IndexError):
            return {"error": "Expected an integer resident id"}, 400
        for row in snapshot["residents"]:
            if row["id"] == wanted:
                return {"day": snapshot["day"], "resident": row}, 200
        return {"error": "No lifecycle record for this resident"}, 404
    snapshot["residents"] = [{k: row[k] for k in SUMMARY_FIELDS if k in row} for row in snapshot["residents"]]
    return snapshot, 200
