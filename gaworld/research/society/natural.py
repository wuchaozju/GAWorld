"""Run a small, isolated resident-led field of organizations with a local Ollama model."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
from pathlib import Path

from gaworld.economy.plugin import EconomyPlugin
from gaworld.kernel import build_kernel
from gaworld.organizations.plugin import OrganizationsPlugin
from gaworld.settings.organizations import organizations_settings
from gaworld.sim.agent_setup import build_agent, load_profile_from_md
from gaworld.sim.agents_loader import parse_profile
from gaworld.sim.longrun import simulate_agent_day
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start, settle_digest

DATA = Path(__file__).resolve().parents[3] / "data"
FILES = ("hangzhou_agents_state_init.csv", "hangzhou_profiles_with_names.md", "citymap.md")
TRAITS = ("job", "daily_life", "personality", "values")
OPTIONS = {"num_ctx": 8192, "num_predict": 320, "temperature": 0.65}
INSTRUCTION = (
    "照自己的日常安排、经历和意愿度过今天。照常生活、不办理任何事务也是完整的一天，"
    "这时 selected_action 填空字符串。只有本人今天确实打算办理才选一项，"
    "受理情况看之后的实际通知，不能预设结果。只填简报、记忆、情绪与压力变化和所选动作。"
)
MEASURES = {
    "formation": "charter formed with at least three voluntary signers including founder",
    "faction": "active issue group with at least two distinct members at a day boundary",
    "norm": "plugin norms_daily.norm, 3-day window, at least two actors, 67% of members and net backing",
    "leadership": "HHI among open organizations when at least two exist; report concurrent offices separately",
    "split": "executed split agreement with a recorded successor",
    "censoring": "one final settlement without decisions; retain unfinished business as open",
}


def write(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def roster(size, seed):
    import pandas as pd

    csv, md, city_map = (DATA / name for name in FILES)
    df = pd.read_csv(csv).fillna("")
    eligible = []
    for row in df.itertuples():
        profile = parse_profile(load_profile_from_md(row.id, str(md)))
        if (
            row.name == profile["name"]
            and min(int(row.age), int(profile["age"])) >= 18
            and all(profile.get(k) and "待补充" not in profile[k] for k in TRAITS)
        ):
            eligible.append(row.id)
    if not 3 <= size <= len(eligible):
        raise ValueError(f"sample size must be between 3 and {len(eligible)}")
    ids = random.Random(seed).sample(eligible, size)
    people = []
    for i, n in enumerate(ids):
        person = build_agent(n, df, md_path=str(md), map_path=str(city_map), stateful=False)
        person["social_neighbors"] = [ids[i - 1], ids[(i + 1) % size]]
        people.append(person)
    return people, eligible


def config_at(root, seed):
    org = organizations_settings()["organizations"]
    org.update(enabled=True, output_dir=str(root / "organizations"))
    for key in ("governance", "founding", "participation", "agreements", "norms", "factions", "elections"):
        org[key]["enabled"] = True
    org["elections"].update(term_days=5, voting_days=2)
    return {
        "stateful": False,
        "random_seed": seed,
        "run_output_dir": str(root),
        "memory_dir": str(root / "memory"),
        "log_dir": str(root / "logs"),
        "records": {"output_dir": str(root / "records")},
        "economy": {"enabled": True, "output_dir": str(root / "economy"), "hours_per_step": 1.0},
        "organizations": org,
        "long_run": {
            "enabled": True,
            "unit": "day",
            "brief_llm": True,
            "randomness": 0,
            "brief_max_chars": 50,
        },
        "extensions": {"strict": True},
    }


def schema(menu):
    fields = {
        "brief": {"type": "string"},
        "memory": {"type": "string"},
        "state_changes": {
            "type": "object",
            "properties": {"emotion": {"type": "number"}, "stress": {"type": "number"}},
            "required": ["emotion", "stress"],
        },
        "selected_action": {"type": "string", "enum": ["", *menu]},
    }
    return {"type": "object", "properties": fields, "required": list(fields)}


class LocalModel:
    def __init__(self, name):
        import requests

        self.session = requests.Session()
        self.session.trust_env = False
        self.name = name
        tags = self.post_or_get("tags")["models"]
        self.identity = next(m for m in tags if m["name"] == name)

    def post_or_get(self, endpoint, body=None):
        response = self.session.request(
            "GET" if body is None else "POST",
            "http://127.0.0.1:11434/api/" + endpoint,
            json=body,
            timeout=180,
            allow_redirects=False,
        )
        response.raise_for_status()
        return response.json()

    def __call__(self, prompt, menu, seed):
        return self.generate(prompt, schema(menu), seed)

    def generate(self, prompt, response_format, seed):
        result = self.post_or_get(
            "generate",
            {
                "model": self.name,
                "prompt": prompt,
                "format": response_format,
                "stream": False,
                "think": False,
                "options": dict(OPTIONS, seed=seed),
            },
        )
        if (
            result["done_reason"] != "stop"
            or result["prompt_eval_count"] + OPTIONS["num_predict"] >= OPTIONS["num_ctx"]
        ):
            raise ValueError("incomplete generation or insufficient context")
        return {
            k: result[k] for k in ("model", "response", "prompt_eval_count", "eval_count", "total_duration")
        }


def decide(person, day, common, bus, root, model):
    n = person["id"]
    cfg = common["config"]
    seed = random.Random(f"{cfg['random_seed']}:{day}:{n}").randrange(2**31)
    menu = bus.collect("action.candidates", agent=person, day=day, activity="自由活动")
    random.Random(seed).shuffle(menu)
    sections = bus.collect("fast_forward.perception.sections", agent=person, day=day)
    bio = f"{person['age']}岁，" + " ".join(person[k] for k in TRAITS)
    record = {"day": day, "agent_id": n, "seed": seed, "menu": menu}
    errors = []

    def answer(prompt, **kwargs):
        try:
            result = model(prompt, menu, seed)
            record.update(prompt=prompt, **result)
            write(root / "calls" / f"{day:04}-{n:04}.json", record)
            return result["response"]
        except Exception as exc:
            errors.append(exc)
            raise

    digest = simulate_agent_day(
        person,
        day=day,
        day_desc="周" + "一二三四五六日"[(day - 1) % 7],
        base_schedule=[],
        agents_by_id=common["agents_by_id"],
        config=cfg,
        llm_fn=answer,
        rng=random.Random(seed),
        perception_sections=[bio, *sections, INSTRUCTION],
        action_candidates=menu,
    )
    if errors:
        raise errors[0]
    parsed = json.loads(record["response"])
    action = parsed["selected_action"]
    if (
        not str(parsed["brief"]).strip()
        or digest.get("fallback")
        or action not in ["", *menu]
        or action != digest.get("selected_action", "")
    ):
        raise ValueError(f"unusable digest on day {day}, resident {n}")
    return digest


def simulate(root, initial, seed, days, model, *, reverse_last_batch=False):
    root.mkdir()
    (root / "calls").mkdir()
    people = copy.deepcopy(initial)
    by_id = {p["id"]: p for p in people}
    cfg = config_at(root, seed)
    write(root / "config.json", cfg)
    ctx = build_kernel(cfg, load_entry_points=False)
    ctx.set_agents(people)
    EconomyPlugin().setup(ctx)
    org = OrganizationsPlugin()
    org.setup(ctx)
    common = {"config": cfg, "agents": people, "agents_by_id": by_id, "extension_state": {}}
    bus = ctx.bus
    try:
        errors = bus.emit("on_simulation_start", day=1, **common)
        if errors:
            raise RuntimeError(errors)
        svc = ctx.plugin_state("organizations")["service"]
        if svc.store.commands() or svc.store.list_organizations():
            raise ValueError("expected an empty world")
        for day in range(1, days + 2):
            ctx.clock.start_day(day)
            boundary = DayBoundary.coarse_chunk(chunk_end=day, chunk_days=1, period_end=True)
            emit_day_start(bus, boundary.opening(), **common)
            if day <= days:
                # No resident sees a same-day peer's uncommitted decision.
                decisions = [(p, decide(p, day, common, bus, root, model)) for p in people]
                submissions = reversed(decisions) if day == days and reverse_last_batch else decisions
                for person, digest in submissions:
                    action = digest.get("selected_action", "")
                    if action:
                        bus.emit(
                            "action.executed", agent=person, action=action, day=day, time_str="fast_forward"
                        )
                for person, digest in decisions:
                    settlement = settle_digest(
                        person,
                        digest,
                        boundary=boundary,
                        unit="day",
                        config=cfg,
                        agents_by_id=by_id,
                        jitter=False,
                        decay=False,
                        persist_memory=False,
                    )
                    person["memory"].extend(settlement.memory_lines)
            emit_day_end(bus, boundary, **common)
            write(
                root / f"day-{day}.json",
                dict(
                    day=day,
                    charters=svc.store.rows("charters"),
                    commands=svc.store.commands(),
                    **svc.snapshot(),
                ),
            )
            print(
                f"seed {seed} day {day}  commands {len(svc.store.commands())}  organizations {len(svc.store.list_organizations())}",
                flush=True,
            )
        errors = bus.emit("on_simulation_end", day=days + 1, **common)
        if errors:
            raise RuntimeError(errors)
    finally:
        org.teardown(ctx)
        ctx.recorder.close()


def run(out, model, *, size=8, days=10, seeds=(20261213, 20261214), roster_seed=20261213):
    if days < 1 or not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("provide positive days and unique seeds")
    people, eligible = roster(size, roster_seed)
    out = out.resolve()
    out.mkdir(parents=True)
    write(out / "roster.json", people)
    write(
        out / "protocol.json",
        {
            "model": model.identity,
            "options": OPTIONS,
            "roster_seed": roster_seed,
            "eligible": eligible,
            "residents": [p["id"] for p in people],
            "seeds": seeds,
            "days": days,
            "measures": MEASURES,
            "contacts": "two adjacent residents in sampled ring",
            "instruction": INSTRUCTION,
            "organizations": config_at(Path("."), seeds[0])["organizations"],
            "sha256": {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in [*(DATA / name for name in FILES), Path(__file__), out / "roster.json"]
            },
        },
    )
    for seed in seeds:
        simulate(out / str(seed), people, seed, days, model)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default="gemma4:e4b")
    parser.add_argument("--size", type=int, default=8)
    parser.add_argument("--days", type=int, default=10)
    parser.add_argument("--seeds", type=int, nargs="+", default=[20261213, 20261214])
    args = parser.parse_args()
    run(args.out, LocalModel(args.model), size=args.size, days=args.days, seeds=args.seeds)


if __name__ == "__main__":
    main()
