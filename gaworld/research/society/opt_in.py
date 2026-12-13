"""Post-hoc paired sensitivity run with an explicit decision before the daily action menu."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from gaworld.research.society.intent_check import QUESTION, SCHEMA, question
from gaworld.research.society.natural import (
    INSTRUCTION,
    OPTIONS,
    LocalModel,
    config_at,
    read,
    simulate,
    write,
)


class OptIn:
    def __init__(self, model, cached):
        self.model = model
        self.cached = cached

    def __call__(self, prompt, menu, seed):
        probe = question(prompt, menu, INSTRUCTION)
        if seed in self.cached:
            first = self.cached.pop(seed)
            if first["prompt"] != probe:
                raise ValueError("changed day-one context")
            intent = {
                k: first[k]
                for k in ("model", "response", "prompt_eval_count", "eval_count", "total_duration")
            }
            reused = True
        else:
            intent = self.model.generate(probe, SCHEMA, seed)
            reused = False
        consent = json.loads(intent["response"])["participate"]
        if type(consent) is not bool:
            raise ValueError("missing explicit intent")
        actual = (
            prompt
            if consent
            else prompt.partition(INSTRUCTION)[0]
            + (
                "今天决定照常生活，不办理组织事务。根据日常安排写简报、记忆、情绪与压力变化，selected_action 留空。"
            )
        )
        result = self.model(actual, menu if consent else [], seed)
        if not consent and json.loads(result["response"])["selected_action"]:
            raise ValueError("action despite opting out")
        return {**result, "intent": {**intent, "prompt": probe, "reused": reused}, "digest_prompt": actual}


def paired(source, out, model):
    protocol = read(source / "protocol.json")
    roster = read(source / "roster.json")
    if hashlib.sha256((source / "roster.json").read_bytes()).hexdigest() != protocol["sha256"]["roster.json"]:
        raise ValueError("changed roster")
    if (
        model.identity["digest"] != protocol["model"]["digest"]
        or protocol["options"] != OPTIONS
        or protocol["instruction"] != INSTRUCTION
        or protocol["organizations"] != config_at(Path("."), 0)["organizations"]
    ):
        raise ValueError("changed protocol")
    design = read(source / "intent" / "design.json")
    if (
        design["question"] != QUESTION
        or design["schema"] != SCHEMA
        or design["model"]["digest"] != model.identity["digest"]
    ):
        raise ValueError("changed intent design")
    out = out.resolve()
    out.mkdir(parents=True)
    (out / "roster.json").write_bytes((source / "roster.json").read_bytes())
    protocol.update(
        arm="post_hoc_opt_in",
        question=QUESTION,
        condition="Ask before each digest. Declining removes the action menu; consent still permits no action. Reuse only identical paired day-one intent prompts.",
    )
    protocol["sha256"].update(
        {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                Path(__file__),
                Path(__file__).with_name("natural.py"),
                Path(__file__).with_name("intent_check.py"),
            )
        }
    )
    write(out / "protocol.json", protocol)
    for seed in protocol["seeds"]:
        cached = {}
        for n in protocol["residents"]:
            first = read(source / "intent" / f"{seed}-{n}.json")
            cached[first["model_seed"]] = first
        simulate(out / str(seed), roster, seed, protocol["days"], OptIn(model, cached))
        if cached:
            raise ValueError("unmatched paired observations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    paired(args.source, args.out, LocalModel(read(args.source / "protocol.json")["model"]["name"]))
