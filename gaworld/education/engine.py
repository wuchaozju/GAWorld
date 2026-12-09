"""The world writer. Roster, enrollment transitions and boundary cursors commit together."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from gaworld.education import admissions, store, teaching
from gaworld.education.catalog import validate
from gaworld.population.education import education_attributes


class Education:
    def __init__(self, path, config, *, seed, start_date, fresh=False):
        validate(config)
        self.path = Path(path)
        self.cfg = config
        store.init(path)
        with store.connection(path) as db:
            if fresh:
                for table in ("events", "students", "bills", "meta"):
                    db.execute(f"DELETE FROM {table}")
            self.seed = store.get_meta(db, "seed", seed)
            self.epoch = date.fromisoformat(store.get_meta(db, "epoch", start_date))
            store.put_meta(db, "seed", self.seed)
            store.put_meta(db, "epoch", self.epoch.isoformat())
            store.put_meta(db, "catalog", config["programs"])
            store.put_meta(db, "terms", config["terms"])

    def register(self, agents, *, replace_roster=True):
        with store.connection(self.path) as db:
            ids = {int(a["id"]) for a in agents}
            for row in store.students(db).values() if replace_roster else ():
                present = row["id"] in ids
                if row.get("in_run", True) != present:
                    row["in_run"] = present
                    if not present and row.get("term") is not None:
                        row.update(term=None, schedule=[], partner=None, interrupted=True)
                    store.save(db, row)
            for agent in agents:
                i = int(agent["id"])
                if db.execute("SELECT 1 FROM students WHERE id=?", (i,)).fetchone():
                    continue
                attrs = education_attributes(agent)
                opts = self.cfg.get("students", {}).get(str(i), {})
                family = (agent.get("ext") or {}).get("family", {})
                parents = [
                    m["agent_id"]
                    for m in family.get("members", [])
                    if m.get("role") in ("mother", "father", "parent") and m.get("agent_id")
                ]

                row = dict(
                    id=i,
                    name=str(agent.get("name", "")),
                    district=agent.get("district") or agent.get("residence", ""),
                    program=None,
                    stage=None,
                    cohort=None,
                    status="unassigned",
                    schedule=[],
                    history=[],
                    admissions=[],
                    missing=[],
                    credits={},
                    outcomes=[],
                    mentor=None,
                    **attrs,
                )
                life = agent.get("resident_lifecycle") or {}
                if "birth_day" in life:
                    row["birth_day"] = life["birth_day"]
                row["payer"] = min(parents) if agent.get("family_dependant") and parents else i
                if opts.get("external_school"):
                    row.update(status="external", external_school=opts["external_school"])
                store.save(db, row)

    def record_death(self, resident_id, day):
        with store.connection(self.path) as db:
            rows = store.students(db)
            row = rows.get(resident_id)
            if row is None or row["status"] == "deceased":
                return
            row.update(
                status="deceased",
                in_run=False,
                schedule=[],
                term=None,
                offer=None,
                partner=None,
                mentor=None,
                interrupted=True,
            )
            store.event(db, day, row, "deceased")
            store.save(db, row)

    def advance(self, first, last, *, coarse=False, prepare=False):
        with store.connection(self.path) as db:
            cursor = store.get_meta(db, "day", 0)
            if last <= cursor:
                return
            if cursor and first > cursor + 1:
                raise ValueError("education calendar has an unprocessed gap")
            boundaries = teaching.calendar_boundaries(
                self.cfg["terms"], self.epoch, max(first, cursor + 1), last
            )
            if not boundaries:
                if not prepare:
                    store.put_meta(db, "day", last)
                return
            rows = store.students(db)
            for day, kind, end in boundaries:
                if prepare and kind == "close":
                    continue
                if kind == "open":
                    if store.get_meta(db, "opened") == day:
                        continue
                    store.put_meta(db, "opened", day)
                    store.put_meta(db, "term_end", end)
                if kind == "close":
                    store.put_meta(db, "term_end", None)
                    for row in rows.values():
                        if row["status"] == "offered":
                            key = row["offer"]["program"]
                            row["applications"]["outcomes"][key] = "expired"
                            row.update(status="unassigned", offer=None)
                            store.event(db, day, row, "offer_expired", program=key)
                    teaching.close_term(db, rows, self.cfg, day, self.epoch, coarse=coarse)
                    continue
                admissions.match(db, day, self.cfg["programs"], rows, self.cfg.get("students", {}), self.seed)
                teaching.timetable(db, rows, self.cfg, self.seed, day, end)
                self._invoices(db, rows.values(), day, end)
            for row in rows.values():
                store.save(db, row)
            if not prepare:
                store.put_meta(db, "day", last)

    def _invoices(self, db, rows, batch, end):
        for row in rows:
            if row["status"] != "active" or row["term"] != batch:
                continue
            row["missing"] = teaching.missing(row)
            p = row["plan"]
            opts = self.cfg.get("students", {}).get(str(row["id"]), {})
            if p.get("tuition_cents") or p.get("aid_cents"):
                bill = {
                    "day": batch,
                    "end": end,
                    "student": row["id"],
                    "payer": int(opts.get("payer", row.get("payer", row["id"]))),
                    "school": p["school"],
                    "tuition": p.get("tuition_cents", 0),
                    "aid": p.get("aid_cents", 0) if opts.get("eligible_aid", True) else 0,
                    "overlap": p.get("overlap_cents", 0),
                    "status": "pending",
                }
                db.execute(
                    "INSERT OR IGNORE INTO bills VALUES(?,?,?)",
                    (f"{row['id']}/{batch}", row["id"], store.encode(bill)),
                )

    def change(self, resident_id, action, *, target="", day=None):
        with store.connection(self.path) as db:
            rows = store.students(db)
            row = rows.get(int(resident_id))
            if row is None or not row.get("in_run", True):
                raise ValueError("resident is not in the active run")
            cursor = store.get_meta(db, "day", 0)
            day = cursor if day is None else int(day)
            if day < cursor or day > cursor + 1:
                raise ValueError("change must apply at the current boundary")
            if action == "report" and row["status"] == "active":
                return row
            if action == "apply" and row["status"] in ("withdrawn", "unassigned", "graduated"):
                p = self.cfg["programs"].get(target)
                if (
                    not p
                    or not admissions.eligible(row, p)
                    or (
                        row["history"]
                        and p["stage"] not in admissions.NEXT.get(row["history"][-1]["stage"], ())
                    )
                ):
                    raise ValueError("ineligible application")
                row.update(requested=target, status="unassigned")
            elif action == "report" and row["status"] == "offered":
                key = row["offer"]["program"]
                admissions.enroll(db, row["offer"]["day"], row, key, self.cfg["programs"][key], rows)
                row["applications"]["outcomes"][key] = "accepted"
            elif action == "decline" and row["status"] == "offered":
                key = row["offer"]["program"]
                batch = row["offer"]["day"]
                row["applications"]["outcomes"][key] = "declined"
                row.update(status="withdrawn", offer=None)
                admissions.refill(db, rows, self.cfg, key, batch, day)
            elif action == "pause" and row["status"] == "active":
                row.update(
                    status="paused",
                    term=None,
                    schedule=[],
                    partner=None,
                    interrupted=True,
                    student_status="非在读",
                )
            elif action == "resume" and row["status"] == "paused":
                row.update(status="active", student_status=admissions.STATUS.get(row["stage"], row["stage"]))
            elif action == "transfer" and row["status"] in ("paused", "active"):
                p = self.cfg["programs"].get(target)
                occupied = sum(
                    r["program"] == target and r["status"] in ("active", "paused") for r in rows.values()
                )
                occupied += sum((r.get("offer") or {}).get("program") == target for r in rows.values())
                if (
                    p is None
                    or (p["stage"] != row["stage"] and {p["stage"], row["stage"]} != {"普高", "中职"})
                    or target == row["program"]
                    or not admissions.eligible(row, p)
                    or occupied >= p["capacity"]
                    or ("mentors" in p and not admissions.eligible_mentors(p, rows, target))
                ):
                    raise ValueError("target unavailable")
                old, intake = row["program"], row["cohort"]
                admissions.enroll(db, day, row, target, p, rows, transfer=True)
                if store.get_meta(db, "term_end") and store.get_meta(db, "opened") == intake:
                    admissions.refill(db, rows, self.cfg, old, intake, day)
                row["missing"] = teaching.missing(row)
            elif (
                action == "absence"
                and row["status"] == "active"
                and row.get("term")
                and day <= row["term_end"]
            ):
                if day not in row["absences"]:
                    row["absences"].append(day)
            elif action == "mentor" and row["status"] == "active" and row["plan"].get("mentors"):
                if target and target not in admissions.eligible_mentors(row["plan"], rows, row["program"]):
                    raise ValueError("mentor unavailable")
                row["mentor"] = target or None
            elif action == "signoff" and row["status"] == "active" and row.get("partner"):
                row["practice_signoff"] = row["term"]
            elif action == "review" and row["status"] == "active" and row.get("mentor"):
                pending = [m for m in row["plan"].get("milestones", []) if m not in row["milestones"]]
                if not pending or target != pending[0]:
                    raise ValueError("review must name the next outstanding milestone")
                if target not in row.setdefault("approved_reviews", []):
                    row["approved_reviews"].append(target)
            elif (
                action == "outcome"
                and row["history"]
                and target in ("employed", "unemployed", "further_study", "unknown")
            ):
                row["outcomes"].append({"day": day, "outcome": target, "source": "followup"})
            elif action == "withdraw" and row["status"] in ("active", "paused"):
                key, batch = row["program"], row["cohort"]
                row.update(
                    status="withdrawn",
                    program=None,
                    term=None,
                    schedule=[],
                    mentor=None,
                    partner=None,
                    student_status="非在读",
                )
                if store.get_meta(db, "term_end") and batch == store.get_meta(db, "opened"):
                    admissions.refill(db, rows, self.cfg, key, batch, day)
            else:
                raise ValueError("invalid education transition")
            end = store.get_meta(db, "term_end")
            batch = store.get_meta(db, "opened")
            if end and batch and action in ("report", "decline", "withdraw", "transfer", "resume"):
                teaching.timetable(db, rows, self.cfg, self.seed, batch, end, joining=day)
                self._invoices(db, rows.values(), batch, end)
            store.event(db, day, row, action, target=target)
            for student in rows.values():
                store.save(db, student)
            return row

    def record_conflicts(self, day, conflicts):
        if not conflicts:
            return
        with store.connection(self.path) as db:
            rows = store.students(db)
            for i, keys in conflicts.items():
                row = rows[i]
                for key in keys:
                    days = row.setdefault("missed_slots", {}).setdefault(key, [])
                    if day not in days:
                        days.append(day)
                        store.event(db, day, row, "commitment_conflict", requirement=key)
                store.save(db, row)

    def observe_outcomes(self, agents, day, *, work=None):
        with store.connection(self.path) as db:
            rows = store.students(db)
            for agent in agents:
                row = rows.get(int(agent["id"]))
                if not row or not row["history"]:
                    continue
                if work and work.market and row["status"] == "graduated" and agent["id"] in work.capabilities:
                    postings = work.market.browse(work.capabilities[agent["id"]], sim_day=day, top_k=3)
                    row["job_openings"] = [
                        {"id": job.job_id, "title": job.title, "day": day} for job, _ in postings
                    ]
                    store.save(db, row)
                status = (agent.get("economy") or {}).get("employment_status") or agent.get("employment")
                outcome = {
                    "employed": "employed",
                    "unemployed": "unemployed",
                    "就业": "employed",
                    "失业": "unemployed",
                }.get(str(status))
                if row["status"] == "active":
                    outcome = "further_study"
                if (
                    row["outcomes"]
                    and row["outcomes"][-1].get("source") == "followup"
                    and row["outcomes"][-1]["day"] == day
                ):
                    continue
                if not outcome:
                    continue
                last = row["outcomes"][-1] if row["outcomes"] else {}
                if (
                    last.get("source") == "simulation"
                    and last["outcome"] == outcome
                    and last.get("through", last["day"]) >= day - 1
                ):
                    last["through"] = day
                else:
                    row["outcomes"].append(
                        {"day": day, "through": day, "outcome": outcome, "source": "simulation"}
                    )
                store.save(db, row)
