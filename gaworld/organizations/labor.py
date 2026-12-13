"""Voluntary employee representation, bargaining and contract ratification."""

from __future__ import annotations

from gaworld.economy import finance
from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import MAX_CENTS, OrganizationValidationError


class Labor(Institution):
    name = "labor"
    tables = ("bargains", "unions")
    verbs = ("union", "demand", "negotiate", "ratify")
    requires_governance = False

    def workers(self, org):
        return sorted(
            m["agent_id"]
            for m in self.store.rows("members", org["organization_id"])
            if m.get("job_id") and m["left_day"] is None and m["agent_id"] != org["leader_id"]
        )

    def union(self, org):
        row = self.store.get("unions", org["organization_id"]) or {"members": []}
        return sorted(set(row["members"]) & set(self.workers(org)))

    def current(self, oid):
        return next(
            (r for r in self.store.rows("bargains", oid) if r["status"] in ("proposed", "ratifying")), None
        )

    def decide(self, org, p, command, day):
        oid, n, verb = org["organization_id"], p["agent_id"], p["type"]
        if org["kind"] != "company":
            raise OrganizationValidationError("requires a company")
        members = self.union(org)
        if verb == "union":
            if n not in self.workers(org) or (n in members) == (p["choice"] == "join"):
                raise OrganizationValidationError("ineligible or duplicate union choice")
            if n in members:
                members.remove(n)
            else:
                members.append(n)
            return self.save("unions", oid, {"organization_id": oid, "day": day, "members": sorted(members)})
        row = self.current(oid)
        if verb == "demand":
            if row or n not in members or len(members) < 2 or p["raise_percent"] > 100:
                raise OrganizationValidationError("requires at least two employees and no open demand")
            if any(i not in self.service.agents for i in members):
                raise OrganizationValidationError("employee not present")
            base = {
                str(i): round(self.service.agents[i]["economy"]["gross_monthly_salary"] * 100)
                for i in members
            }
            row = {
                "organization_id": oid,
                "bargain_id": command["command_id"],
                "electorate": members,
                "base": base,
                "opened": day,
                "leader": org["leader_id"],
                "requested_percent": p["raise_percent"],
                "votes": {},
                "status": "proposed",
                "deadline": day + self.options.get("days", 3),
            }
        elif not row or row["bargain_id"] != p["bargain_id"] or day > row["deadline"]:
            raise OrganizationValidationError("no current bargaining round")
        elif verb == "negotiate":
            if row["status"] != "proposed" or n != org["leader_id"] or day <= row["opened"]:
                raise OrganizationValidationError("only the current employer can answer")
            if p["choice"] == "reject":
                row.update(status="rejected")
            else:
                percent = row["requested_percent"]
                if p["choice"] == "counter":
                    percent = max(1, percent // 2)
                row.update(
                    status="ratifying",
                    percent=percent,
                    offer_day=day,
                    deadline=day + self.options.get("days", 3),
                )
        else:
            if (
                row["status"] != "ratifying"
                or n not in row["electorate"]
                or str(n) in row["votes"]
                or row["offer_day"] >= day
            ):
                raise OrganizationValidationError("invalid ratification")
            row["votes"][str(n)] = p["choice"]
        row["day"] = day
        return self.save("bargains", row["bargain_id"], row)

    def resolve(self, day):
        if not self.enabled and not self.store.rows("bargains"):
            return
        for org in self.store.list_organizations():
            oid = org["organization_id"]
            union = self.store.get("unions", oid)
            if union and union["members"] != self.union(org):
                self.save("unions", oid, dict(union, day=day, members=self.union(org)))
            row = self.current(oid)
            if not row:
                continue
            people = self.service.agents
            if (
                not self.enabled
                or org["status"] != "open"
                or row["leader"] != org["leader_id"]
                or row["electorate"] != self.union(org)
                or any(
                    n not in people
                    or round(people[n]["economy"]["gross_monthly_salary"] * 100) != row["base"][str(n)]
                    for n in row["electorate"]
                )
            ):
                row["status"] = "invalidated"
            elif row["status"] == "ratifying" and list(row["votes"].values()).count("yes") * 2 > len(
                row["electorate"]
            ):
                salaries = {n: (old * (100 + row["percent"]) + 50) // 100 for n, old in row["base"].items()}
                if max(salaries.values()) > MAX_CENTS:
                    row["status"] = "invalidated"
                else:
                    for n, salary in salaries.items():
                        finance.set_contract_salary(people[int(n)], salary, self.service.config)
                        member = self.store.get("members", f"{oid}:{n}")
                        member.update(contract_salary_cents=salary, bargain_id=row["bargain_id"])
                        self.store.put("members", member["membership_id"], member)
                    row.update(status="executed", executed_day=day, salaries=salaries)
            elif day >= row["deadline"] or len(row["votes"]) == len(row["electorate"]):
                row["status"] = "failed"
            else:
                continue
            row["day"] = day
            self.save("bargains", row["bargain_id"], row)

    def choices(self, org, number):
        if org["kind"] != "company":
            return
        oid = org["organization_id"]
        if any(p["type"] in self.verbs for p in self.pending(number, oid)):
            return
        members = self.union(org)
        if number in self.workers(org):
            choice = "leave" if number in members else "join"
            yield f"union:{oid}:{choice}"
        row = self.current(oid)
        if not row:
            if number in members and len(members) >= 2:
                for percent in (5, 10):
                    yield f"demand:{oid}:{percent}"
        elif row["status"] == "proposed" and number == org["leader_id"]:
            for choice in ("accept", "reject", "counter"):
                yield f"negotiate:{oid}:{row['bargain_id']}:{choice}"
        elif row["status"] == "ratifying" and number in row["electorate"] and str(number) not in row["votes"]:
            for choice in ("yes", "no"):
                yield f"ratify:{oid}:{row['bargain_id']}:{choice}"

    def describe(self, org, number):
        if org["kind"] != "company" or number not in [org["leader_id"], *self.workers(org)]:
            return ""
        row = self.current(org["organization_id"])
        count = len(self.union(org))
        info = f"{org['name']}工会有{count}人，参加自愿。"
        if row:
            info += f"协商涨薪{row.get('percent', row['requested_percent'])}%，截止第{row['deadline']}天，会员过半赞成才生效。"
        return info
