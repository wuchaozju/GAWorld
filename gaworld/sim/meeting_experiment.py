"""Paired, offline meeting-speech experiment using the city's tick action stage.

Run as a fresh process: python -m gaworld.sim.meeting_experiment --output NEW_DIRECTORY
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

import numpy as np

ARMS = {"heard": 0, "interrupted": 1}
SCENARIOS = {"meeting": "部门例会", "lunch": "午餐闲聊", "ablation": "部门例会"}
EXPOSURES = 4
DATA = Path(__file__).resolve().parents[2] / "data"


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def roster(out):
    from gaworld.kernel import build_kernel
    from gaworld.personality.plugin import BigFivePlugin

    states = DATA / "hangzhou_agents_state_init.csv"
    traits = DATA / "agents_big5.csv"

    def read(path):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    identities = {(r["id"], r["name"]) for r in read(traits)}
    agents = [
        {
            "id": int(row["id"]),
            "name": row["name"],
            "state": {key: float(row[key]) for key in ("emotion", "stress", "econ_security")},
        }
        for row in read(states)
        if (row["id"], row["name"]) in identities
    ]
    if not agents:
        raise ValueError("No resident identities matched the state and Big Five tables")
    ctx = build_kernel(
        {
            "personality": {"profile_path": str(traits), "output_dir": str(out / "traits")},
            "records": {"output_dir": str(out / "traits")},
        },
        load_entry_points=False,
    )
    BigFivePlugin().setup(ctx)
    ctx.bus.emit("agents.built", agents=agents)
    ctx.recorder.close()
    write_json(out / "residents.json", agents)
    return agents, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (states, traits)}


def kernel(folder, probability, apply_bias=True, *, version=1):
    from gaworld.cognition.implicit_learning import ImplicitLearningPlugin
    from gaworld.kernel import build_kernel

    sim = build_kernel(
        {
            "implicit_learning": {
                "enabled": True,
                "version": version,
                "apply_bias": apply_bias,
                "interruption_probability": probability,
            },
            "random_seed": 42,
            "records": {"output_dir": str(folder)},
        },
        load_entry_points=False,
    )
    ImplicitLearningPlugin().setup(sim)
    return sim


def tick(sim, agent, activity, day, seed):
    from gaworld.cognition.implicit_learning import OPTIONS
    from gaworld.sim._stages import StepScope, builtin_stages

    # A private CLI process reproduces the production picker's global RNG draws
    # independently of arm order. Both members of a pair start at the same draw.
    random.seed(f"meeting-v1/{seed}/{agent['id']}/{day}")
    sim.clock.start_day(day)
    sim.clock.advance("10:00", 0)
    scope = StepScope(
        actions={agent["id"]: {activity: list(OPTIONS)}},
        hook_bus=sim.bus,
        day=day,
        time_str=sim.clock.time_str,
        step_minutes=30,
    )
    row = {"scheduled_activity": activity}
    builtin_stages(scope)["select_action"](agent, row, sim)
    return row


def train(agents, out, *, version=1):
    from gaworld.cognition.implicit_learning import SPEAK

    frozen = {}
    for arm, probability in ARMS.items():
        sim = kernel(out / "training" / arm, probability, version=version)
        # Assigned turns equalize exposure; probe kernels have no action override.
        sim.bus.on("action.selected", lambda _proposal, _ctx: SPEAK)
        frozen[arm] = deepcopy(agents)
        try:
            for day in range(1, EXPOSURES + 1):
                for agent in frozen[arm]:
                    tick(sim, agent, SCENARIOS["meeting"], day, seed=0)
                    if agent["ext"]["implicit_learning"]["feedback"] != arm:
                        raise RuntimeError("Assigned meeting feedback was not delivered")
        finally:
            sim.recorder.close()
    write_json(out / "trained.json", frozen)
    return frozen


def probe(frozen, out, seeds):
    rows = []
    for seed in range(seeds):
        for scenario, activity in SCENARIOS.items():
            sims = {
                arm: kernel(
                    out / "probes" / str(seed) / scenario / arm, 0.5, apply_bias=scenario != "ablation"
                )
                for arm in ARMS
            }
            try:
                for heard, interrupted in zip(frozen["heard"], frozen["interrupted"], strict=True):
                    row = {"seed": seed, "agent_id": heard["id"], "scenario": scenario}
                    scores = {}
                    for arm, agent in (("heard", heard), ("interrupted", interrupted)):
                        result = tick(sims[arm], deepcopy(agent), activity, EXPOSURES + 1, seed)
                        row[arm] = result["_act"]
                        scores[arm] = result["_action_meta"]["scores"]
                    row["equal_scores"] = scores["heard"] == scores["interrupted"]
                    rows.append(row)
            finally:
                for sim in sims.values():
                    sim.recorder.close()
    with (out / "decisions.jsonl").open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    return rows


def summarize(rows):
    from gaworld.cognition.implicit_learning import SPEAK
    from gaworld.parallel.causal import bootstrap_ci

    results = {}
    for scenario in SCENARIOS:
        trials = [r for r in rows if r["scenario"] == scenario]
        by_resident = defaultdict(list)
        for r in trials:
            by_resident[r["agent_id"]].append(int(r["interrupted"] == SPEAK) - int(r["heard"] == SPEAK))
        effects = np.array([np.mean(values) for values in by_resident.values()])
        lo, hi, _se = bootstrap_ci(effects, np.random.default_rng(42))
        results[scenario] = {
            **{f"{arm}_count": sum(r[arm] == SPEAK for r in trials) for arm in ARMS},
            "pairs": len(trials),
            "effect": float(effects.mean()),
            "resident_bootstrap_ci95": [lo, hi],
            "action_mismatches": sum(r["heard"] != r["interrupted"] for r in trials),
            "score_mismatches": sum(not r["equal_scores"] for r in trials),
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="new experiment directory")
    parser.add_argument("--seeds", type=int, default=16, help="paired choice seeds starting at zero")
    parser.add_argument("--protocol", choices=("meeting-v1", "social-v2"), default="meeting-v1")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    # Configure before importing simulation modules: legacy memory paths bind at import time.
    os.environ["GAWORLD_IGNORE_LOCAL_CONFIG"] = "1"
    os.environ.pop("GAWORLD_RESEARCH_FROZEN_CONFIG", None)
    os.environ["GAWORLD_CONFIG_OVERRIDES"] = json.dumps(
        {"stateful": False, "environment_config_path": "", "vector_db_path": str(out / "empty-memory.sqlite")}
    )
    agents, hashes = roster(out)
    if args.protocol == "social-v2":
        from gaworld.sim.social_experiment import run

        summary = run(out, agents, hashes, args.seeds)
        write_json(out / "summary.json", summary)
        print(f"social-v2 passed={summary['passed']}  {out / 'summary.json'}")
        return 0 if summary["passed"] else 1
    frozen = train(agents, out)
    results = summarize(probe(frozen, out, args.seeds))
    passed = results["meeting"]["resident_bootstrap_ci95"][1] < 0 and all(
        results[s]["action_mismatches"] == results[s]["score_mismatches"] == 0 for s in ("lunch", "ablation")
    )
    summary = {
        "protocol": "meeting-v1",
        "residents": len(agents),
        "paired_seeds": list(range(args.seeds)),
        "training_turns_per_resident": EXPOSURES,
        "input_sha256": hashes,
        "scenarios": results,
        "passed": passed,
    }
    write_json(out / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
