"""Paired live-model cabinet workshop, with per-call evidence and independent held-out scoring."""

from __future__ import annotations

import argparse
import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from gaworld.creativity.cabinet import ORIGINAL, event_tape
from gaworld.creativity.workshop import ARMS, heldout, incumbent, submit, try_version
from gaworld.kernel.filelock import file_lock
from gaworld.work import project_methods

RESIDENTS = (2, 3, 4, 25, 31, 32)
DATA = Path(__file__).resolve().parents[2] / "data" / "hangzhou_profiles_with_names.md"


def save(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def scored(author, arm, trials, seed):
    policy = incumbent(trials)
    hidden = heldout(policy, seed)
    reference = heldout(ORIGINAL, seed)
    # Identical operational behavior on both hidden tapes counts once, even if the label differs.
    signature = json.dumps(
        [
            [[r["cue"], r["visits"], r["seconds"]] for r in result["searches"]]
            + [[r["op"], r["wait"], r["seconds"]] for r in result["transactions"]]
            for result in hidden.values()
        ],
        ensure_ascii=False,
    )
    return {
        "agent_id": author,
        "arm": arm,
        "trials": trials,
        "policy": policy,
        "hidden_results": hidden,
        "signature": signature,
        "effective": all(v["total_seconds"] < reference[k]["total_seconds"] for k, v in hidden.items()),
        "search_count": sum(len(v["searches"]) for v in hidden.values()),
        "transactions": sum(len(v["transactions"]) for v in hidden.values()),
        **{
            key: sum(v[key] for v in hidden.values())
            for key in ("search_seconds", "handling_seconds", "total_seconds")
        },
    }


def summarize(rows):
    ids = sorted({r["agent_id"] for r in rows})
    by_key = {(r["agent_id"], r["arm"]): r for r in rows}
    if not ids or len(by_key) != len(rows) or set(by_key) != {(i, a) for i in ids for a in ARMS}:
        raise ValueError("三组必须包含同一批居民，且每位居民每组恰好一份结果")
    arms, paired = {}, {}
    for arm in ARMS:
        group = [by_key[i, arm] for i in ids]
        arms[arm] = {
            "residents": len(group),
            "seconds_per_search": sum(r["search_seconds"] for r in group)
            / sum(r["search_count"] for r in group),
            "seconds_per_transaction": sum(r["handling_seconds"] for r in group)
            / sum(r["transactions"] for r in group),
            "mean_total_seconds": mean(r["total_seconds"] for r in group),
            "effective": sum(r["effective"] for r in group),
            "distinct_effective": len({r["signature"] for r in group if r["effective"]}),
        }
        if arm != "creativity":
            differences = [
                by_key[i, "creativity"]["total_seconds"] - by_key[i, arm]["total_seconds"] for i in ids
            ]
            paired[arm] = {
                "differences_seconds": differences,
                "mean_difference_seconds": mean(differences),
                "wins": sum(d < 0 for d in differences),
                "ties": differences.count(0),
                "losses": sum(d > 0 for d in differences),
            }
    return {"residents": ids, "arms": arms, "paired": paired}


def cell(author, arm, methods, model, seed):
    trials = []
    for _ in range(2):
        proposal = submit(arm, methods, trials, model)
        trials.append(try_version(proposal, trials, seed))
    return scored(author, arm, trials, seed + 1000)


class RecordedModel:
    """Keep completed calls for exact replay, including after an interrupted cell."""

    def __init__(self, folder, provider, seed, agent_id):
        self.folder = folder
        self.folder.mkdir(exist_ok=True)
        self.count = 0
        self.provider = provider
        self.seed = seed
        self.agent_id = agent_id

    def __call__(self, prompt):
        from gaworld.llm.providers import call_llm

        self.count += 1
        path = self.folder / f"call-{self.count}.json"
        if path.exists():
            saved = read(path)
            if saved["prompt"] != prompt:
                raise RuntimeError(f"已冻结的输入有变，请使用新的输出目录 {path}")
            return saved["answer"]
        answer = call_llm(
            prompt,
            task="resident_creativity",
            agent_id=self.agent_id,
            provider=self.provider,
            temperature=0.4,
            seed=self.seed + self.count,
            max_tokens=1900,
            allow_fallback=False,
        )
        save(path, {"prompt": prompt, "answer": answer})
        return answer


def run(out, provider, seed, demo, workers):
    from gaworld.llm.providers import available_providers, resolve_provider
    from gaworld.sim.agent_setup import load_profile_from_md

    provider = resolve_provider(task="resident_creativity", provider=provider)
    spec = next((v for v in available_providers() if v["name"] == provider), None)
    if spec is None:
        raise ValueError(f"未配置工具柜实验使用的模型提供商 {provider}")
    ids = (5,) if demo else RESIDENTS
    out.mkdir(parents=True, exist_ok=True)
    profiles = {str(i): load_profile_from_md(i, str(DATA)) for i in ids}
    protocol = {
        "version": 1,
        "demo": demo,
        "residents": ids,
        "provider": provider,
        "model": spec["model"],
        "backend_type": spec["type"],
        "event_seed": seed,
        "model_seed_requested": seed,
        "rounds": 2,
        "minutes_per_round": 15,
        "calls_per_round": 3,
        "max_output_tokens_per_call": 1900,
        "sampling_temperature_requested": 0.4,
        "primary_outcome": "sum of held-out search and handling seconds",
        "malformed_submission": "charged opportunity; retain incumbent and report parse failure",
        "keep_rule": "strictly smaller public total seconds than incumbent; ties remain with incumbent",
        "effective_rule": "strictly smaller than an unmarked cabinet on BOTH held-out scenes",
        "tapes": {
            s: event_tape(s, seed if s == "ordinary" else seed + 1000)
            for s in ("ordinary", "transfer", "rush")
        },
        "profiles": profiles,
    }
    manifest = out / "protocol.json"
    if manifest.exists() and read(manifest) != json.loads(json.dumps(protocol)):
        raise ValueError("输出目录已用于其他协议")
    save(manifest, protocol)

    def extract(i):
        model = RecordedModel(out / f"experience-{i}", provider, seed, i)
        return i, project_methods.repertoire(profiles[str(i)], model)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        methods = dict(pool.map(extract, ids))
    save(out / "methods.json", methods)
    jobs = [(i, arm, i) for i in ids for arm in (("creativity",) if demo else ARMS)]
    random.Random(seed).shuffle(jobs)
    if not demo:
        a, b = ids[:2]
        jobs.extend([(a, "creativity", b), (b, "creativity", a)])

    def execute(job):
        i, arm, source = job
        suffix = "" if source == i else f"-swap-{source}"
        folder = out / f"{arm}-{i}{suffix}"
        model = RecordedModel(folder, provider, seed, i)
        row = cell(i, arm, methods[source], model, seed)
        row.update(source_resident=source, calls=model.count)
        save(folder / "result.json", row)
        print(f"{folder.name}: {model.count} calls, held-out {row['total_seconds']}s", flush=True)
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(execute, jobs))
    if demo:
        return
    paired = [r for r in rows if r["source_resident"] == r["agent_id"]]
    summary = summarize(paired)
    summary["experience_swap"] = [
        {
            "agent_id": r["agent_id"],
            "source_resident": r["source_resident"],
            "policy": r["policy"],
            "original_policy": next(
                p["policy"] for p in paired if p["agent_id"] == r["agent_id"] and p["arm"] == "creativity"
            ),
            "total_seconds": r["total_seconds"],
        }
        for r in rows
        if r["source_resident"] != r["agent_id"]
    ]
    save(out / "summary.json", summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--provider")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    with file_lock(str(args.output / "run.lock"), blocking=False):
        run(args.output, args.provider, args.seed, args.demo, args.workers)


if __name__ == "__main__":
    main()
