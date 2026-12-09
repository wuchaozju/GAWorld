"""Read-only city observations in simulation time. Missing denominators stay missing."""

from __future__ import annotations

import math
from collections import defaultdict
from statistics import mean, median


def percent(part, whole):
    return round(100 * part / whole, 2) if whole else None


def _number(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def happiness(states):
    pairs = [(s.get("emotion"), s.get("stress")) for s in states if isinstance(s, dict)]
    pairs = [(e, s) for e, s in pairs if _number(e) and _number(s) and 0 <= e <= 1 and 0 <= s <= 1]
    if not pairs:
        return None
    scores = [50 * (emotion + 1 - stress) for emotion, stress in pairs]
    return {
        "value": round(mean(scores), 2),
        "residents": len(scores),
        "low": percent(sum(value < 40 for value in scores), len(scores)),
        "stress": round(mean(stress for _, stress in pairs), 4),
    }


def _access_by_group(residents, membership):
    groups = {}
    unknown = 0
    for resident, reached in residents.items():
        group = membership.get(resident)
        if not group:
            unknown += 1
            continue
        counts = groups.setdefault(group, {"within": 0, "people": 0})
        counts["people"] += 1
        counts["within"] += int(reached)
    for counts in groups.values():
        counts["rate"] = percent(counts["within"], counts["people"])
    return groups, unknown


def income_service_equity(services, incomes):
    """Compare today's observed access using the whole settled city's income distribution."""
    incomes = {aid: round(value, 2) for aid, value in incomes.items() if _number(value)}
    membership = {}
    if incomes:
        ordered = sorted(incomes.values())
        # Nearest-rank 40th percentile. Keep equal monetary amounts together.
        cutoff = ordered[(2 * len(ordered) - 1) // 5]
        membership = {aid: "low" if income <= cutoff else "other" for aid, income in incomes.items()}
    low_count = sum(group == "low" for group in membership.values())
    comparisons = {}
    for service, residents in services.items():
        groups, unknown = _access_by_group(residents, membership)
        low = groups.get("low", {"within": 0, "people": 0, "rate": None})
        other = groups.get("other", {"within": 0, "people": 0, "rate": None})
        gap = None
        if low["people"] and other["people"]:
            gap = round(100 * (other["within"] / other["people"] - low["within"] / low["people"]), 2)
        comparisons[service] = {"low": low, "other": other, "gap": gap, "unknown": unknown}
    return {"population": {"low": low_count, "other": len(incomes) - low_count}, "services": comparisons}


def service_equity(services, home_districts):
    """Largest within-service gap in observed access rates, in percentage points."""
    comparisons = {}
    widest = None
    largest_gap = None
    for service, residents in sorted(services.items()):
        districts, unknown = _access_by_group(residents, home_districts)
        rates = [100 * c["within"] / c["people"] for c in districts.values()]
        gap = max(rates) - min(rates) if len(rates) >= 2 else None
        comparisons[service] = {
            "gap": round(gap, 2) if gap is not None else None,
            "districts": districts,
            "unknown": unknown,
        }
        if gap is not None and (largest_gap is None or gap > largest_gap):
            largest_gap, widest = gap, service
    return {
        "value": round(largest_gap, 2) if largest_gap is not None else None,
        "widest": widest,
        "services": comparisons,
    }


class Trips:
    def __init__(self):
        self.seen = self.trips = self.measured = 0
        self.minutes = self.free = 0.0

    def add(self, trip):
        status = trip.get("status")
        if status not in {"arrived", "departed", "in_transit", "stationary"}:
            return
        self.seen += 1
        if status not in {"arrived", "departed"}:
            return
        self.trips += 1
        duration = trip.get("minutes")
        free = trip.get("free_flow_minutes")
        if not (_number(duration) and duration > 0):
            return
        # A legacy non-rush trip with a neutral multiplier took exactly its base time.
        if free is None and trip.get("rush_hour") is False and trip.get("congestion") == 1:
            free = duration
        if _number(free) and free > 0:
            self.minutes += duration
            self.free += min(free, duration)
            self.measured += 1

    def result(self):
        if not self.seen:
            return None
        complete = self.measured and self.measured == self.trips
        return {
            "value": percent(self.free, self.minutes) if complete else None,
            "trips": self.trips,
            "measured": self.measured,
            "delay": round((self.minutes - self.free) / self.measured, 2) if complete else None,
        }


def frame_days(trace):
    """Reconstruct only observations supported by the selected run's saved frames."""
    result = {}
    states = defaultdict(dict)
    trips = defaultdict(Trips)
    for frame in trace.get("frames") or []:
        if not isinstance(frame, dict) or type(day := frame.get("day")) is not int:
            continue
        result.setdefault(day, {"day": day, "span": 1})
        for step in frame.get("agents") or []:
            if not isinstance(step, dict) or step.get("agent_id") is None:
                continue
            states[day][step["agent_id"]] = step.get("state")
            travel = step.get("travel")
            if isinstance(travel, dict):
                trips[day].add(travel)
    for day, row in result.items():
        row["happiness"] = happiness(states[day].values())
        row["traffic"] = trips[day].result()
    return result


class FinanceWindow:
    """Accumulate observed amounts by resident and household in 30-sim-day windows."""

    def __init__(self):
        self.baseline = None
        self.end = None
        self.start = None

    def observe(self, day, span, rows, price):
        if not rows:
            return {}
        first = day - span + 1
        if self.end != first - 1 or self.start is None or day - self.start >= 30:
            self.start = first
            self.incomes = defaultdict(float)
            self.households = defaultdict(lambda: [0.0, 0.0])
            self.renters = set()
            self.real_income = self.real_expense = self.person_days = 0
            self.employed_days = self.labour_days = 0
            self.prices_complete = True
        self.end = day
        for row in rows:
            income = row["disposable"]
            self.incomes[row["agent_id"]] += income
            home = row["household"]
            if home:
                self.households[home][0] += income
                self.households[home][1] += row["rent"]
                if row["renter"]:
                    self.renters.add(home)
            if row["employed"] is not None:
                self.labour_days += span
                self.employed_days += span * int(row["employed"])
            self.person_days += span
            if _number(price) and price > 0:
                self.real_income += income / price
                self.real_expense += row["expense"] / price
            else:
                self.prices_complete = False

        rents = [self.households[h] for h in self.renters]
        burdens = [100 * rent / income for income, rent in rents if income > 0]
        incomes = sorted(self.incomes.values())
        # A fractional boundary resident gives exactly 40% even in a small town.
        whole, remainder = divmod(2 * len(incomes), 5)
        bottom = sum(incomes[:whole]) + incomes[whole] * remainder / 5
        total = sum(incomes)
        employment = percent(self.employed_days, self.labour_days)
        components = (
            employment,
            self.real_income / self.person_days if self.prices_complete else None,
            self.real_expense / self.person_days if self.prices_complete else None,
        )
        if self.baseline is None and all(v is not None and v > 0 for v in components):
            self.baseline = (day, components)
        index = None
        if self.baseline and all(v is not None for v in components):
            index = round(100 * mean(v / b for v, b in zip(components, self.baseline[1], strict=True)), 2)
        aid = [r["aid"] for r in rows if r["aid"] is not None]
        requests = sum(status != "none" for status in aid)
        helped = aid.count("paid")
        return {
            "window_start": self.start,
            "economy": {
                "value": index,
                "employment": employment,
                "real_income": round(components[1], 2) if self.prices_complete else None,
                "real_expense": round(components[2], 2) if self.prices_complete else None,
                "base_day": self.baseline[0] if self.baseline else None,
            },
            "inequality": {"value": percent(bottom, total) if total > 0 else None, "residents": len(incomes)},
            "housing": {
                "value": round(median(burdens), 2) if burdens else None,
                "households": len(rents),
                "zero_income": sum(income <= 0 for income, _ in rents),
            }
            if self.households
            else None,
            "aid": {"requests": requests, "helped": helped, "value": percent(helped, requests)}
            if aid
            else None,
        }


def city_history(trace):
    """Settled observations take precedence over provisional within-day frames."""
    if not isinstance(trace, dict):
        return []
    saved = trace.get("city_periods")
    rows = {
        row["day"]: {**row, "settled": True}
        for row in (saved.values() if isinstance(saved, dict) else [])
        if isinstance(row, dict) and type(row.get("day")) is int
    }
    pending = [
        frame
        for frame in trace.get("frames") or []
        if isinstance(frame, dict) and type(frame.get("day")) is int and frame["day"] not in rows
    ]
    rows.update(frame_days({"frames": pending}))
    return [rows[day] for day in sorted(rows)]
