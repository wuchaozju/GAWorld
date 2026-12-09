"""Fixed-cohort, receipt-based municipal wage-claim experiment (fictional rules)."""

from __future__ import annotations

import json
import random
from collections import deque
from pathlib import Path
from statistics import mean

from gaworld.economy.organization_accounts import get_organization_receipt
from gaworld.kernel import Plugin
from gaworld.kernel.context import build_kernel
from gaworld.organizations.service import OrganizationService
from gaworld.sim.period import DayBoundary, emit_day_end
from gaworld.worlds.paths import atomic_write_json

FILENAME = "wage_relief.json"
DAYS = 14
CAPACITY = 2
# Cash reaches payroll at the end of these days, as a share of original debt.
FUNDING = {3: 25, 7: 20, 12: 20}
FIRM = "wage-study"


def cohort(roster, seed):
    rows = []
    for person in sorted(roster, key=lambda p: p["id"]):
        rng = random.Random(f"wage-relief:{seed}:{person['id']}")
        rows.append(
            {
                **person,
                "due_cents": 100 * rng.randint(600, 1600),
                "read_day": rng.randint(1, 3),
                "available_after": rng.randint(0, 3),
                "directory_search_days": rng.randint(0, 17),
                "willing": rng.random() < 0.88,
                "priority": rng.random(),
            }
        )
    return rows


def open_payroll(directory, roster, seed):
    people = [
        {
            "id": r["id"],
            "name": r["name"],
            "age": 30,
            "employment": "unemployed",
            "economy": {"accounts": {"checking": 0, "savings": 0}, "income_skill": 0.5},
        }
        for r in roster
    ]
    cfg = {
        "stateful": False,
        "memory_dir": str(directory / "memory"),
        "log_dir": str(directory / "logs"),
        "organizations": {"enabled": True, "seed": seed, "output_dir": str(directory / "organizations")},
    }
    runtime = {
        "enabled": True,
        "sectors": {"firms": sum(r["due_cents"] for r in roster) / 100, "government": 0},
    }
    context = {"config": cfg, "agents": people, "extension_state": {"economy_module": runtime}}
    service = OrganizationService(cfg, people, context)
    try:
        service.start(1)
        enqueue = service.store.enqueue
        enqueue(
            {
                "type": "create",
                "organization_id": FIRM,
                "name": "实验雇主",
                "kind": "company",
                "leader_id": people[0]["id"],
                "initial_balance_cents": roster[0]["due_cents"] // 2,
            }
        )
        enqueue(
            {
                "type": "publish_job",
                "organization_id": FIRM,
                "job_id": "worker",
                "occupation": "职员",
                "vacancies": len(people),
                "monthly_salary_cents": 500000,
            }
        )
        for p in people:
            enqueue({"type": "apply_job", "organization_id": FIRM, "job_id": "worker", "agent_id": p["id"]})
        service.process_day(1)
        for person, r in zip(people, roster, strict=True):
            if (
                service.pay_wage(person, r["due_cents"] / 100, {"day": 1, "time_str": "09:00"}, "work")
                is None
            ):
                raise RuntimeError("工资义务未登记")
    except BaseException:
        service.close()
        raise
    return service


def event(row, day, kind, **details):
    row["events"].append({"day": day, "kind": kind, **details})


class WageReliefPlugin(Plugin):
    id = "wage_relief"

    def __init__(self, service, frozen, direct, accepted_first=False):
        self.service = service
        self.direct = direct
        self.accepted_first = accepted_first
        self.queue = deque()
        self.daily = []
        self.rows = {}
        originals = {
            t["agent_id"]: t for t in service.store.rows("transactions", FIRM) if t["purpose"] == "wage"
        }
        for r in frozen:
            tx = originals[r["id"]]
            initial = tx["arrears_remaining_cents"]
            if initial <= 0:
                raise ValueError("固定入组名册须在分组前已有欠薪")
            notice = {
                "due_cents": tx["requested_cents"],
                "paid_cents": tx["paid_cents"],
                "arrears_cents": initial,
                "directory": True,
                "direct_link": direct,
            }
            self.rows[r["id"]] = {
                **r,
                "notice": notice,
                "obligation": tx["transaction_id"],
                "original_cents": initial,
                "recovered_cents": 0,
                "submitted": None,
                "accepted": None,
                "first_credit": None,
                "fully_paid": None,
                "channel": None,
                "events": [],
            }
        self.original = sum(r["original_cents"] for r in self.rows.values())
        self.receipts = set()

    def setup(self, ctx):
        ctx.bus.on("on_day_end", self.step, critical=True)

    def step(self, hook):
        day = hook["day"]
        arrivals = []
        for r in self.rows.values():
            if day == r["read_day"]:
                event(r, day, "notice")
            if r["fully_paid"] or r["submitted"] or not r["willing"]:
                continue
            available = r["read_day"] + r["available_after"]
            directory_ready = day >= available + r["directory_search_days"]
            link_ready = r["notice"]["direct_link"] and day >= available
            if directory_ready or link_ready:
                r["submitted"] = day
                r["channel"] = "notice_link" if link_ready else "directory"
                event(r, day, "submitted", channel=r["channel"])
                arrivals.append((r["priority"], r["id"]))
        self.queue.extend(aid for _, aid in sorted(arrivals))
        handled = 0
        while self.queue and handled < CAPACITY:
            r = self.rows[self.queue.popleft()]
            debt = self.service.store.get("transactions", r["obligation"])
            r["accepted"] = day
            event(r, day, "verified", remaining_cents=debt["arrears_remaining_cents"])
            handled += 1
        if day in FUNDING:
            self.service.store.enqueue(
                {"type": "fund", "organization_id": FIRM, "amount_cents": self.original * FUNDING[day] // 100}
            )
        if day > 1:
            priority = {r["obligation"] for r in self.rows.values() if r["accepted"] is not None}
            self.service.process_day(day, priority_wage_obligations=priority if self.accepted_first else ())
        for tx in self.service.store.rows("transactions", FIRM):
            origin = tx.get("original_transaction_id")
            tid = tx["transaction_id"]
            if not origin or tid in self.receipts:
                continue
            r = self.rows[tx["agent_id"]]
            receipt = get_organization_receipt(self.service.context, self.service.agents[r["id"]], tid)
            if (
                origin != r["obligation"]
                or not receipt
                or not receipt["is_arrears"]
                or tx["paid_cents"] != receipt["credited_cents"]
            ):
                raise RuntimeError("补发与原工资义务或居民到账回执不一致")
            self.receipts.add(tid)
            paid = receipt["credited_cents"]
            if paid:
                r["first_credit"] = r["first_credit"] or day
                r["recovered_cents"] += paid
                event(r, day, "credited", cents=paid, receipt_id=tid)
                if r["recovered_cents"] == r["original_cents"]:
                    r["fully_paid"] = day
        self.daily.append(
            {"day": day, "submitted": len(arrivals), "accepted": handled, "pending": len(self.queue)}
        )

    def result(self, days):
        rows = list(self.rows.values())
        for r in rows:
            balance = self.service.agents[r["id"]]["economy"]["accounts"]["checking"]
            debt = self.service.store.get("transactions", r["obligation"])
            r["remaining_cents"] = debt["arrears_remaining_cents"]
            if (
                round(balance * 100) != r["notice"]["paid_cents"] + r["recovered_cents"]
                or r["remaining_cents"] + r["recovered_cents"] != r["original_cents"]
            ):
                raise RuntimeError("工资余额与实收本金不一致")

        def elapsed(field, start=None):
            values = [r[field] - (r[start] if start else 1) for r in rows if r[field] is not None]
            return mean(values) if values else None

        submitted = sum(r["submitted"] is not None for r in rows)
        recovered = sum(r["recovered_cents"] for r in rows)
        return {
            "days": days,
            "direct_link": self.direct,
            "accepted_first": self.accepted_first,
            "residents": rows,
            "queue": self.daily,
            "metrics": {
                "cohort": len(rows),
                "submitted": submitted,
                "application_pct": 100 * submitted / len(rows),
                "original_cents": self.original,
                "recovered_cents": recovered,
                "remaining_cents": self.original - recovered,
                "accepted": submitted - len(self.queue),
                "pending": len(self.queue),
                "wait_to_apply": elapsed("submitted"),
                "queue_wait": elapsed("accepted", "submitted"),
                "wait_to_credit": elapsed("first_credit"),
                "wait_to_full": elapsed("fully_paid"),
                "no_credit": sum(r["first_credit"] is None for r in rows),
                "not_fully_paid": sum(r["fully_paid"] is None for r in rows),
            },
        }


def run(roster_path, directory, seed, days, direct, accepted_first=False):
    frozen = cohort(json.loads(Path(roster_path).read_text(encoding="utf-8")), seed)
    service = open_payroll(directory, frozen, seed)
    try:
        kernel = build_kernel({}, load_entry_points=False)
        plugin = WageReliefPlugin(service, frozen, direct, accepted_first)
        plugin.setup(kernel)
        for day in range(1, days + 1):
            print(f"===== Day {day}", flush=True)
            emit_day_end(kernel.bus, DayBoundary.intra_day(day, ()))
        result = plugin.result(days)
        result.update(seed=seed, frozen=frozen, capacity=CAPACITY, funding=FUNDING)
        atomic_write_json(str(directory / "records" / FILENAME), result)
    finally:
        service.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roster", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("seed", type=int)
    parser.add_argument("days", type=int)
    parser.add_argument("--direct", action="store_true")
    parser.add_argument("--accepted-first", action="store_true")
    args = parser.parse_args()
    run(args.roster, args.directory, args.seed, args.days, args.direct, args.accepted_first)
