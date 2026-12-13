"""A threshold public good with conditional pledges and actual work."""

from __future__ import annotations

from gaworld.economy.organization_accounts import pay_public_goods
from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import OrganizationValidationError


def deliver_room(people):
    benefits = []
    for person in people:
        state = person["state"]
        before = state.get("stress", 0.5)
        state["stress"] = max(0, before - 0.05)
        benefits.append({"agent_id": person["id"], "before": before, "after": state["stress"]})
    return benefits


class Collective(Institution):
    name = "collective"
    tables = ("collective",)
    verbs = ("commons", "contribute")
    requires_governance = False

    def current(self, oid):
        return next((r for r in self.store.rows("collective", oid) if r["status"] == "open"), None)

    def decide(self, org, p, command, day):
        oid, n = org["organization_id"], p["agent_id"]
        row = self.current(oid)
        if p["type"] == "commons":
            if row:
                raise OrganizationValidationError("project in progress")
            row = {
                "organization_id": oid,
                "project_id": command["command_id"],
                "status": "open",
                "opened": day,
                "author": n,
                "kind": p["kind"],
                "deadline": day + self.options.get("duration", 3),
                "cost_cents": self.options.get("cost_cents", 500),
                "workers": self.options.get("workers", 1),
                "members": self.members(oid),
                "pledges": [],
                "receipts": [],
                "beneficiaries": [],
            }
        else:
            if (
                not row
                or row["project_id"] != p["project_id"]
                or n not in row["members"]
                or not row["opened"] < day <= row["deadline"]
                or any(a["agent_id"] == n for a in row["pledges"])
            ):
                raise OrganizationValidationError("invalid or duplicate project contribution")
            row["pledges"].append({"agent_id": n, "choice": p["choice"], "day": day})
        row["day"] = day
        return self.save("collective", row["project_id"], row)

    def resolve(self, day):
        open_orgs = {o["organization_id"] for o in self.organizations()}
        for row in self.store.rows("collective"):
            if row["status"] != "open":
                continue
            if row["organization_id"] not in open_orgs:
                row.update(status="cancelled", day=day)
                self.save("collective", row["project_id"], row)
            elif day >= row["deadline"]:
                self.settle(row, day)

    def settle(self, row, day):
        eligible = set(row["members"]) & set(self.members(row["organization_id"]))
        people = {n: self.service.agents[n] for n in sorted(eligible) if n in self.service.agents}
        unable, workers, payers = [], [], []
        for pledge in row["pledges"]:
            n = pledge["agent_id"]
            agent = people.get(n)
            if agent is None:
                unable.append(n)
            elif pledge["choice"] == "labor":
                if agent["state"].get("time_pressure", 0) > 0.9:
                    unable.append(n)
                else:
                    workers.append(n)
            else:
                cash = round((agent.get("economy") or {}).get("accounts", {}).get("checking", 0) * 100)
                if agent.get("family_dependant") or cash <= 0:
                    unable.append(n)
                else:
                    payers.append((agent, cash))
        cost = row["cost_cents"]
        payments = []
        for i, (agent, cash) in enumerate(sorted(payers, key=lambda pair: pair[1])):
            if cost:
                count = len(payers) - i
                value = min(cash, (cost + count - 1) // count)
                payments.append((agent, value))
                cost -= value
        row.update(
            day=day,
            status="failed",
            unable=unable,
            workers_available=workers,
            nonparticipants=sorted(set(row["members"]) - {p["agent_id"] for p in row["pledges"]}),
            funding_gap_cents=cost,
            labor_gap=max(0, row["workers"] - len(workers)),
        )
        if not cost and not row["labor_gap"]:
            try:
                row["receipts"] = pay_public_goods(self.service.context, payments, row["project_id"])
                for n in workers:
                    state = people[n]["state"]
                    state["time_pressure"] = min(1, state.get("time_pressure", 0) + 0.1)
                row.update(
                    status="delivered",
                    beneficiaries=list(people),
                    benefits=deliver_room(people.values()),
                    workers_delivered=workers,
                )
            except Exception as exc:
                self.service._fail_recovery("project settlement interrupted", exc)
        self.save("collective", row["project_id"], row)

    def choices(self, org, number):
        oid = org["organization_id"]
        if any(c["type"] in self.verbs for c in self.pending(number, oid)):
            return
        row = self.current(oid)
        if not row:
            yield f"commons:{oid}:room"
        elif number in row["members"] and not any(p["agent_id"] == number for p in row["pledges"]):
            for choice in ("pay", "labor"):
                yield f"contribute:{oid}:{row['project_id']}:{choice}"

    def describe(self, org, number):
        row = self.current(org["organization_id"])
        if row:
            return (
                f"{org['name']}想建休息室，到第{row['deadline']}天需{row['workers']}份劳动和{row['cost_cents']}分。"
                "可选择劳动或承诺分摊费用，单人最多负担全款。未凑齐不扣款。"
            )
        delivered = [
            r
            for r in self.store.rows("collective", org["organization_id"])
            if number in r["beneficiaries"] and r["day"] == self.service.day
        ]
        return "休息室建成，你也可以使用。" if delivered else ""
