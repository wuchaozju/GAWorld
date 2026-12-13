"""A funded participatory budget: proposals, deliberation, vote, delivery."""

from __future__ import annotations

from gaworld.organizations.collective import deliver_room
from gaworld.organizations.delivery import pay_supplier, release_reserve
from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import OrganizationValidationError


class Budget(Institution):
    name = "budget"
    tables = ("budgets", "projects")
    verbs = ("project", "discuss", "allocate")

    def decide(self, org, p, command, day):
        oid, n, verb = org["organization_id"], p["agent_id"], p["type"]
        cycle = self.store.get("budgets", oid)
        if not cycle or cycle["phase"] != verb or n not in cycle["electorate"] or day != cycle["deadline"]:
            raise OrganizationValidationError("not eligible at this budget stage")
        if verb == "project":
            if p["cost_cents"] > cycle["reserved"] or any(
                r["author"] == n for r in self.store.rows("projects", oid)
            ):
                raise OrganizationValidationError("unfundable or duplicate project")
            row = {
                "organization_id": oid,
                "project_id": command["command_id"],
                "author": n,
                "kind": p["kind"],
                "cost_cents": p["cost_cents"],
                "status": "proposed",
                "paid_cents": 0,
                "comments": [],
                "votes": [],
                "benefits": [],
                "sequence": len(self.store.rows("projects", oid)) + 1,
            }
        else:
            row = self.store.get("projects", p["project_id"])
            if not row or row["organization_id"] != oid or row["status"] != "proposed":
                raise OrganizationValidationError("invalid budget project")
            if verb == "discuss":
                if any(c["agent_id"] == n for c in row["comments"]):
                    raise OrganizationValidationError("one response per project")
                row["comments"].append({"agent_id": n, "choice": p["choice"], "reason": p.get("reason", "")})
            else:
                if any(n in r["votes"] for r in self.store.rows("projects", oid)):
                    raise OrganizationValidationError("one project vote per member")
                row["votes"].append(n)
        row["day"] = day
        return self.save("projects", row["project_id"], row)

    def resolve(self, day):
        if not self.enabled and not self.store.rows("budgets"):
            return
        active = {o["organization_id"] for o in self.organizations() if o["kind"] == "community"}
        for org in self.store.list_organizations():
            oid = org["organization_id"]
            cycle = self.store.get("budgets", oid)
            if not cycle and oid in active:
                amount = min(
                    self.options.get("budget_cents", 10000), org["balance_cents"] - org["committed_cents"]
                )
                if amount <= 0:
                    continue
                org["committed_cents"] += amount
                self.store.put("organizations", oid, org)
                self.save(
                    "budgets",
                    oid,
                    {
                        "organization_id": oid,
                        "day": day,
                        "phase": "project",
                        "deadline": day + 1,
                        "electorate": self.members(oid),
                        "reserved": amount,
                        "initial_cents": amount,
                    },
                )
            elif cycle and cycle["phase"] not in ("completed", "cancelled"):
                with self.store.atomic():
                    self.settle(cycle, day, oid in active)

    def settle(self, cycle, day, active):
        oid = cycle["organization_id"]
        projects = self.store.rows("projects", oid)
        phase = cycle["phase"]
        if not active or day != cycle["deadline"]:
            release_reserve(self.service, oid, cycle["reserved"])
            cycle.update(phase="cancelled", reserved=0)
            for p in projects:
                p.update(day=day, status="cancelled")
                self.save("projects", p["project_id"], p)
        elif phase == "allocate":
            remaining = cycle["reserved"]
            for p in sorted(projects, key=lambda p: (-len(p["votes"]), p["sequence"])):
                if p["votes"] and p["cost_cents"] <= remaining:
                    remaining -= p["cost_cents"]
                    p["status"] = "selected"
                else:
                    p["status"] = "unfunded"
                p["day"] = day
                self.save("projects", p["project_id"], p)
            release_reserve(self.service, oid, remaining)
            cycle.update(
                phase="delivery", unallocated_cents=remaining, reserved=cycle["reserved"] - remaining
            )
        elif phase == "delivery":
            people = [self.service.agents[n] for n in self.members(oid) if n in self.service.agents]
            for p in projects:
                if p["status"] != "selected":
                    continue
                tid = "budget:" + p["project_id"]
                cost = p["cost_cents"]
                org = release_reserve(self.service, oid, cost)
                if not people:
                    p.update(status="undelivered", day=day)
                else:
                    pay_supplier(self.service, org, cost, tid, day, purpose="public_project", sector="firms")
                    if p["kind"] == "room":
                        p["benefits"] = deliver_room(people)
                    else:
                        for person in people:
                            state = person["state"]
                            before = state.get("time_pressure", 0.5)
                            state["time_pressure"] = max(0, before - 0.05)
                            p["benefits"].append(
                                {"agent_id": person["id"], "before": before, "after": state["time_pressure"]}
                            )
                    p.update(day=day, transaction_id=tid, paid_cents=cost, status="delivered")
                self.save("projects", p["project_id"], p)
            cycle.update(phase="completed", reserved=0)
        else:
            cycle["phase"] = "discuss" if phase == "project" else "allocate"
        cycle.update(day=day, deadline=day + 1)
        self.save("budgets", oid, cycle)

    def choices(self, org, number):
        oid = org["organization_id"]
        cycle = self.store.get("budgets", oid)
        if (
            not cycle
            or number not in cycle["electorate"]
            or any(p["type"] in self.verbs for p in self.pending(number, oid))
        ):
            return
        rows = self.store.rows("projects", oid)
        if cycle["phase"] == "project":
            for kind in ("room", "care"):
                yield f"project:{oid}:{kind}:{max(1, cycle['reserved'] * 3 // 4)}"
        for row in rows:
            if cycle["phase"] == "discuss" and not any(c["agent_id"] == number for c in row["comments"]):
                for choice in ("support", "oppose"):
                    yield f"discuss:{oid}:{row['project_id']}:{choice}"
            if cycle["phase"] == "allocate" and not any(number in r["votes"] for r in rows):
                yield f"allocate:{oid}:{row['project_id']}"

    def describe(self, org, number):
        oid = org["organization_id"]
        cycle = self.store.get("budgets", oid)
        if not cycle:
            return ""
        lines = [f"{org['name']}参与式预算{cycle['initial_cents']}分，每人可投一个项目。"]
        for p in self.store.rows("projects", oid):
            name = "休息室" if p["kind"] == "room" else "互助照护"
            lines.append(f"{name}项目{p['project_id']}拟花{p['cost_cents']}分，状态{p['status']}。")
            for c in p["comments"]:
                lines.append(("支持" if c["choice"] == "support" else "反对") + "，" + c["reason"])
        return "".join(lines)
