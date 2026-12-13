"""Several municipal labour markets inside a single world and its account boundary."""

from __future__ import annotations

from gaworld.economy.organization_accounts import government_allowance
from gaworld.organizations.institutions import Institution
from gaworld.organizations.mobility import assets
from gaworld.organizations.schemas import OrganizationValidationError


class Migration(Institution):
    name = "migration"
    tables = ("cities", "residences", "moves")
    verbs = ("relocate", "move_company", "city_policy")
    requires_governance = False

    def initialize(self, day):
        if not self.enabled:
            return
        cities = self.options.get("cities", ["east", "west"])
        existing = [r["city"] for r in self.store.rows("cities")]
        if existing and set(existing) != set(cities):
            raise ValueError("migration city set changed within a generation")
        for city in cities:
            if city not in existing:
                self.store.put(
                    "cities",
                    city,
                    {
                        "city": city,
                        "resident_cents": 0,
                        "company_cents": 0,
                        "capacity": 1000000,
                        "version": 1,
                        "day": day,
                    },
                )
        for n in self.service.agents:
            if not self.store.get("residences", n):
                self.store.put("residences", n, {"agent_id": n, "city": cities[0], "day": day})
        for org in self.store.list_organizations():
            self.place(org)

    def place(self, org):
        if self.enabled and org["kind"] == "company" and "city" not in org:
            org["city"] = self.city(org["leader_id"])
            self.store.put("organizations", org["organization_id"], org)

    def city(self, n):
        return (self.store.get("residences", n) or {}).get("city", self.options.get("cities", ["east"])[0])

    def local(self, n, org):
        return not self.enabled or self.city(n) == org.get("city")

    def apply(self, command, day):
        if not self.enabled or command.get("target_generation_id") not in (None, self.service.generation_id):
            raise OrganizationValidationError("migration disabled or generation changed")
        p = command["payload"]
        oid, key = p["organization_id"], command["command_id"]
        if p["type"] == "city_policy":
            city = self.store.get("cities", oid)
            if not city or (command.get("actor") or {}).get("source") == "resident":
                raise OrganizationValidationError("unknown municipality or unauthorized policy")
            city.update(
                organization_id=oid,
                day=day,
                version=city["version"] + 1,
                capacity=p["capacity"],
                resident_cents=p["resident_cents"],
                company_cents=p["company_cents"],
            )
            return self.save("cities", oid, city)
        person = self.service._person(p["agent_id"])
        company = p["type"] == "move_company"
        org = self.service._organization(oid, kind="company", open_only=True) if company else None
        origin = org["city"] if org else self.city(person["id"])
        target = p["destination"]
        policy = self.store.get("cities", target)
        if (
            not policy
            or target == origin
            or (org and person["id"] != org["leader_id"])
            or (not company and origin != oid)
        ):
            raise OrganizationValidationError("invalid destination, authority or stale origin")
        if not company and sum(self.city(i) == target for i in self.service.agents) >= policy["capacity"]:
            raise OrganizationValidationError("municipality at capacity")
        subject = f"company:{oid}" if company else f"person:{person['id']}"
        amount = policy["company_cents" if company else "resident_cents"]
        if any(r["subject"] == subject and r["destination"] == target for r in self.store.rows("moves")):
            amount = 0
        if not company and assets(person) is None:
            amount = 0
        row = {
            "move_id": key,
            "day": day,
            "origin": origin,
            "destination": target,
            "policy_version": policy["version"],
            "subject": subject,
            "assets_before_cents": org["balance_cents"] if org else assets(person),
            "organization_id": oid,
            "agent_id": person["id"],
            "allowance_cents": amount,
        }
        tid = "move:" + key
        with self.store.atomic():
            if org:
                if amount:
                    row["receipt"] = self.service._fund(org, amount, "government", tid, day)
                    org = self.service._organization(oid)
                org.update(city=target, state_version=org["state_version"] + 1)
                self.store.put("organizations", oid, org)
            else:
                if amount:
                    row["receipt"] = government_allowance(self.service.context, person, amount, tid)
                self.store.put(
                    "residences", person["id"], {"agent_id": person["id"], "city": target, "day": day}
                )
            row["assets_after_cents"] = org["balance_cents"] if org else assets(person)
            return self.save("moves", key, row)

    def resolve(self, day):
        if not self.enabled:
            return
        for n, agent in self.service.agents.items():
            agent.setdefault("ext", {}).setdefault("organizations", {})["city"] = self.city(n)

    def candidates(self, number):
        if not self.enabled:
            return []
        cities = [r["city"] for r in self.store.rows("cities")]
        choices = []
        origin = self.city(number)
        if not any(p["type"] == "relocate" for p in self.pending(number, origin)):
            choices.extend(f"org:relocate:{origin}:{c}" for c in cities if c != origin)
        for org in self.organizations(number):
            oid = org["organization_id"]
            if (
                org["kind"] == "company"
                and org["leader_id"] == number
                and not any(p["type"] == "move_company" for p in self.pending(number, oid))
            ):
                choices.extend(f"org:move_company:{oid}:{c}" for c in cities if c != org["city"])
        return choices

    def perception(self, number):
        if not self.enabled:
            return ""
        return f"你的常住城市为{self.city(number)}。" + "".join(
            f"{r['city']}首次迁入补助个人{r['resident_cents']}分，企业{r['company_cents']}分，人口上限{r['capacity']}。"
            for r in self.store.rows("cities")
        )

    def export(self, day):
        data = super().export(day)
        firms = [o for o in self.store.list_organizations() if o["kind"] == "company"]
        for city in data["cities"]:
            name = city["city"]
            agents = [a for n, a in self.service.agents.items() if self.city(n) == name]
            city.update(
                population=len(agents),
                personal_assets_cents=sum(assets(a) or 0 for a in agents),
                company_balance_cents=sum(o["balance_cents"] for o in firms if o["city"] == name),
            )
        return data
