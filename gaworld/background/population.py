"""Persistent synthetic residents. Day 1 is Monday. Line and resident IDs are one-based."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

DISTRICTS = 128
LINES = 8
BUS, BIKE, OTHER = range(3)
MODES = ("公交", "骑车", "其他方式")


@dataclass(frozen=True)
class Scenario:
    size: int = 50_000
    seed: int = 42
    closure_line: int = 1  # zero runs the matched open-service control
    closure_start: int = 8
    closure_end: int = 12

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            if type(value) is not int:
                raise ValueError(f"{name} must be an integer")
        if not 1 <= self.size <= np.iinfo(np.int32).max or self.seed < 0:
            raise ValueError("size must be a positive int32 and seed must be nonnegative")
        if not 0 <= self.closure_line <= LINES or not 1 <= self.closure_start <= self.closure_end:
            raise ValueError("invalid closure line or days")


@dataclass
class Population:
    scenario: Scenario
    columns: dict[str, np.ndarray]
    days: list[dict] = field(default_factory=list)
    interviews: list[dict] = field(default_factory=list)

    followups: dict[str, list[dict]] = field(default_factory=dict)

    @property
    def day(self) -> int:
        return len(self.days)

    @classmethod
    def create(cls, scenario: Scenario) -> Population:
        n = scenario.size
        rng = np.random.default_rng([scenario.seed, 0])
        # Consecutive residents share a household of 1–4 people and one home.
        starts = rng.random(n, dtype=np.float32) < 0.36
        starts[::4] = True
        households = np.cumsum(starts, dtype=np.int32) - 1
        homes = rng.integers(DISTRICTS, size=int(households[-1]) + 1, dtype=np.uint8)
        columns: dict[str, np.ndarray] = {
            "household": households,
            "home": homes[households],
            "work": rng.integers(DISTRICTS, size=n, dtype=np.uint8),
            "employed": rng.random(n, dtype=np.float32) < 0.62,
            "mode": rng.choice(3, n, p=(0.55, 0.2, 0.25)).astype(np.uint8),
            "attendance": np.zeros(n, np.int32),
            "affected": np.zeros(n, np.int32),
            "cycling": np.zeros(n, np.int32),
            "last_event_day": np.zeros(n, np.int32),
            "last_missed": np.zeros(n, bool),
        }
        return cls(scenario, columns)

    def step(self, *, commute_codes: np.ndarray | None = None) -> dict:
        config, c, day = self.scenario, self.columns, self.day + 1
        rng = np.random.default_rng([config.seed, day])
        weekday = (day - 1) % 7 < 5
        scheduled = c["employed"] & (rng.random(config.size, dtype=np.float32) < (0.92 if weekday else 0.12))
        riders = scheduled & (c["mode"] == BUS)
        lines = c["home"] % LINES
        affected = np.zeros(config.size, bool)
        missed = np.zeros(config.size, bool)
        if config.closure_line and config.closure_start <= day <= config.closure_end:
            affected = riders & (lines == config.closure_line - 1)
            # Local fallback rule. 70% take the adjacent line and arrive 40 minutes late.
            missed[affected] = rng.random(np.count_nonzero(affected)) >= 0.7
            c["last_event_day"][affected] = day
            c["last_missed"][affected] = missed[affected]
            c["affected"] += affected
        diverted = affected & ~missed
        attended = scheduled & ~missed
        c["attendance"] += attended
        c["cycling"] += attended & (c["mode"] == BIKE)
        boardings = np.bincount(lines[riders & ~affected], minlength=LINES)
        n_diverted = int(diverted.sum())
        boardings[config.closure_line % LINES] += n_diverted
        daytime = np.where(attended, c["work"], c["home"])
        row = {
            "day": day,
            "scheduled": int(scheduled.sum()),
            "attended": int(attended.sum()),
            "affected": int(affected.sum()),
            "diverted": n_diverted,
            "missed": int(missed.sum()),
            "boardings": boardings.tolist(),
            "missed_by_home": np.bincount(c["home"][missed], minlength=DISTRICTS).tolist(),
            "daytime_population": np.bincount(daytime, minlength=DISTRICTS).tolist(),
        }
        if commute_codes is not None:
            # One nibble encodes the observed trip. 1..3 are arrivals by mode in MODES.
            commute_codes[:] = np.where(attended, c["mode"] + 1, 0)
            commute_codes[diverted] = 4
            commute_codes[missed] = 5
        # Record individual days only for residents who have actually been interviewed.
        for number, observations in self.followups.items():
            i = self.index(int(number))
            if missed[i]:
                status = "missed"
            elif diverted[i]:
                status = "diverted"
            elif attended[i]:
                status = "attended"
            else:
                status = "off"
            observations.append(
                {"day": day, "status": status, "commute": MODES[c["mode"][i]] if attended[i] else None}
            )
        self.days.append(row)
        return row

    def index(self, number: int) -> int:
        if not 1 <= number <= self.scenario.size:
            raise ValueError(f"background resident ID must be in 1..{self.scenario.size}")
        return number - 1

    def resident(self, number: int, *, tier: str = "background") -> dict:
        i, c = self.index(number), self.columns
        event_day = int(c["last_event_day"][i])
        event = ""
        if event_day:
            outcome = "没有到岗" if c["last_missed"][i] else "换乘后迟到40分钟"
            event = f"第{event_day}天，{self.scenario.closure_line}号公交停运，我{outcome}。"
        return {
            "id": f"bg:{number}",
            "tier": tier,
            "day": self.day,
            "household": int(c["household"][i]) + 1,
            "home_district": int(c["home"][i]) + 1,
            "work_district": int(c["work"][i]) + 1 if c["employed"][i] else None,
            "commute": MODES[int(c["mode"][i])],
            "attendance_days": int(c["attendance"][i]),
            "cycling_days": int(c["cycling"][i]),
            "affected_days": int(c["affected"][i]),
            "last_event": event,
        }
