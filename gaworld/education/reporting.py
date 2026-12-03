"""Consistent read-only resident, school and cohort views."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from gaworld.education import store
from gaworld.education.catalog import six_months_after
from gaworld.education.teaching import next_opening


def report(path, *, resident_id=None, cohort=None):
    result = {
        "day": 0,
        "date": None,
        "next_opening": None,
        "students": [],
        "programs": [],
        "events": [],
        "bills": [],
        "cohorts": [],
    }
    if not Path(path).is_file():
        return result
    with store.connection(path, readonly=True) as db:
        day = store.get_meta(db, "day", 0)
        epoch_value = store.get_meta(db, "epoch")
        if not epoch_value:
            return result
        epoch = date.fromisoformat(epoch_value)
        now = epoch + timedelta(days=max(0, day - 1))
        result.update(
            day=day,
            date=now.isoformat(),
            next_opening=next_opening(store.get_meta(db, "terms"), epoch.isoformat(), day),
        )
        where = "" if resident_id is None else " WHERE id=?"
        args = () if resident_id is None else (resident_id,)
        rows = [
            json.loads(r[0]) for r in db.execute("SELECT data FROM students" + where + " ORDER BY id", args)
        ]
        result["students"] = rows
        where = "" if resident_id is None else " WHERE student=?"
        result["bills"] = [
            dict(json.loads(data), id=k)
            for k, data in db.execute("SELECT id,data FROM bills" + where + " ORDER BY id", args)
        ]
        if resident_id is not None:
            result["events"] = [
                {"day": d, "kind": k, "details": json.loads(v)}
                for d, k, v in db.execute("SELECT day,kind,data FROM events" + where + " ORDER BY seq", args)
            ]
        cohorts = {}
        for key, p in store.get_meta(db, "catalog", {}).items():
            batches = [
                app
                for r in rows
                for app in [*r.get("past_applications", []), r.get("applications", {})]
                if key in app.get("choices", []) and (cohort is None or app["day"] == cohort)
            ]
            active = sum(
                r["program"] == key
                and r["status"] in ("active", "paused")
                and (cohort is None or r["cohort"] == cohort)
                for r in rows
            )
            waits = [
                r
                for r in rows
                if r.get("applications", {}).get("outcomes", {}).get(key) == "waitlisted"
                and not r["program"]
                and r["status"] not in ("offered", "withdrawn")
                and (cohort is None or r["applications"]["day"] == cohort)
            ]
            admitted = sum(
                a["program"] == key and (cohort is None or a["cohort"] == cohort)
                for r in rows
                for a in r["admissions"]
            )
            barriers = {}
            for r in rows:
                if r["program"] == key and (cohort is None or r["cohort"] == cohort):
                    for reason in r.get("barriers", []):
                        barriers[reason] = barriers.get(reason, 0) + 1
            result["programs"].append(
                {
                    "id": key,
                    "name": p.get("name", key),
                    "school": p["school"],
                    "department": p.get("department", ""),
                    "stage": p["stage"],
                    "capacity": p["capacity"],
                    "enrolled": active,
                    "applied": len(batches),
                    "reported": admitted,
                    "waiting": len(waits),
                    "barriers": barriers,
                }
            )
        for r in rows:
            intakes = {(a["cohort"], a["program"]): a for a in r["admissions"]}
            for a in intakes.values():
                batch = a["cohort"]
                if cohort is not None and batch != cohort:
                    continue
                key = (batch, a["program"])
                counts = cohorts.setdefault(
                    key,
                    {
                        "cohort": batch,
                        "program": a["program"],
                        "enrolled": 0,
                        "on_time": 0,
                        "graduated": 0,
                        "mature": 0,
                        "employed": 0,
                        "unknown": 0,
                        "immature": 0,
                    },
                )
                counts["enrolled"] += 1
                for award in r["history"]:
                    if (award["cohort"], award["program"]) != key:
                        continue
                    counts["graduated"] += 1
                    counts["on_time"] += int(award["on_time"])
                    cutoff = six_months_after(date.fromisoformat(award["date"]))
                    if cutoff > now:
                        counts["immature"] += 1
                        continue
                    counts["mature"] += 1
                    until = (cutoff - epoch).days + 1
                    outcomes = [
                        o["outcome"] for o in r["outcomes"] if o["day"] <= until <= o.get("through", o["day"])
                    ]
                    outcome = outcomes[-1] if outcomes else "unknown"
                    counts["employed"] += outcome == "employed"
                    counts["unknown"] += outcome == "unknown"
        result["cohorts"] = [cohorts[key] for key in sorted(cohorts)]
    return result


def compare_worlds(summary, directories):
    """Add descriptive cohort counts only for worlds that produced education observations."""
    series = {}
    for world_id, directory in directories.items():
        path = directory / "records" / "education.sqlite"
        if path.is_file():
            series[world_id] = report(path)
    if not series:
        return
    baseline = series.get(summary["baseline_id"], {})
    base_rows = {(r["cohort"], r["program"]): r for r in baseline.get("cohorts", [])}
    baseline_ids = {r["id"] for r in baseline.get("students", [])}
    comparisons = []
    for world in summary["worlds"]:
        data = series.get(world["id"])
        if not data:
            continue
        comparable = (
            data["date"] == baseline.get("date") and {r["id"] for r in data["students"]} == baseline_ids
        )
        for row in data["cohorts"]:
            base = base_rows.get((row["cohort"], row["program"]))
            delta = row["graduated"] - base["graduated"] if base and comparable else None
            comparisons.append(
                {"world_id": world["id"], "as_of": data["date"], **row, "graduated_delta": delta}
            )
        if data["cohorts"]:
            graduated = sum(r["graduated"] for r in data["cohorts"])
            summary["summary"].append(f"{world['label']} · 截至 {data['date']} 授予 {graduated} 份毕业证书。")
    summary["education_cohorts"] = comparisons
