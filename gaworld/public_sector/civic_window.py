"""One municipal counter and a closed cohort applying for one certificate each."""

from __future__ import annotations

import json
import random
from pathlib import Path

from gaworld.kernel import Plugin
from gaworld.worlds.paths import atomic_write_json

FILENAME = "civic_window.json"
HOURS = 8
SERVICE_MINUTES = 20
FOLLOWUP_DAYS = 3
# Experimental availability strata. These aren't inferred from the resident's biography.
AVAILABILITY = {"day": (17 * 60, 21 * 60), "evening": (8 * 60, 12 * 60), "flex": (10 * 60, 19 * 60)}


def opening_periods(config):
    if not isinstance(config, dict) or type(config.get("enabled", False)) is not bool:
        raise ValueError("civic_window.enabled 必须为布尔值")
    rebook = config.get("evening_rebooking", False)
    if type(rebook) is not bool:
        raise ValueError("evening_rebooking 必须是布尔值")
    limit = config.get("daily_rebooking_limit")
    if limit is not None and (type(limit) is not int or limit < 0 or not rebook):
        raise ValueError("每日改约上限须为非负整数，并须启用晚段改约")
    if rebook and (not isinstance(config.get("opening_hours"), list) or len(config["opening_hours"]) != 2):
        raise ValueError("晚段改约需要两个开放时段")
    if "opening_hours" in config:
        hours = config["opening_hours"]
        if not isinstance(hours, list) or not hours:
            raise ValueError("分段窗口须指定每日开放区间")
        periods = []
        for pair in hours:
            if not isinstance(pair, list) or len(pair) != 2 or any(type(h) is not int for h in pair):
                raise ValueError("窗口起止时刻须为整点")
            start, end = pair
            if not 0 <= start < end <= 24 or (periods and start * 60 <= periods[-1][1]):
                raise ValueError("分段窗口须按时间排列，且各段之间须有间隔")
            periods.append([start * 60, end * 60])
        if sum(end - start for start, end in periods) != HOURS * 60:
            raise ValueError("窗口每日开放时长须合计八小时")
        return periods
    hour = config.get("opening_hour", 9)
    if type(hour) is not int or not 0 <= hour <= 24 - HOURS:
        raise ValueError("civic_window.opening_hour 必须是 0 至 16 的整数")
    return [[hour * 60, (hour + HOURS) * 60]]


def recorded_periods(record):
    """Older experiments persisted only the start of one eight-hour block."""
    start = record["opening"]
    return record.get("periods", [[start, start + HOURS * 60]])


def enroll(agents, seed):
    residents = []
    for agent in sorted(agents, key=lambda a: int(a["id"])):
        identifier = int(agent["id"])
        rng = random.Random(f"civic-window:{seed}:{identifier}")
        shift = rng.choice(list(AVAILABILITY))
        start, until = AVAILABILITY[shift]
        residents.append(
            {
                "id": identifier,
                "name": str(agent.get("name") or identifier),
                "shift": shift,
                "free": start + rng.randrange(0, 61, 5),
                "until": until,
                "trip": rng.randrange(10, 36, 5),
                "patience": rng.choice([15, 30, 45]),
                "visits": 0,
                "minutes": 0,
                "status": "not_arrived",
                "events": [],
            }
        )
    return residents


def _event(row, day, minute, kind):
    row["events"].append({"day": day, "minute": minute, "kind": kind})


def _book_returns(requests, day, period, limit):
    """Book in request order after the first round trip; slots also consume walk-in capacity."""
    start, end = period
    slots = list(range(start, end - SERVICE_MINUTES + 1, SERVICE_MINUTES))
    booked = []
    for returned, _, _, row in sorted(requests):
        if len(booked) == limit:
            break
        trip = row["trip"]
        slot = next(
            (s for s in slots if returned + trip <= s and s + SERVICE_MINUTES + trip <= row["until"]), None
        )
        if slot is None:
            continue
        slots.remove(slot)
        booked.append(slot)
        _event(row, day, returned, "rebooked")
        _event(row, day, slot - trip, "departed")
        _event(row, day, slot, "queued")
        _event(row, day, slot, "accepted")
        _event(row, day, slot + SERVICE_MINUTES, "completed")
        _event(row, day, slot + SERVICE_MINUTES + trip, "returned")
        row["status"] = "completed"
        row["visits"] += 1
        row["minutes"] += 2 * trip + SERVICE_MINUTES
    return sorted(booked)


def _serve_walkins(arrivals, day, opening, booked):
    counter_free = opening
    left = []
    for arrival, tie, identifier, latest_finish, row in sorted(arrivals):
        start = max(arrival, counter_free)
        for slot in booked:
            if start + SERVICE_MINUTES <= slot:
                break
            if start < slot + SERVICE_MINUTES:
                start = slot + SERVICE_MINUTES
        last_start = min(arrival + row["patience"], latest_finish - SERVICE_MINUTES)
        if start > last_start:
            end = last_start
            row["status"] = "left_queue"
            _event(row, day, end, "left_queue")
            left.append((end + row["trip"], tie, identifier, row))
        else:
            _event(row, day, start, "accepted")
            end = start + SERVICE_MINUTES
            counter_free = end
            row["status"] = "completed"
            _event(row, day, end, "completed")
        _event(row, day, end + row["trip"], "returned")
        row["minutes"] += 2 * row["trip"] + end - arrival
    return left


def serve_day(
    residents, *, day, seed, periods=None, opening=None, evening_rebooking=False, daily_rebooking_limit=None
):
    """Serve walk-ins in arrival order, optionally reserving a return visit after morning abandonment."""
    if periods is None:
        periods = [[opening, opening + HOURS * 60]]
    arrivals = [[] for _ in periods]
    for row in residents:
        if row["status"] == "completed":
            continue
        free, trip = row["free"], row["trip"]
        _event(row, day, free, "available")
        for period_index, (start, closing) in enumerate(periods):
            depart = max(free, start - trip)
            arrival = depart + trip
            latest_finish = min(closing, row["until"] - trip)
            if arrival + SERVICE_MINUTES <= latest_finish:
                queue = arrivals[period_index]
                break
        else:
            _event(row, day, free, "no_overlap")
            continue
        row["visits"] += 1
        _event(row, day, depart, "departed")
        _event(row, day, arrival, "queued")
        # Resolve simultaneous arrivals independently of roster iteration and policy.
        tie = random.Random(f"civic-queue:{seed}:{day}:{row['id']}").random()
        queue.append((arrival, tie, row["id"], latest_finish, row))

    booked = []
    for index, queue in enumerate(arrivals):
        left = _serve_walkins(queue, day, periods[index][0], booked)
        if index == 0 and evening_rebooking:
            booked = _book_returns(left, day, periods[1], daily_rebooking_limit)


class CivicWindowPlugin(Plugin):
    id = "civic_window"

    def setup(self, ctx):
        config = ctx.config.get(self.id, {})
        self.periods = opening_periods(config)
        if not config.get("enabled"):
            return
        self.rebook = config.get("evening_rebooking", False)
        self.limit = config.get("daily_rebooking_limit")
        self.seed = ctx.config.get("random_seed", 42)
        self.path = Path(ctx.recorder.base_dir) / FILENAME
        ctx.bus.on("on_day_start", self.start, critical=True)
        ctx.bus.on("on_day_end", self.settle, critical=True)

    def start(self, hook):
        if self.path.exists():
            self.study = json.loads(self.path.read_text(encoding="utf-8"))
            if self.study.get("evening_rebooking", False) != self.rebook:
                raise ValueError("续跑时须沿用原改约规则")
            if self.study.get("daily_rebooking_limit") != self.limit:
                raise ValueError("续跑时须沿用原每日改约上限")
            if self.study["seed"] != self.seed or recorded_periods(self.study) != self.periods:
                raise ValueError("续跑时窗口时段与种子必须与原实验一致")
            return
        self.study = {
            "seed": self.seed,
            "opening": self.periods[0][0],
            "periods": self.periods,
            "evening_rebooking": self.rebook,
            "daily_rebooking_limit": self.limit,
            "start_day": hook["day"],
            "through": hook["day"] - 1,
            "residents": enroll(hook["agents"], self.seed),
        }
        atomic_write_json(str(self.path), self.study)

    def settle(self, hook):
        through = min(hook["day"], self.study["start_day"] + FOLLOWUP_DAYS - 1)
        if through <= self.study["through"]:
            return
        for day in range(self.study["through"] + 1, through + 1):
            serve_day(
                self.study["residents"],
                day=day,
                periods=self.periods,
                seed=self.seed,
                evening_rebooking=self.rebook,
                daily_rebooking_limit=self.limit,
            )
        self.study["through"] = through
        atomic_write_json(str(self.path), self.study)
