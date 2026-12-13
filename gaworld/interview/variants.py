"""Independent open-question variants for the same saved resident and branch.

The first wording anchors recall. A seeded cyclic schedule balances wording
positions within each branch and rotates them on each repetition. Every call
uses a prebuilt prompt. No answer ever goes back into the prompt or simulator.
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path
from typing import Any

from gaworld.interview.schema import MAX_RESPONDENTS, Question, normalize_questions
from gaworld.interview.variant_source import digest, freeze_branch, mask


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[\w-][\w.:-]{0,79}", value):
        raise ValueError("expected a nonempty identifier")
    return value


def _spec(path: Path) -> tuple[dict[str, Any], Path, dict[str, Path]]:
    from gaworld.city.bundle import city_root

    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("expected an interview specification object")
    city = _identifier(data["city"])
    bundle = (path.parent / data["city_path"] if data.get("city_path") else city_root() / city).resolve()
    if json.loads((bundle / "city.json").read_bytes()).get("slug", bundle.name) != city:
        raise ValueError("city_path does not match city")
    branches = {_identifier(b["id"]): (path.parent / b["path"]).resolve() for b in data["branches"]}
    if not branches or len(set(branches.values())) != len(branches) or len(branches) != len(data["branches"]):
        raise ValueError("branches must have distinct IDs and paths")
    if any(root.parent.name == "worlds" and root.name != key for key, root in branches.items()):
        raise ValueError("branch ID differs from archived world directory")
    ids = data["residents"]
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= MAX_RESPONDENTS
        or any(type(i) is not int or i < 1 for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("residents must be distinct positive integer IDs")
    questions = normalize_questions(data["questions"])
    if (
        len(questions) < 2
        or not isinstance(data["questions"], list)
        or len({q.id for q in questions}) != len(questions)
        or len({q.text for q in questions}) != len(questions)
        or any(
            q.kind != "open" or q.attachments or q.id != _identifier(raw["id"]) or q.text != raw["text"]
            for q, raw in zip(questions, data["questions"], strict=True)
        )
    ):
        raise ValueError("supply distinct open questions with unique IDs and unpadded text")
    repeats = data.get("repetitions", 1)
    seed = data.get("seed", 0)
    sampling_seed = data.get("sampling_seed")
    if (
        type(repeats) is not int
        or repeats < 1
        or type(seed) is not int
        or (sampling_seed is not None and type(sampling_seed) is not int)
    ):
        raise ValueError("expected positive repetitions and integer seeds")
    return (
        {
            "schema": "gaworld.interview.variants.v1",
            "city": city,
            "provider": _identifier(data["provider"]),
            "residents": ids,
            "questions": [{"id": q.id, "text": q.text} for q in questions],
            "repetitions": repeats,
            "previous_choice": _identifier(data["previous_choice"]) if data.get("previous_choice") else "",
            "seed": seed,
            "sampling_seed": sampling_seed,
            "temperature": 0.5,
            "max_tokens": 4096,
        },
        bundle,
        branches,
    )


def _plan(spec: dict[str, Any], bundle: Path, branches: dict[str, Path]) -> tuple[list, dict, dict]:
    contexts = []
    prompts = {}
    names = {}
    rng = random.Random(spec["seed"])
    keys = [q["id"] for q in spec["questions"]]
    offset = rng.randrange(len(keys))
    for branch, root in branches.items():
        frozen = freeze_branch(root, bundle, spec)
        names.update(frozen["names"])
        group = frozen["contexts"]
        if [c["resident"] for c in group] != spec["residents"]:
            raise ValueError("reconstructed resident IDs differ from the requested sample")
        rng.shuffle(group)
        for context in group:
            private = context.pop("prompts")
            prompts[branch, context["resident"]] = private
            answers = []
            for repeat in range(spec["repetitions"]):
                start = (offset + repeat) % len(keys)
                for order, key in enumerate(keys[start:] + keys[:start], 1):
                    answers.append(
                        {
                            "question_id": key,
                            "repetition": repeat + 1,
                            "order": order,
                            "prompt_sha256": digest(private[key]),
                            "text": "",
                            "reply_sha256": "",
                            "error": "",
                        }
                    )
            contexts.append(dict(context, branch=branch, answers=answers))
            offset += 1
    return contexts, prompts, names


def _collect(result: dict[str, Any], prompts: dict, names: dict) -> None:
    from gaworld.interview.prompt import parse_answer
    from gaworld.llm.providers import call_llm

    questions = {q["id"]: Question(**q) for q in result["questions"]}
    count = len(questions)
    for repeat in range(result["repetitions"]):
        for context in result["contexts"]:
            resident = context["resident"]
            for row in context["answers"][repeat * count : (repeat + 1) * count]:
                prompt = prompts[context["branch"], resident][row["question_id"]]
                seed = result["sampling_seed"]
                try:
                    raw = call_llm(
                        prompt,
                        task="interview",
                        agent_id=resident,
                        provider=result["provider"],
                        allow_fallback=False,
                        temperature=result["temperature"],
                        max_tokens=result["max_tokens"],
                        seed=seed + repeat if seed is not None else None,
                    )
                    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S | re.I).strip()
                    text = parse_answer(raw, questions[row["question_id"]]).text.strip()
                    if not text or "<think>" in raw.lower() or "【回答要求】" in raw or prompt in text:
                        raise ValueError("invalid answer")
                except Exception:
                    # Provider exceptions may contain raw prompts and credentials.
                    row["error"] = "request_failed_or_invalid_reply"
                    return
                row["text"] = mask(text, names)
                row["reply_sha256"] = digest(row["text"])


def _verify(plan: dict[str, Any], saved: dict[str, Any]) -> None:
    """Check the saved schedule, sources, prompt digests and complete replies without a model."""
    if not isinstance(saved, dict):
        raise ValueError("expected a variants result object")
    mode = saved.get("mode")
    if mode not in ("live", "preview"):
        raise ValueError("invalid variants mode")
    plan["mode"] = mode
    if mode == "live":
        if not isinstance(saved["model"], str) or not saved["model"]:
            raise ValueError("missing model alias")
        plan["model"] = saved["model"]
        for expected, actual in zip(plan["contexts"], saved["contexts"], strict=True):
            for row, reply in zip(expected["answers"], actual["answers"], strict=True):
                if not isinstance(reply["text"], str) or not reply["text"].strip():
                    raise ValueError("incomplete answers")
                row.update(text=reply["text"], reply_sha256=digest(reply["text"]))
    # Numeric coercion in Python equality makes True compare equal to 1.
    if json.dumps(plan, sort_keys=True, allow_nan=False) != json.dumps(
        saved, sort_keys=True, allow_nan=False
    ):
        raise ValueError("source, schedule, prompt or answer digest mismatch")


def run_variants(
    spec_path: Path, output: Path | None = None, *, live: bool = False, verify: Path | None = None
) -> dict[str, Any]:
    """Perform all reconstruction checks before spending a single model call."""
    spec, bundle, branches = _spec(spec_path.resolve())
    if verify is not None:
        if output is not None or live:
            raise ValueError("--verify cannot be combined with --out or --live")
    else:
        if not output or output.exists() or output.is_symlink():
            raise ValueError("--out must name a new directory")
        output = output.resolve()
        if any(output.is_relative_to(root) for root in [bundle, *branches.values()]):
            raise ValueError("--out must be outside the city and source branches")
    contexts, prompts, names = _plan(spec, bundle, branches)
    result = dict(spec, mode="live" if live else "preview", model="", contexts=contexts)
    if verify is not None:
        _verify(result, json.loads(verify.read_bytes()))
        return result
    if live:
        from gaworld.llm.providers import available_providers

        models = {p["name"]: p["model"] for p in available_providers()}
        if not models.get(spec["provider"]):
            raise ValueError("provider and model must be configured")
        result["model"] = models[spec["provider"]]
    assert output is not None
    output.mkdir(mode=0o700, parents=True)
    with (output / "results.json").open("x", encoding="utf-8") as handle:
        if live:
            _collect(result, prompts, names)
        json.dump(result, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    if any(row["error"] for c in contexts for row in c["answers"]):
        raise ValueError("interview stopped at a failed reply, incomplete results saved")
    return result
