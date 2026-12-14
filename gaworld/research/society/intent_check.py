"""Paired day-one intent check. Does an explicit opt-in change founding decisions?"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from gaworld.research.society.natural import OPTIONS, LocalModel, read, write

QUESTION = (
    "先根据这位居民的日常安排和经历决定今天是否办理一项组织事务。"
    "打算办理则将 participate 填为 true，照常生活不办理则填 false。"
    "两者都允许。今天能办理的事务见下方。只回答这个决定。"
)
SCHEMA = {
    "type": "object",
    "properties": {"participate": {"type": "boolean"}},
    "required": ["participate"],
}


def question(prompt, menu, instruction):
    prefix, sep, _ = prompt.partition(instruction)
    state, split, remainder = prefix.partition("请只输出 JSON")
    _, supplement, perception = remainder.partition("【补充感知】")
    if not (sep and split and supplement):
        raise ValueError("unrecognized daily prompt")
    return (
        state
        + supplement
        + perception
        + QUESTION
        + "\n【可执行动作】\n"
        + json.dumps(menu, ensure_ascii=False)
    )


def check(source, out, model):
    protocol = read(source / "protocol.json")
    if model.identity["digest"] != protocol["model"]["digest"] or protocol["options"] != OPTIONS:
        raise ValueError("model or decoding options changed")
    out.mkdir(parents=True)
    write(
        out / "design.json",
        {
            "scope": "post hoc paired day 1 with explicit binary intent, before any organizational action",
            "question": QUESTION,
            "schema": SCHEMA,
            "seeds": protocol["seeds"],
            "residents": protocol["residents"],
            "options": OPTIONS,
            "model": model.identity,
            "note": "Only founding is available. No command is submitted. A changed prompt and response format are tested together.",
        },
    )
    pairs = []
    for seed in protocol["seeds"]:
        for n in protocol["residents"]:
            path = Path(str(seed)) / "calls" / f"0001-{n:04}.json"
            original = read(source / path)
            menu = original["menu"]
            if (
                original["day"] != 1
                or original["agent_id"] != n
                or not menu
                or not all(a.startswith("org:found:") for a in menu)
            ):
                raise ValueError(f"not a founding-only opportunity: {path}")
            before = json.loads(original["response"])["selected_action"]
            if before not in ["", *menu]:
                raise ValueError("invalid baseline action")
            # Preserve the complete resident state, perceptions and ordering. No extra life event.
            prompt = question(original["prompt"], menu, protocol["instruction"])
            result = model.generate(prompt, SCHEMA, original["seed"])
            decision = json.loads(result["response"])["participate"]
            if type(decision) is not bool:
                raise ValueError("invalid intent")
            row = {
                "seed": seed,
                "agent_id": n,
                "source": str(path),
                "before": bool(before),
                "after": decision,
            }
            write(
                out / f"{seed}-{n}.json", {**row, "model_seed": original["seed"], "prompt": prompt, **result}
            )
            pairs.append(row)
            print(seed, n, bool(before), decision, flush=True)
    write(out / "pairs.json", pairs)
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    check(args.source, args.out, LocalModel(read(args.source / "protocol.json")["model"]["name"]))


if __name__ == "__main__":
    main()
