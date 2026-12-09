"""One resident on cabinet duty using the city's actual action picker, with a routine alternative."""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
from pathlib import Path


def visits(folder, agent, model, seed):
    from gaworld.kernel import build_kernel
    from gaworld.plugins import builtin_plugins
    from gaworld.sim._stages import StepScope, builtin_stages

    config = {
        "creativity": {"enabled": True},
        "random_seed": seed,
        "memory_dir": str(folder / "memory"),
        "records": {"output_dir": str(folder / "records")},
    }
    sim = build_kernel(config, llm=lambda prompt, **_context: model(prompt), load_entry_points=False)
    plugin = next(p for p in builtin_plugins() if p.id == "creativity")
    plugin.setup(sim)
    sim.set_agents([agent])
    activity = "社区工具柜值班"
    routine = {agent["id"]: {activity: ["照常整理工具"]}}
    log = []
    rng_state = random.getstate()
    try:
        random.seed(seed)
        for i in range(40):
            day = i // 8 + 1
            clock = f"{9 + i % 8 // 4:02}:{(i % 4) * 15:02}"
            sim.clock.start_day(day)
            sim.clock.advance(clock, i % 8)
            scope = StepScope(actions=routine, hook_bus=sim.bus, day=day, time_str=clock, step_minutes=15)
            row = {"scheduled_activity": activity, "_resolved_location": "社区活动室"}
            builtin_stages(scope)["select_action"](agent, row, sim)
            log.append(
                {
                    "day": day,
                    "time": clock,
                    "action": row["_act"],
                    "outcome": row["_outcome"],
                    "options": list(row["_action_meta"]["scores"]),
                }
            )
            state = agent.get("ext", {}).get("creativity", {})
            if "verification" in state:
                break
    finally:
        random.setstate(rng_state)
        sim.recorder.close()
    return {
        "resident": agent["id"],
        "ticks": len(log),
        "verified": "verification" in state,
        "visits": log,
        "workshop": state,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="new demo directory")
    parser.add_argument("--agent-id", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--provider")
    args = parser.parse_args()
    folder = args.output.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    # Bind legacy action-memory reads to this standalone run before the simulator imports settings.
    overrides = json.loads(os.environ.get("GAWORLD_CONFIG_OVERRIDES") or "{}")
    overrides.update(
        stateful=False, memory_dir=str(folder / "memory"), vector_db_path=str(folder / "memory.sqlite")
    )
    os.environ["GAWORLD_CONFIG_OVERRIDES"] = json.dumps(overrides)
    from gaworld.creativity.experiment import DATA, RecordedModel, save
    from gaworld.llm.providers import resolve_provider
    from gaworld.sim.agent_setup import load_profile_from_md
    from gaworld.sim.agents_loader import parse_profile

    with DATA.with_name("hangzhou_agents_state_init.csv").open(encoding="utf-8-sig", newline="") as stream:
        row = next(r for r in csv.DictReader(stream) if int(r["id"]) == args.agent_id)
    agent = {
        "id": args.agent_id,
        **parse_profile(load_profile_from_md(args.agent_id, str(DATA))),
        "state": {k: float(row[k]) for k in ("emotion", "stress", "econ_security")},
        "locations": {"current": "社区活动室"},
    }
    provider = resolve_provider(task="resident_creativity", provider=args.provider)
    model = RecordedModel(folder / "calls", provider, args.seed, args.agent_id)
    result = visits(folder, agent, model, args.seed)
    save(
        folder / "result.json",
        {**result, "seed": args.seed, "provider": provider, "model_calls": model.count},
    )
    print(
        f"{result['ticks']} visits, {model.count} model calls, verification completed: {result['verified']}"
    )


if __name__ == "__main__":
    main()
