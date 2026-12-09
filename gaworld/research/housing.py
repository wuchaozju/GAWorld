"""Paired, one-month lease renewal experiment on GAWorld's bundled city map."""

from __future__ import annotations

import random
from collections import Counter
from copy import deepcopy
from pathlib import Path

from gaworld.family.schema import Household
from gaworld.kernel import Plugin
from gaworld.kernel.context import build_kernel
from gaworld.sim.period import DayBoundary, emit_day_start
from gaworld.world.city_map import load_city_map, node_by_name, travel_plan

CENTER = "Central Block"
WEST = "West Block"
MAP = Path(__file__).resolve().parents[2] / "data" / "citymap.md"
INCOME_LIMIT = 9000
WORK_DAYS = 22
CARE_DAYS = 20
TIME_COST = 0.6  # CNY per person-minute; a decision weight, never charged to the household.
MOVING_COST = 650

# Initial home, monthly take-home income, spendable savings, workplaces of household
# members (None for a nonworker), and any separate family care destination.
COHORT = (
    (CENTER, 8200, 2400, ["Financial District", None], "Building C-01"),
    (CENTER, 6800, 2100, ["Riverside Bank Branch"], None),
    (CENTER, 8900, 1600, ["Industrial Park", None], None),
    (CENTER, 7600, 240, ["Financial District"], None),
    (CENTER, 12800, 3200, ["Industrial Park", "Financial District"], "Building C-01"),
    (CENTER, 5800, 1200, ["Financial District"], None),
    (WEST, 7200, 1800, ["Riverside Bank Branch", None], "West Block"),
    (WEST, 9600, 2200, ["Industrial Park"], None),
)


def _cohort():
    households, residents = [], []
    for i, (home, income, savings, workplaces, care) in enumerate(COHORT, 1):
        members = []
        for workplace in workplaces:
            aid = len(residents) + 1
            members.append(aid)
            residents.append(
                {"id": aid, "locations": {"home": home, "current": home, "workplace": workplace}}
            )
        household = Household(id=f"H{i:02d}", type="tenant", agent_ids=members, home=home)
        households.append({"family": household, "income": income, "savings": savings, "care": care})
    return households, residents


def _minutes(city_map, person, start, end):
    if not end or start == end:
        return 0
    if node_by_name(city_map, start) is None or node_by_name(city_map, end) is None:
        raise ValueError("住房实验的住址或目的地未在地图中找到")
    plan = travel_plan(person, city_map, start, end, time_str="08:00")
    if plan.get("status") == "unreachable":
        raise ValueError("住房实验的通勤或照护路线不可达")
    return plan["travel_minutes"]


def _option(house, people, home, rent, subsidy, city_map):
    workers = [p for p in people if p["locations"]["workplace"]]
    commutes = [_minutes(city_map, p, home, p["locations"]["workplace"]) for p in workers]
    care = _minutes(city_map, people[0], home, house["care"])
    grant = min(rent, subsidy) if home == CENTER and house["income"] <= INCOME_LIMIT else 0
    moving = MOVING_COST if home != house["family"].home else 0
    return {
        "home": home,
        "rent": rent,
        "subsidy": grant,
        "rent_paid": rent - grant,
        "moving_cost": moving,
        "commute_minutes": sum(commutes),
        "workers": len(workers),
        "care_minutes": care,
        "first_month_cost": round(
            rent - grant + moving + 2 * TIME_COST * (sum(commutes) * WORK_DAYS + care * CARE_DAYS), 2
        ),
    }


class HousingRenewalPlugin(Plugin):
    """One closed-cohort renewal event. The two worlds own distinct families and ledgers."""

    id = "housing_renewal"

    def setup(self, ctx):
        ctx.bus.on("on_day_start", self.renew, critical=True)

    def renew(self, event):
        ctx = event["sim"]
        state = ctx.plugin_state(self.id)
        if event["day"] != 1 or "result" in state:
            return
        cfg = ctx.config[self.id]
        houses = state["households"]
        occupancy = Counter(h["family"].home for h in houses)
        capacity = {CENTER: occupancy[CENTER], WEST: occupancy[WEST] + cfg["vacancies"]}
        rents = {CENTER: 2200 + cfg["rent_increase"], WEST: 1900}
        rows = []
        for index in state["order"]:
            h = houses[index]
            family = h["family"]
            old = family.home
            people = [ctx.agents_by_id[aid] for aid in family.agent_ids]
            options = []
            for home, rent in rents.items():
                option = _option(h, people, home, rent, cfg["subsidy"], ctx.extras["city_map"])
                reason = None
                if home != old:
                    if occupancy[home] >= capacity[home]:
                        reason = "no_vacancy"
                    elif option["moving_cost"] > h["savings"]:
                        reason = "moving_cash"
                options.append(option | {"blocked": reason})
            best = min(
                (o for o in options if o["blocked"] is None),
                key=lambda o: (o["first_month_cost"], o["home"] != old),
            )
            new = best["home"]
            occupancy[old] -= 1
            occupancy[new] += 1
            family.home = new
            for p in people:
                p["locations"].update(home=new, current=new)
            disposable = h["income"] - best["rent_paid"]
            cash_flow = disposable - best["moving_cost"]
            opening_cash = h["savings"]
            h["savings"] += cash_flow
            rows.append(
                {
                    "household": family.id,
                    "members": list(family.agent_ids),
                    "old_home": old,
                    "moved": old != new,
                    "income": h["income"],
                    "opening_cash": opening_cash,
                    "closing_cash": h["savings"],
                    "after_rent": disposable,
                    "after_move": cash_flow,
                    "options": options,
                    **best,
                }
            )
        state["result"] = {
            "households": sorted(rows, key=lambda row: row["household"]),
            "residents": deepcopy(ctx.agents),
            "capacity": capacity,
            "occupied": dict(occupancy),
            "moved": sum(r["moved"] for r in rows),
            "move_rate_pct": 100 * sum(r["moved"] for r in rows) / len(rows),
            "mean_after_rent": sum(r["after_rent"] for r in rows) / len(rows),
            "mean_after_move": sum(r["after_move"] for r in rows) / len(rows),
            "mean_commute": sum(r["commute_minutes"] for r in rows) / sum(r["workers"] for r in rows),
            "subsidies_paid": sum(r["subsidy"] for r in rows),
        }


def experiment(payload):
    defaults = {"seed": 42, "rent_increase": 1000, "subsidy": 900, "vacancies": 3}
    maxima = {"seed": 2**31 - 1, "rent_increase": 10000, "subsidy": 10000, "vacancies": len(COHORT)}
    cfg = {key: payload.get(key, value) for key, value in defaults.items()}
    for key, value in cfg.items():
        if type(value) is not int or not 0 <= value <= maxima[key]:
            raise ValueError(f"{key} 须为 0 至 {maxima[key]} 的整数")
    city_map = load_city_map(str(MAP))
    order = list(range(len(COHORT)))
    random.Random(cfg["seed"]).shuffle(order)
    output = {
        "design": {
            **cfg,
            "map": MAP.name,
            "center_before_rent": 2200,
            "west_rent": 1900,
            "income_limit": INCOME_LIMIT,
            "moving_cost": MOVING_COST,
            "time_cost": TIME_COST,
            "work_days": WORK_DAYS,
            "care_days": CARE_DAYS,
            "lease_order": [f"H{i + 1:02d}" for i in order],
        },
    }
    for arm, grant in (("control", 0), ("candidate", cfg["subsidy"])):
        ctx = build_kernel({"housing_renewal": cfg | {"subsidy": grant}}, load_entry_points=False)
        houses, people = _cohort()
        ctx.set_agents(people)
        ctx.extras["city_map"] = city_map
        state = ctx.plugin_state("housing_renewal")
        state.update(households=houses, order=order)
        HousingRenewalPlugin().setup(ctx)
        emit_day_start(ctx.bus, DayBoundary.intra_day(1, ()), agents=people)
        output[arm] = state["result"]
    return output
