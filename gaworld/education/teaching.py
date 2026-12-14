"""Allocate course and placement seats, then audit the locked graduation requirements."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from gaworld.education import store
from gaworld.education.catalog import DEGREES, rank, teaching_days
from gaworld.population.education import EDUCATION_LEVELS


def timetable(db, rows, cfg, seed, day, end, *, joining=None):
    used = Counter()
    rooms, teachers = {}, {}
    workloads = Counter()
    teacher_limits = cfg.get("teacher_load", {})
    if joining is not None:
        for r in rows.values():
            if r["status"] != "active" or r.get("term") != day:
                continue
            for c in r["plan"].get("courses", []):
                if c["id"] not in r["schedule"]:
                    continue
                k = r["program"], c["id"]
                slot = c.get("slot", "am")
                teacher = str(c.get("teacher_id", c.get("teacher", "/".join(k))))
                room = c.get("room", "/".join(k))
                if (teacher, slot) not in teachers:
                    workloads[teacher] += 1
                teachers[teacher, slot] = rooms[room, slot] = k
                used[k] += 1
            if r.get("support"):
                used["support", r["program"]] += 1
            if r.get("partner"):
                used["provider", r["partner"]] += 1
    for row in sorted(rows.values(), key=lambda r: rank(seed, day, r["id"])):
        if (
            not row.get("in_run", True)
            or row["status"] != "active"
            or (joining is not None and row.get("term") == day)
        ):
            continue
        plan = row["plan"]
        opts = cfg.get("students", {}).get(str(row["id"]), {})
        occupied = set(opts.get("busy_slots", []))
        row["club"] = opts.get("club") if "club" not in occupied else None
        if row["club"]:
            occupied.add("club")
        resources = cfg["programs"].get(row["program"], plan)
        course_resources = {c["id"]: c for c in resources.get("courses", [])}
        selected = []
        row["barriers"] = []
        for course in plan.get("courses", []):
            if course.get("elective") and course["id"] not in opts.get("electives", []):
                continue
            if len(selected) >= opts.get("max_courses", len(plan.get("courses", []))):
                break
            key = row["program"], course["id"]
            slot = course.get("slot", "am")
            teacher = str(course.get("teacher_id", course.get("teacher", "/".join(key))))
            room = course.get("room", "/".join(key))
            if course["id"] in row["credits"] or course.get("semester", 1) > row["terms_done"] + 1:
                continue
            reason = ""
            if not set(course.get("requires", [])) <= row["credits"].keys():
                reason = "prerequisite"
            elif slot in occupied or rooms.get((room, slot), key) != key:
                reason = "time_conflict"
            elif teachers.get((teacher, slot), key) != key:
                reason = "teacher_conflict"
            elif (teacher, slot) not in teachers and workloads[teacher] >= teacher_limits.get(teacher, 1000):
                reason = "teacher_load"
            elif used[key] >= course_resources.get(course["id"], course).get(
                "capacity", resources["capacity"]
            ):
                reason = "course_full"
            if reason:
                row["barriers"].append(reason)
                store.event(db, day, row, "course_unavailable", course=course["id"], reason=reason)
                continue
            if (teacher, slot) not in teachers:
                workloads[teacher] += 1
            teachers[teacher, slot] = rooms[room, slot] = key
            used[key] += 1
            occupied.add(slot)
            selected.append(course["id"])
        row.update(
            term=day, term_end=end, schedule=selected, absences=list(range(day, joining or day)), partner=None
        )
        row["missed_slots"] = {}
        row["support"] = False
        if opts.get("support"):
            row["support"] = (
                used["support", row["program"]] < resources.get("support_capacity", 0)
                and "support" not in occupied
            )
            if row["support"]:
                used["support", row["program"]] += 1
                occupied.add("support")
            store.event(db, day, row, "support_accepted" if row["support"] else "support_waitlisted")
        practice = plan.get("practice")
        if practice and not row["practice"] and row["terms_done"] + 1 >= plan["terms"]:
            provider = practice["provider"]
            store.event(db, day, row, "practice_applied", provider=provider)
            if (
                used["provider", provider] < resources.get("practice", practice)["capacity"]
                and practice.get("slot", "practice") not in occupied
            ):
                row["partner"] = provider
                used["provider", provider] += 1
                store.event(db, day, row, "practice_accepted", provider=provider)
            else:
                row["barriers"].append("practice_full")
                store.event(db, day, row, "practice_waitlisted", provider=provider)
        store.event(db, day, row, "scheduled", courses=selected, end=end)


def missing(row):
    p = row["plan"]
    result = [
        c["id"] for c in p.get("courses", []) if not c.get("elective") and c["id"] not in row["credits"]
    ]
    if sum(row["credits"].values()) < p.get("min_credits", 0):
        result.append("credits")
    if row["terms_done"] < p["terms"]:
        result.append("terms")
    if p.get("practice") and not row["practice"]:
        result.append("practice")
    result.extend(m for m in p.get("milestones", []) if m not in row["milestones"])
    if "mentors" in p and not row["mentor"]:
        result.append("mentor")
    return result


def close_term(db, rows, cfg, day, start_date, *, coarse):
    for row in rows.values():
        if row["status"] != "active" or row.get("term_end") != day or row["term"] is None:
            continue
        p = row["plan"]
        opts = cfg.get("students", {}).get(str(row["id"]), {})
        opening = start_date + timedelta(days=row["term"] - 1)
        closing = start_date + timedelta(days=day - 1)
        days = teaching_days(opening, closing)
        absent_days = {d for d in row["absences"] if (start_date + timedelta(days=d - 1)).weekday() < 5}
        absence = len(absent_days)
        fraction = max(0, days - absence) / max(days, 1)
        for course in p.get("courses", []):
            k = course["id"]
            if k not in row["schedule"]:
                continue
            attended = max(0, days - len(absent_days | set(row.get("missed_slots", {}).get(k, []))))
            passed = attended / max(days, 1) >= course.get("min_attendance", 0.75) and k not in opts.get(
                "unfinished", []
            )
            if passed:
                row["credits"][k] = course.get("credits", 1)
            store.event(
                db,
                day,
                row,
                "course_result",
                course=k,
                passed=passed,
                attended=attended,
                expected=days,
                source="period_estimate" if coarse else "scheduled_attendance",
            )
        if (
            row["partner"]
            and max(0, days - len(absent_days | set(row.get("missed_slots", {}).get("practice", []))))
            / max(days, 1)
            >= p.get("practice", {}).get("min_attendance", 0.75)
            and opts.get("practice_complete", True)
            and (not p["practice"].get("requires_signoff") or row.get("practice_signoff") == row["term"])
        ):
            store.event(db, day, row, "practice_completed", provider=row["partner"])
            row["practice"] = True
            store.event(db, day, row, "practice_recognized", provider=row["partner"])
        if row["mentor"] and opts.get("review_pass", True) and fraction > 0:
            remaining = [m for m in p.get("milestones", []) if m not in row["milestones"]]
            if remaining and (
                not p.get("review_required", True) or remaining[0] in row.get("approved_reviews", [])
            ):
                row["milestones"].append(remaining[0])
                store.event(db, day, row, "review_passed", milestone=remaining[0], mentor=row["mentor"])
        row["terms_done"] += 1
        row["missing"] = missing(row)
        row.update(term=None, schedule=[], partner=None)
        if row["missing"]:
            store.event(db, day, row, "academic_review", missing=row["missing"])
            continue
        award = {
            "program": row["program"],
            "stage": p["stage"],
            "cohort": row["cohort"],
            "day": day,
            "date": closing.isoformat(),
            "credits": dict(row["credits"]),
            "on_time": row["terms_done"] == p["terms"] and not row.get("interrupted", False),
        }
        row["history"].append(award)
        store.event(db, day, row, "graduated", **{k: v for k, v in award.items() if k != "day"})
        degree = DEGREES.get(p["stage"], p["stage"])
        if degree in EDUCATION_LEVELS and (
            row["education"] not in EDUCATION_LEVELS
            or EDUCATION_LEVELS.index(degree) > EDUCATION_LEVELS.index(row["education"])
        ):
            row["education"] = degree
        row.update(program=None, status="graduated", student_status="非在读", mentor=None)


def calendar_boundaries(terms, epoch, first, last):
    from gaworld.education.catalog import calendar_terms

    lo = epoch + timedelta(days=first - 1)
    hi = epoch + timedelta(days=last - 1)
    result = []
    for year in range(lo.year - 1, hi.year + 1):
        for start, end in calendar_terms(terms, year):
            for when, action in ((start, "open"), (end, "close")):
                if lo <= when <= hi:
                    result.append(((when - epoch).days + 1, action, (end - epoch).days + 1))
    return sorted(result, key=lambda item: (item[0], item[1] == "close"))


def next_opening(terms, epoch, day):
    current = date.fromisoformat(epoch) + timedelta(days=max(0, day - 1))
    from gaworld.education.catalog import calendar_terms

    return min(
        start
        for year in (current.year, current.year + 1)
        for start, _ in calendar_terms(terms, year)
        if start > current
    ).isoformat()
