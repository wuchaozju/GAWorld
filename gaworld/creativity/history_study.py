"""One year of repeated exposure, six months back to ordinary conditions, two blind assessments."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

from gaworld.creativity.experience_history import ARMS, RULES, START, WAVES, Row, describe, simulate
from gaworld.creativity.experiment import read, save
from gaworld.creativity.position import HIGH_MIN, LOW_MAX, administer, protocol
from gaworld.kernel.filelock import file_lock


def sample(cases: list[Row], seed: int, per_group: int) -> list[int]:
    rng = random.Random(seed)
    strata: list[list[int]] = [[], [], []]
    for c in cases:
        if c["world"] == "original":
            index = 0 if c["degree"] <= LOW_MAX else 2 if c["degree"] >= HIGH_MIN else 1
            strata[index].append(c["agent_id"])
    if per_group < 1 or min(map(len, strata)) < per_group:
        raise ValueError("每层抽样人数应在有效范围内")
    return [i for ids in strata for i in rng.sample(sorted(ids), per_group)]


def expand(plan: Row, paths: list[Row]) -> list[Row]:
    profiles = {c["agent_id"]: c for c in plan["origins"]}
    cases = []
    for path in paths:
        i = path["agent_id"]
        if i not in profiles:
            continue
        arm = path["arm"]
        for month in WAVES:
            cases.append(
                {
                    "world": f"{arm}-{month}",
                    "agent_id": i,
                    "arm": arm,
                    "month": month,
                    "degree": profiles[i]["degree"],
                    "profile": describe(profiles[i]["profile"], path["months"][:month]),
                }
            )
    random.Random(plan["seed"] + 101).shuffle(cases)
    return cases


def prepare(
    population: Path, provider: str | None, seed: int, per_group: int, out: Path
) -> tuple[Row, list[Row]]:
    base = protocol(population, provider, seed)
    selected = sample(base["cases"], seed, per_group)
    paths = simulate(read(population), seed, out)
    plan = {k: v for k, v in base.items() if k not in {"pairs", "cases", "test", "secondary", "version"}}
    plan.update(
        study="experience-history-v1",
        start=START.isoformat(),
        arms=list(ARMS),
        waves=list(WAVES),
        rules=RULES,
        exposure_months=12,
        ordinary_followup_months=6,
        sampled_per_degree_stratum=per_group,
        origins=sorted(
            [r for r in base["cases"] if r["world"] == "original" and r["agent_id"] in selected],
            key=lambda r: r["agent_id"],
        ),
        test="Four M12 within-resident contrasts vs control. Two-sided sign flips, Holm FWER .05. Resample residents for marginal 95% percentile CIs.",
        secondary="M18, change in contrasts, subscales and cabinet results exploratory. All three tasks receive equal opportunity in all conditions.",
        trajectories_sha256=hashlib.sha256(json.dumps(paths, sort_keys=True).encode()).hexdigest(),
    )
    plan["cases"] = expand(plan, paths)
    return plan, paths


def run(
    out: Path,
    population: Path | None,
    provider: str | None,
    seed: int,
    per_group: int,
    workers: int,
    replay: bool,
) -> None:
    frozen = out / "protocol.json"
    traces = out / "trajectories.json"
    if replay:
        plan = read(frozen)
        paths = read(traces)
        digest = hashlib.sha256(json.dumps(paths, sort_keys=True).encode()).hexdigest()
        if digest != plan["trajectories_sha256"] or expand(plan, paths) != plan["cases"]:
            raise ValueError("保存的轨迹或测量输入不匹配")
        if population is not None and (
            hashlib.sha256(population.read_bytes()).hexdigest() != plan["sha256"]
            or simulate(read(population), plan["seed"], out) != paths
        ):
            raise ValueError("初始人口或月度轨迹复核失败")
    else:
        if population is None:
            raise ValueError("首次运行需要提供人口文件")
        plan, paths = prepare(population, provider, seed, per_group, out)
        if frozen.exists() and read(frozen) != plan:
            raise ValueError("协议已有变化，请使用空目录")
        if traces.exists() and read(traces) != paths:
            raise ValueError("已有不同的月度轨迹")
        if not traces.exists():
            save(traces, paths)
    print(f"{len(paths)} histories; {len(plan['cases'])} assessments", flush=True)
    rows = administer(out, plan, workers, replay)

    from gaworld.creativity.history_stats import summarize

    summary = summarize(rows, plan["seed"])
    for name, obj in (("rows", rows), ("summary", summary)):
        file = out / f"{name}.json"
        if replay:
            if read(file) != obj:
                raise ValueError(f"离线重放不一致 {name}")
        else:
            save(file, obj)
    print("Offline verification passed" if replay else "Assessments complete")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--population", type=Path)
    parser.add_argument("--seed", type=int, default=7313)
    parser.add_argument("--per-group", type=int, default=8)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    parser.add_argument("--provider")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    with file_lock(str(args.output / "run.lock"), blocking=False):
        run(args.output, args.population, args.provider, args.seed, args.per_group, args.workers, args.replay)


if __name__ == "__main__":
    main()
