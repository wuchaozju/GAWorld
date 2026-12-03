"""Place school commitments on the shared day schedule, preserving surrounding activities."""

from __future__ import annotations

from gaworld.core.clock import minutes_to_time_str, time_str_to_minutes

SLOTS = {"am": "09:00", "pm": "14:00", "practice": "15:30", "club": "17:00", "support": "16:15"}


def apply_school_schedule(schedule, row, day, *, extra=()):
    if row.get("status") != "active" or not row.get("term") or day in row["absences"]:
        entries = list(extra)
    else:
        plan = row["plan"]
        entries = [
            (c.get("slot", "am"), f"在{plan['school']}上课：{c.get('name', c['id'])}")
            for c in plan.get("courses", [])
            if c["id"] in row["schedule"]
        ]
        if row.get("support"):
            entries.append(("support", "参加学校辅导"))
        if row.get("club"):
            entries.append(("club", "参加社团：" + row["club"]))
        if row.get("partner"):
            entries.append((plan["practice"].get("slot", "practice"), "在" + row["partner"] + "实习"))
        entries.extend(extra)
    result = dict(schedule)
    for slot, label in entries:
        start = SLOTS.get(slot, slot)
        minute = time_str_to_minutes(start)
        if minute is None:
            continue
        finish = minutes_to_time_str(minute + 45)
        previous = [t for t in result if t <= finish]
        if previous:
            result.setdefault(finish, result[max(previous)])
        # Replace only the class block. Later work and care activities still occur.
        for t in list(result):
            if start <= t < finish:
                result[t] = label
        result[start] = label
    return sorted(result.items())


def occupied_by_commitment(schedule, slot):
    start = time_str_to_minutes(SLOTS.get(slot, slot))
    if start is None:
        return False
    prior = ""
    overlap = []
    for time, activity in sorted(schedule):
        minute = time_str_to_minutes(time)
        if minute is None:
            continue
        if minute <= start:
            prior = activity
        elif minute < start + 45:
            overlap.append(activity)
    return any(
        word in activity
        for activity in [prior, *overlap]
        for word in ("兼职", "照料", "照护", "接送", "社团")
    )


def put_on_calendar(hook, rows, epoch, day):
    """Use the same schedule map consumed by the live tick loop."""
    from collections import defaultdict
    from datetime import timedelta

    from gaworld.social.network import form_tie

    if (epoch + timedelta(days=day - 1)).weekday() >= 5:
        return {}
    conflicts = {}
    schedule_map = hook.get("schedule_map") or {}
    agents = {int(a["id"]): a for a in hook.get("agents", [])}
    duties = defaultdict(set)
    groups = defaultdict(list)
    for i, row in rows.items():
        if i not in agents or row["status"] != "active" or not row.get("term") or day in row["absences"]:
            continue
        plan = row["plan"]
        missed = [
            c["id"]
            for c in plan.get("courses", [])
            if c["id"] in row["schedule"]
            and occupied_by_commitment(schedule_map.get(i, []), c.get("slot", "am"))
        ]
        if row.get("partner") and occupied_by_commitment(
            schedule_map.get(i, []), plan["practice"].get("slot", "practice")
        ):
            missed.append("practice")
        if missed:
            conflicts[i] = missed
        for course in plan.get("courses", []):
            if course["id"] in row["schedule"] and course["id"] not in missed:
                groups[row["program"], row.get("class_number", 1), course["id"]].append(i)
                if course.get("teacher_id") is not None:
                    duties[int(course["teacher_id"])].add(
                        (course.get("slot", "am"), "授课：" + course.get("name", course["id"]))
                    )
        if row["stage"] in ("学前", "小学") and row["payer"] != i:
            duties[row["payer"]].add(("08:00", "送孩子到" + plan["school"]))
            duties[row["payer"]].add(("16:30", "接孩子放学"))
    for i in agents:
        if i in schedule_map:
            row = dict(rows.get(i, {}))
            if i in conflicts:
                row["schedule"] = [k for k in row["schedule"] if k not in conflicts[i]]
                if "practice" in conflicts[i]:
                    row["partner"] = None
            schedule_map[i] = apply_school_schedule(schedule_map[i], row, day, extra=sorted(duties[i]))
    for participants in groups.values():
        ordered = sorted(participants)
        if len(ordered) >= 2:
            for i, peer in zip(ordered, ordered[1:] + ordered[:1], strict=True):
                form_tie(agents[i], peer, tie_origin="school", current_day=day)
    return conflicts
