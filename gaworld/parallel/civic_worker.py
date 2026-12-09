"""Run the counter-only experiment branch on the city day-boundary contract."""

import argparse
import csv
import json
from pathlib import Path

from gaworld.kernel.context import build_kernel
from gaworld.public_sector.civic_window import CivicWindowPlugin
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start
from gaworld.worlds.paths import atomic_write_json


def freeze_roster(csv_path, agent_ids, target):
    requested = set(agent_ids)
    rows = {}
    with Path(csv_path).open(encoding="utf-8-sig", newline="") as stream:
        for item in csv.DictReader(stream):
            aid = int(item["id"])
            if not requested or aid in requested:
                if aid in rows:
                    raise ValueError(f"城市居民编号重复：{aid}")
                rows[aid] = {"id": aid, "name": item.get("name") or str(aid)}
    if requested - rows.keys():
        raise ValueError(f"当前城市缺少居民：{sorted(requested - rows.keys())}")
    if not rows:
        raise ValueError("当前城市没有可参加实验的居民")
    atomic_write_json(str(target), list(rows.values()))


def run(
    roster,
    directory,
    seed,
    hour,
    days,
    opening_hours=None,
    evening_rebooking=False,
    daily_rebooking_limit=None,
):
    agents = json.loads(roster.read_text(encoding="utf-8"))
    config = {
        "random_seed": seed,
        "records": {"output_dir": str(directory / "records")},
        "civic_window": {"enabled": True, "opening_hour": hour, "evening_rebooking": evening_rebooking},
    }
    if daily_rebooking_limit is not None:
        config["civic_window"]["daily_rebooking_limit"] = daily_rebooking_limit
    if opening_hours is not None:
        config["civic_window"]["opening_hours"] = opening_hours
    ctx = build_kernel(config, load_entry_points=False)
    ctx.set_agents(agents)
    CivicWindowPlugin().setup(ctx)
    for day in range(1, days + 1):
        boundary = DayBoundary.intra_day(day, ())
        print(f"===== Day {day}", flush=True)
        emit_day_start(ctx.bus, boundary, agents=agents)
        emit_day_end(ctx.bus, boundary, agents=agents)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roster", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("seed", type=int)
    parser.add_argument("opening_hour", type=int)
    parser.add_argument("days", type=int)
    parser.add_argument("--opening-hours", type=json.loads)
    parser.add_argument("--evening-rebooking", action="store_true")
    parser.add_argument("--daily-rebooking-limit", type=int)
    args = parser.parse_args()
    run(
        args.roster,
        args.directory,
        args.seed,
        args.opening_hour,
        args.days,
        args.opening_hours,
        args.evening_rebooking,
        args.daily_rebooking_limit,
    )
