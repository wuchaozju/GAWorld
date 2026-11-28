"""Deterministic simulation clock (Agent-Kernel "Timer" counterpart).

The main loop is the only writer; plugins and cognition stages read the
current day / time from here instead of threading ``day``/``time_str``
arguments through every call.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo


@dataclass
class Clock:
    """Current simulation time. Advanced exclusively by the main loop."""

    day: int = 0
    time_str: str = ""
    tick_index: int = -1
    minutes_per_tick: int | None = None

    sim_time_s: int = 0

    def advance_seconds(self, sim_time_s: int, *, epoch: str, timezone: str) -> None:
        """Advance the same clock for an opt-in event driver, retaining old snapshots."""
        if type(sim_time_s) is not int or sim_time_s < self.sim_time_s:
            raise ValueError("simulation time must be a nondecreasing integer")
        origin = datetime.fromisoformat(epoch)
        if origin.utcoffset() is None:
            raise ValueError("epoch must include a timezone offset")
        zone = ZoneInfo(timezone)
        instant = datetime.fromtimestamp(origin.timestamp() + sim_time_s, zone)
        self.sim_time_s = sim_time_s
        self.day = (instant.date() - origin.astimezone(zone).date()).days + 1
        self.time_str = instant.strftime("%H:%M:%S")

    def start_day(self, day: int) -> None:
        self.day = int(day)
        self.tick_index = -1
        self.time_str = ""

    def advance(self, time_str: str, tick_index: int) -> None:
        self.time_str = str(time_str)
        self.tick_index = int(tick_index)

    def snapshot(self) -> dict:
        return {
            "day": self.day,
            "time_str": self.time_str,
            "tick_index": self.tick_index,
        }
