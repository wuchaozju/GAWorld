"""Collect settled city outcomes without participating in resident or policy decisions."""

from __future__ import annotations

from collections import defaultdict
from threading import Lock
from uuid import uuid4

from gaworld.city.indicators import (
    FinanceWindow,
    Trips,
    happiness,
    income_service_equity,
    percent,
    service_equity,
)
from gaworld.economy import finance
from gaworld.kernel import Plugin

# Only explicit activities establish demand; a hospital employee going to work
# is a commuter. Each resident counts at most once in each service per day.
SERVICE_ACTIVITIES = {
    "看病": "medical",
    "就医": "medical",
    "体检": "medical",
    "上学": "education",
    "上课": "education",
    "政务办事": "government",
    "办理证件": "government",
    "办证": "government",
}


class CityIndicatorsPlugin(Plugin):
    id = "city_indicators"

    def setup(self, ctx):
        self.lock = Lock()
        self.start({})
        ctx.bus.on("on_simulation_start", self.start)
        ctx.bus.on("agent.moved", self.moved)
        ctx.bus.on("on_day_end", self.settle, priority=-100)

    def start(self, hook):
        self.visualizer = hook.get("visualizer")
        self.run_id = getattr(self.visualizer, "run_id", None) or uuid4().hex
        self.window = FinanceWindow()
        self.reset_trips()

    def reset_trips(self):
        self.trips = Trips()
        self.services = defaultdict(dict)
        self.last_trip = {}
        self.commute_minutes = 0
        self.commutes = 0

    def moved(self, hook):
        move = hook["movement"]
        travel = move.get("travel") or {}
        agent = hook["agent"]
        target = move.get("target_location")
        status = travel.get("status")
        duration = travel.get("minutes")
        with self.lock:
            self.trips.add(travel)
            if status in {"departed", "arrived", "in_transit"}:
                self.last_trip[agent["id"]] = (target, duration)
            locations = agent.get("locations") or {}
            if (
                status in {"departed", "arrived"}
                and target == locations.get("workplace")
                and target != locations.get("home")
                and duration is not None
                and duration > 0
            ):
                self.commutes += 1
                self.commute_minutes += duration
            service = SERVICE_ACTIVITIES.get(hook.get("activity"))
            if service and status in {"stationary", "departed", "in_transit", "arrived"}:
                destination = (hook.get("city_map") or {}).get("nodes", {}).get(target, {})
                if not destination:
                    return
                # Later stationary ticks at the destination belong to the same visit.
                origin_trip = self.last_trip.get(agent["id"])
                if status == "stationary" and origin_trip and origin_trip[0] == target:
                    duration = origin_trip[1]
                reached = destination.get("category") == service and duration is not None and duration <= 30
                residents = self.services[service]
                residents[agent["id"]] = reached or residents.get(agent["id"], False)

    def settle(self, hook):
        day, span = hook["day"], hook.get("period_days", 1)
        agents = hook.get("agents", [])
        row = {"day": day, "span": span}
        if hook.get("period_end", True):
            row["happiness"] = happiness(a.get("state") for a in agents)
        if not hook.get("coarse"):
            row["traffic"] = self.trips.result()
            row["commute"] = round(self.commute_minutes / self.commutes, 2) if self.commutes else None
            row["services"] = {
                key: {
                    "people": len(people),
                    "within": sum(people.values()),
                    "value": percent(sum(people.values()), len(people)),
                }
                for key, people in self.services.items()
            }
            nodes = (hook.get("city_map") or {}).get("nodes", {})
            home_districts = {
                a["id"]: nodes.get((a.get("locations") or {}).get("home"), {}).get("district") for a in agents
            }
            row["fairness"] = service_equity(self.services, home_districts)
        incomes = {}
        settlement = hook.get("extension_state", {}).get("economy_module", {}).get("city_settlement", {})
        if settlement.get("day") == day:
            accounts = []
            for agent in agents:
                paid = settlement["residents"].get(agent["id"])
                if paid is None:
                    continue
                econ = agent["economy"]
                employment = finance.employment_status(agent)
                employed = (
                    None
                    if employment in finance.OUT_OF_LABOUR_FORCE_STATUSES
                    else employment != finance.UNEMPLOYED_STATUS
                )
                accounts.append(
                    {
                        "agent_id": agent["id"],
                        "household": (agent.get("ext") or {}).get("family", {}).get("household_id"),
                        "renter": econ.get("monthly_rent", 0) > 0,
                        "rent": paid["rent"],
                        "disposable": econ["daily_income"] - paid["withheld"],
                        "expense": econ["daily_expense"],
                        "employed": employed,
                        "aid": paid["aid"],
                    }
                )
            working = [a["employed"] for a in accounts if a["employed"] is not None]
            row["employment"] = percent(sum(working), len(working))
            row.update(self.window.observe(day, span, accounts, settlement["price"]))
            if not hook.get("coarse"):
                incomes = {a["agent_id"]: self.window.incomes[a["agent_id"]] for a in accounts}
        if "fairness" in row:
            row["fairness"]["income"] = income_service_equity(self.services, incomes)
        self.reset_trips()
        if self.visualizer is not None:
            self.visualizer.record_city_period(row)
        hook["sim"].recorder.record("city.indicators", {"run_id": self.run_id, **row})
