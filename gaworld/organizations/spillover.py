"""Randomize district saturation, then individual offers, before any payment."""

from __future__ import annotations

import random
import re
from collections import defaultdict

from gaworld.economy.organization_accounts import government_allowance
from gaworld.organizations.mobility import assets


def district(person):
    label = person.get("district") or person.get("residence") or ""
    return re.split(r"[·・ ，,]", str(label).strip())[0] or None


class Spillover:
    def __init__(self, service):
        self.service = service
        self.options = service.options.get("spillover", {})
        self.enabled = self.options.get("enabled", False)
        self.store = service.store

    def assign(self, day):
        if not self.enabled or self.store.rows("spillover"):
            return
        people = self.service.agents
        rows = {}
        clusters = defaultdict(list)
        homes = defaultdict(list)
        for n, a in sorted(people.items()):
            home = (a.get("ext") or {}).get("family", {}).get("household_id")
            if home is not None:
                homes[home].append(n)
            area = district(a)
            if area:
                clusters[area].append(n)
            rows[n] = {
                "agent_id": n,
                "day": day,
                "home": home,
                "district": area,
                "assigned": False,
                "received_cents": 0,
                "friends": sorted(set(a.get("social_neighbors", [])) & (people.keys() - {n})),
                "baseline_cents": assets(a),
                "coverage": None,
                "seed": self.options.get("seed", 42),
            }
        rng = random.Random(self.options.get("seed", 42))
        areas = sorted(clusters, key=lambda k: (len(clusters[k]), k))
        # Pair neighbouring cluster sizes, randomize the high arm in each pair.
        for i in range(0, len(areas) - 1, 2):
            pair = areas[i : i + 2]
            rng.shuffle(pair)
            for area, fraction in zip(pair, (0, 0.5), strict=True):
                ids = clusters[area]
                chosen = set(rng.sample(ids, len(ids) // 2 if fraction else 0))
                for n in ids:
                    rows[n].update(pair=i // 2, coverage=fraction, assigned=n in chosen)
        with self.store.atomic():
            for n, row in rows.items():
                row["family"] = [m for m in homes[row["home"]] if m != n]
                self.store.put("spillover", n, row)
        for n, row in rows.items():
            if row["assigned"] and row["baseline_cents"] is not None:
                receipt = government_allowance(
                    self.service.context,
                    people[n],
                    self.options.get("amount_cents", 1000),
                    f"spillover:{n}",
                    purpose="spillover",
                )
                row.update(receipt=receipt, received_cents=receipt["paid_cents"])
                self.store.put("spillover", n, row)
                self.service._event("spillover", row)

    def export(self, day):
        agents = self.service.agents
        rows = self.store.rows("spillover")
        for row in rows:
            row["outcome_cents"] = assets(agents[row["agent_id"]]) if row["agent_id"] in agents else None
        return {"generation_id": self.service.generation_id, "day": day, "rows": rows}
