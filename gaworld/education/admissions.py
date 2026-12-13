"""Preference matching and exclusive enrollment changes."""

from __future__ import annotations

from collections import Counter, deque
from copy import deepcopy

from gaworld.education import store
from gaworld.education.catalog import STATUS, rank

NEXT = {
    "学前": ("小学",),
    "小学": ("初中",),
    "初中": ("普高", "中职"),
    "普高": ("本科", "大专"),
    "中职": ("大专", "本科"),
    "大专": ("本科",),
    "本科": ("硕士",),
    "硕士": ("博士",),
}


def choices(row, programs, opts, seed, *, day=None):
    if row["status"] in ("active", "paused", "external", "offered", "withdrawn"):
        return []
    previous = row["history"][-1]["stage"] if row["history"] else None
    if previous and not opts.get("continue", True):
        return []
    allowed = NEXT.get(previous, ()) if previous else (row["student_status"],)
    if not previous and "birth_day" in row and day is not None:
        age = (day - row["birth_day"]) // 365
        if age < 3:
            return []
        allowed = ("学前",) if age < 6 else ("小学",)
    explicit = opts.get("choices") if not previous else opts.get("next_choices")
    candidates = (
        explicit
        if explicit is not None
        else [
            k
            for k, p in programs.items()
            if STATUS.get(p["stage"], p["stage"]) in allowed or p["stage"] in allowed
        ]
    )

    def preference(key):
        p = programs[key]
        score = (
            opts.get("interest", {}).get(key, 0)
            - opts.get("commute", {}).get(key, 0)
            - max(0, p.get("tuition_cents", 0) - p.get("aid_cents", 0)) * opts.get("cost_weight", 0)
        )
        return -score, rank(seed, row["id"], key)

    if explicit is None:
        candidates.sort(key=preference)
    if previous:
        candidates = [key for key in candidates if programs[key]["stage"] in allowed]
    return list(dict.fromkeys(candidates))


def eligible(row, p):
    same_existing_stage = not row["history"] and row["student_status"] == STATUS.get(p["stage"], p["stage"])
    return (same_existing_stage or not p.get("entry_degrees") or row["education"] in p["entry_degrees"]) and (
        not p.get("districts") or row["district"] in p["districts"]
    )


def can_apply(row, program):
    """Use the same entry requirements for the registrar and a queued request."""
    return (
        row["status"] in ("withdrawn", "unassigned", "graduated")
        and eligible(row, program)
        and (not row["history"] or program["stage"] in NEXT.get(row["history"][-1]["stage"], ()))
    )


def eligible_mentors(p, rows, program):
    used = Counter(
        r["mentor"] for r in rows.values() if r["program"] == program and r["status"] in ("active", "paused")
    )
    for r in rows.values():
        pending = r.get("offer") or {}
        if pending.get("program") == program and pending.get("mentor"):
            used[pending["mentor"]] += 1
    return [key for key, n in sorted(p.get("mentors", {}).items()) if used[key] < n]


def enroll(db, day, row, key, p, rows, *, transfer=False):
    old = row["program"]
    previous_credits = row["credits"] if transfer else {}
    if transfer:
        row.setdefault("transcripts", []).append(
            {
                "program": old,
                "cohort": row["cohort"],
                "through": day,
                "credits": dict(previous_credits),
                "milestones": list(row["milestones"]),
            }
        )
    classes = Counter(
        r.get("class_number", 1)
        for r in rows.values()
        if r["program"] == key and r["status"] in ("active", "paused")
    )
    number = next(n for n in range(1, len(rows) + 2) if classes[n] < p.get("class_size", 30))
    row.update(
        program=key,
        plan=deepcopy(p),
        class_number=number,
        stage=p["stage"],
        status="active",
        cohort=day,
        interrupted=False,
        terms_done=0,
        credits={
            c["id"]: previous_credits[c["id"]]
            for c in p.get("courses", [])
            if c["id"] in previous_credits and c["id"] in p.get("transfer_credit_ids", [])
        },
        milestones=[],
        approved_reviews=[],
        practice_signoff=None,
        practice=False,
        mentor=None,
        missing=[],
        schedule=[],
        term=None,
    )
    if p.get("mentors"):
        reservation = row.get("offer") or {}
        available = eligible_mentors(p, rows, key)
        mentor = reservation.get("mentor") if reservation.get("program") == key else None
        if not mentor and not available:
            raise ValueError("mentor unavailable")
        row["mentor"] = mentor or available[0]
    if p["stage"] != "学前":
        row["student_status"] = STATUS.get(p["stage"], p["stage"])
    row["offer"] = None
    row.pop("requested", None)
    row["admissions"].append({"program": key, "cohort": day, "stage": p["stage"]})
    store.event(db, day, row, "transfer" if transfer else "enrolled", program=key, previous=old)


def offer(db, day, row, key, plan, rows, options):
    row["offer"] = {"program": key, "day": day}
    if plan.get("mentors"):
        available = eligible_mentors(plan, rows, key)
        if not available:
            raise ValueError("mentor unavailable")
        row["offer"]["mentor"] = available[0]
    if options.get(str(row["id"]), {}).get("manual_report"):
        row["status"] = "offered"
        row["applications"]["outcomes"][key] = "offered"
    else:
        enroll(db, day, row, key, plan, rows)


def refill(db, rows, cfg, key, batch, day):
    candidates = []
    for row in rows.values():
        app = row.get("applications", {})
        if (
            row.get("in_run", True)
            and app.get("day") == batch
            and app.get("outcomes", {}).get(key) == "waitlisted"
            and row["status"] in ("unassigned", "graduated")
        ):
            candidates.append((app["positions"][key], row["id"]))
    if candidates:
        _, i = min(candidates)
        row = rows[i]
        row["applications"]["outcomes"][key] = "accepted"
        store.event(db, day, row, "offered", program=key, from_waitlist=True)
        offer(db, day, row, key, cfg["programs"][key], rows, cfg.get("students", {}))
        return row
    return None


def match(db, day, programs, rows, options, seed):
    held = {key: [] for key in programs}
    waiting = {key: [] for key in programs}
    vacancies = {}
    for key, p in programs.items():
        active = [r for r in rows.values() if r["program"] == key and r["status"] in ("active", "paused")]
        vacancies[key] = max(0, p["capacity"] - len(active))
        if "mentors" in p:
            loads = Counter(r["mentor"] for r in active)
            vacancies[key] = min(vacancies[key], sum(max(0, n - loads[m]) for m, n in p["mentors"].items()))
    priorities = {}
    queue = deque()
    wishes = {}
    for i, row in rows.items():
        if not row.get("in_run", True):
            continue
        opts = options.get(str(i), {})
        keys = choices(row, programs, opts, seed, day=day)
        if row.get("requested") and row["status"] == "unassigned":
            keys = [row["requested"]]
        if not keys:
            continue
        if "applications" in row:
            row.setdefault("past_applications", []).append(row["applications"])
        row["applications"] = {
            "day": day,
            "choices": keys,
            "outcomes": {},
            "seed": seed,
            "source": "resident" if row.get("requested") else "scenario" if opts else "stage_match",
        }
        store.event(db, day, row, "applied", choices=keys)
        wishes[i] = deque(keys)
        queue.append(i)
    while queue:
        i = queue.popleft()
        if not wishes[i]:
            continue
        key = wishes[i].popleft()
        row = rows[i]
        p = programs[key]
        if not eligible(row, p) or key in options.get(str(i), {}).get("decline", []):
            row["applications"]["outcomes"][key] = "ineligible" if not eligible(row, p) else "declined"
            queue.append(i)
            continue
        priorities[i, key] = (
            -options.get(str(i), {}).get("priority", {}).get(key, 0),
            rank(seed, day, key, i),
            i,
        )
        held[key].append(i)
        held[key].sort(key=lambda student: priorities[student, key])
        if len(held[key]) > vacancies[key]:
            rejected = held[key].pop()
            waiting[key].append(rejected)
            rows[rejected]["applications"]["outcomes"][key] = "waitlisted"
            queue.append(rejected)
    for key, ids in held.items():
        for i in ids:
            row = rows[i]
            row["applications"]["outcomes"][key] = "accepted"
            store.event(db, day, row, "offered", program=key)
            offer(db, day, row, key, programs[key], rows, options)
    for key, ids in waiting.items():
        for position, i in enumerate(sorted(ids, key=lambda student: priorities[student, key]), 1):
            rows[i]["applications"].setdefault("positions", {})[key] = position
            store.event(db, day, rows[i], "waitlisted", program=key, position=position)
