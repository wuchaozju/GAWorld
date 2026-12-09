"""Thirty-day local bus-suspension acceptance run, including durable daily settlement."""

from __future__ import annotations

import json
import platform
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from gaworld.interview.runner import AskFn
from gaworld.kernel import build_kernel
from gaworld.sim.period import DayBoundary, emit_day_end

from .interview import interview
from .plugin import BackgroundPopulationPlugin
from .population import Scenario
from .store import World


def peak_rss_bytes() -> int | None:
    try:
        import resource
    except ImportError:
        return None
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(rss if sys.platform == "darwin" else rss * 1024)


def run_scenario(directory: Path, scenario: Scenario, *, ask: AskFn, source: str) -> dict:
    if not scenario.closure_line or scenario.closure_end >= 30:
        raise ValueError("the 30-day interview scenario needs a closure ending before day 30")
    directory.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    ctx = build_kernel(
        {"memory_dir": str(directory), "background_population": {"enabled": True, **asdict(scenario)}},
        load_entry_points=False,
    )
    BackgroundPopulationPlugin().setup(ctx)
    world = World(directory / BackgroundPopulationPlugin.id)
    daily_seconds = []
    for day in range(1, 31):
        tick = time.perf_counter()
        emit_day_end(ctx.bus, DayBoundary(day, day, True, True))
        daily_seconds.append(time.perf_counter() - tick)
        if day == scenario.closure_end:
            number = world.first_affected()
            tick = time.perf_counter()
            record = interview(world, number, ask=ask, source=source)
            interview_seconds = time.perf_counter() - tick
            # Open a fresh reader to verify the persisted interview and handback before resuming time.
            world = World(world.directory)
            if world.resident(number) != record["returned"] or world.history(number) != [record]:
                raise RuntimeError("interview state did not survive reopen")

    with world.read() as pop:
        final = pop.resident(number)
        if final["attendance_days"] <= record["returned"]["attendance_days"]:
            raise RuntimeError("sample resident did not resume attendance")
        for row in pop.days:
            if not (
                sum(row["daytime_population"]) == scenario.size
                and row["attended"] + row["missed"] == row["scheduled"]
                and row["missed"] + row["diverted"] == row["affected"]
            ):
                raise RuntimeError(f"population accounting failed on day {row['day']}")
        report = {
            "scenario": asdict(scenario),
            "days": pop.day,
            "daily": pop.days,
            "closure_totals": {
                key: sum(row[key] for row in pop.days) for key in ("affected", "diverted", "missed")
            },
            "distinct_affected": int(np.count_nonzero(pop.columns["affected"])),
            "interview": record,
            "resident_at_end": final,
            "checkpoint_bytes": world.path.stat().st_size,
            "daily_settlement_seconds": daily_seconds,
            "settlement_seconds": sum(daily_seconds),
            "interview_seconds": interview_seconds,
            "elapsed_seconds": time.perf_counter() - started,
            "simulation_peak_rss_bytes": peak_rss_bytes(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "numpy": np.__version__,
        }
    (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
