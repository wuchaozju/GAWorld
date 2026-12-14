"""Consistent read-only resident, school and cohort views."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from gaworld.education import admissions, store
from gaworld.education.catalog import six_months_after
from gaworld.education.teaching import next_opening


def _waitlisted(row, key):
    return (
        row["status"] in ("unassigned", "graduated")
        and not row["program"]
        and row.get("applications", {}).get("outcomes", {}).get(key) == "waitlisted"
    )


def _program_identity(key, plan):
    return {
        "id": key,
        "name": plan.get("name", key),
        "school": plan["school"],
        "department": plan.get("department", ""),
        "stage": plan["stage"],
        "capacity": plan["capacity"],
    }


def report(path, *, resident_id=None, cohort=None, school_summary=False, roster_program=None):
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
        if not school_summary:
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
        catalog = store.get_meta(db, "catalog", {})
        if resident_id is not None and rows:
            result["eligible_programs"] = [
                key for key, program in catalog.items() if admissions.can_apply(rows[0], program)
            ]
        if school_summary:
            result["catalog"] = catalog
        for key, p in catalog.items():
            batches = [
                app
                for r in rows
                for app in [*r.get("past_applications", []), r.get("applications", {})]
                if key in app.get("choices", []) and (cohort is None or app["day"] == cohort)
            ]
            admitted = sum(
                a["program"] == key and (cohort is None or a["cohort"] == cohort)
                for r in rows
                for a in r["admissions"]
            )
            roster = None
            if roster_program == key:
                roster = result["roster"] = []
            result["programs"].append(
                {
                    **_program_identity(key, p),
                    **_seats(key, p, rows, cohort, roster, school_summary),
                    "applied": len(batches),
                    "reported": admitted,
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


def _curriculum(plan):
    practice = plan.get("practice")
    return {
        "terms": plan["terms"],
        "tuition_cents": plan.get("tuition_cents", 0),
        "aid_cents": plan.get("aid_cents", 0),
        "min_credits": plan.get("min_credits", 0),
        "entry_degrees": plan.get("entry_degrees", []),
        "mentors": plan.get("mentors", {}),
        "milestones": plan.get("milestones", []),
        "practice": {
            "provider": practice["provider"],
            "capacity": practice["capacity"],
            "requires_signoff": practice.get("requires_signoff", False),
        }
        if practice
        else None,
        "courses": [
            {
                "id": c["id"],
                "name": c.get("name", c["id"]),
                "credits": c.get("credits", 1),
                "semester": c.get("semester", 1),
                "capacity": c.get("capacity", plan["capacity"]),
                "slot": c.get("slot", "am"),
                "elective": c.get("elective", False),
            }
            for c in plan.get("courses", [])
        ],
    }


def _seats(key, plan, rows, cohort, roster, school_summary):
    # Seats and mentor assignments span all cohorts, even in an intake-specific report.
    occupied = 0
    assignments = Counter()
    counts = Counter()
    barriers = Counter()
    for r in rows:
        status = r["status"]
        offer = r.get("offer") or {}
        if status in ("active", "paused") and r["program"] == key:
            intake = r["cohort"]
            occupied += 1
            assignments[r["mentor"]] += 1
        elif status == "offered" and offer.get("program") == key:
            intake = offer["day"]
            occupied += 1
            assignments[offer.get("mentor")] += 1
        elif _waitlisted(r, key):
            status = "waitlisted"
            intake = r["applications"]["day"]
        else:
            continue
        if cohort is not None and intake != cohort:
            continue
        counts[status] += 1
        enrolled = status in ("active", "paused")
        if enrolled:
            barriers.update(r.get("barriers", []))
        if roster is not None:
            roster.append(
                {
                    "id": r["id"],
                    "name": r["name"],
                    "status": status,
                    "cohort": intake,
                    "in_run": r.get("in_run", True),
                    "terms_done": r["terms_done"] if enrolled else 0,
                    "credits": sum(r["credits"].values()) if enrolled else 0,
                    "position": r["applications"].get("positions", {}).get(key)
                    if status == "waitlisted"
                    else None,
                }
            )
    seats = {
        "enrolled": counts["active"] + counts["paused"],
        "waiting": counts["waitlisted"],
        "barriers": dict(barriers),
    }
    if not school_summary:
        return seats
    available = max(0, plan["capacity"] - occupied)
    if "mentors" in plan:
        places = sum(max(0, limit - assignments[mentor]) for mentor, limit in plan["mentors"].items())
        available = min(available, places)
    return {**seats, "available": available, "offered": counts["offered"], "paused": counts["paused"]}


def university_report(path, config, *, cohort=None, program=None):
    """Read one snapshot. Only use configured programs when no run catalog exists."""
    data = report(path, cohort=cohort, school_summary=True, roster_program=program)
    preview = "catalog" not in data
    catalog = data.get("catalog", config.get("programs", {}))
    records = {p["id"]: p for p in data["programs"]}
    programs = []
    for key, plan in catalog.items():
        if plan.get("stage") not in ("大专", "本科", "硕士", "博士") or (
            program is not None and program != key
        ):
            continue
        if preview:
            summary = _program_identity(key, plan)
            summary.update(
                dict.fromkeys(
                    ("enrolled", "applied", "reported", "waiting", "offered", "paused", "available")
                )
            )
            summary["barriers"] = {}
        else:
            summary = records[key]
        programs.append({**summary, **_curriculum(plan)})
    selected = {p["id"] for p in programs}
    result = {
        "enabled": bool(config.get("enabled")),
        "preview": preview,
        "day": data["day"],
        "date": data["date"],
        "next_opening": data["next_opening"],
        "programs": programs,
        "cohorts": [c for c in data["cohorts"] if c["program"] in selected],
    }
    if program is not None:
        result["roster"] = data.get("roster", []) if program in selected else []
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
