"""Parent-child asset transitions from longitudinal family and account records."""

from __future__ import annotations

from bisect import bisect_left, bisect_right

from gaworld.economy.organization_accounts import bequeath_cash


def assets(agent):
    accounts = (agent.get("economy") or {}).get("accounts")
    if not accounts or agent.get("family_dependant"):
        return None
    return sum(round(accounts.get(k, 0) * 100) for k in ("checking", "savings", "investment", "housing_fund"))


def quintile(values, value):
    return min(4, 5 * (bisect_left(values, value) + bisect_right(values, value)) // (2 * len(values)))


class Mobility:
    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.options = service.options.get("mobility", {})
        self.enabled = self.options.get("enabled", False)

    def observe(self, day):
        if not self.enabled:
            return
        agents = self.service.agents
        with self.store.atomic():
            for n, person in agents.items():
                family = (person.get("ext") or {}).get("family") or {}
                for peer in family.get("members", []):
                    other = peer.get("agent_id")
                    if peer.get("kind") != "agent" or type(other) is not int or other == n:
                        continue
                    role = peer.get("role")
                    if role == "child":
                        parent, child = n, other
                    elif role in ("father", "mother", "parent"):
                        parent, child = other, n
                    else:
                        continue
                    key = f"{parent}:{child}"
                    if not self.store.get("lineage", key):
                        self.store.put("lineage", key, {"parent": parent, "child": child, "day": day})
                old = self.store.get("cohort", n) or {}
                amount = assets(person)
                if amount is not None and "baseline_cents" not in old:
                    old.update(baseline_cents=amount, baseline_day=day)
                old.update(
                    agent_id=n,
                    age=person.get("age"),
                    education=person.get("education"),
                    employment=person.get("employment"),
                    assets_cents=amount,
                    observed_day=day,
                    employed_contacts=sorted(
                        {
                            i
                            for i in person.get("social_neighbors", [])
                            if i in agents and agents[i].get("employment") == "employed"
                        }
                    ),
                )
                self.store.put("cohort", n, old)

    def death(self, parent, day):
        if not self.enabled:
            return
        n = parent["id"]
        if self.store.get("bequests", n):
            return
        self.observe(day)
        row = self.store.get("cohort", n)
        if not row:
            return
        row["death_day"] = day
        self.store.put("cohort", n, row)
        if not self.options.get("bequests"):
            return
        agents = self.service.agents
        heirs = [
            agents[r["child"]]
            for r in self.store.rows("lineage")
            if r["parent"] == n
            and r["child"] in agents
            and not agents[r["child"]].get("resident_lifecycle", {}).get("death_day")
        ]
        receipt = bequeath_cash(self.service.context, parent, heirs, day)
        self.store.put("bequests", n, receipt)
        self.service._event("bequest", receipt)

    def export(self, day):
        people = {r["agent_id"]: r for r in self.store.rows("cohort")}
        relations = self.store.rows("lineage")
        receipts = self.store.rows("bequests")
        received = {
            (r["parent_id"], t["child_id"]): t["amount_cents"] for r in receipts for t in r["transfers"]
        }
        pairs = []
        missing = set()
        censored = set()
        for link in relations:
            a, b = link["parent"], link["child"]
            if a not in people:
                missing.add(a)
                continue
            if b not in people:
                censored.add(b)
                continue
            origin, destination = people[a], people[b]
            eligible = (
                (destination.get("age") or 0) >= 18
                and b in self.service.agents
                and destination["assets_cents"] is not None
            )
            if not eligible:
                censored.add(b)
            pairs.append(
                {
                    "parent_id": a,
                    "child_id": b,
                    "linked_day": link["day"],
                    "parent_assets_cents": origin.get("baseline_cents"),
                    "parent_baseline_day": origin.get("baseline_day"),
                    "parent_education": origin["education"],
                    "child_education": destination["education"],
                    "child_assets_cents": destination["assets_cents"],
                    "child_employment": destination["employment"],
                    "parent_employment": origin["employment"],
                    "parent_death_day": origin.get("death_day"),
                    "shared_employed_contacts": sorted(
                        set(origin["employed_contacts"]) & set(destination["employed_contacts"])
                    ),
                    "received_cents": received.get((a, b), 0),
                    "eligible": eligible and "baseline_cents" in origin,
                }
            )
        eligible = [p for p in pairs if p["eligible"]]
        parents = sorted({p["parent_id"]: p["parent_assets_cents"] for p in eligible}.values())
        children = sorted({p["child_id"]: p["child_assets_cents"] for p in eligible}.values())
        matrix = [[0] * 5 for _ in range(5)]
        for pair in eligible:
            i = quintile(parents, pair["parent_assets_cents"])
            j = quintile(children, pair["child_assets_cents"])
            pair.update(parent_quintile=i + 1, child_quintile=j + 1)
            matrix[i][j] += 1
        return {
            "day": day,
            "generation_id": self.service.generation_id,
            "pairs": pairs,
            "bequests": receipts,
            "asset_matrix": matrix,
            "linked_children": len({p["child_id"] for p in pairs}),
            "missing_parent_ids": sorted(missing),
            "censored_child_ids": sorted(censored),
            "no_parent_link": sorted(set(people) - {r["child"] for r in relations}),
            "unit": "observed parent-child pairs, parent first seen vs child current, midrank quintiles",
        }
