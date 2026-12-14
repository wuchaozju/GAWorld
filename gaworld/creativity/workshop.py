"""Two versioned resident project rounds, using the existing project formulation and transcription."""

from __future__ import annotations

import json

from gaworld.creativity.cabinet import ORIGINAL, evaluate, event_tape, validate
from gaworld.llm.parsing import first_json_object
from gaworld.work import project_methods

ARMS = ("baseline", "prompt", "creativity")
BRIEF = """你在社区工具柜值班，已经几次挨户找借出去的东西。想让大家用更少的总时间找到工具并办理交接。
大家有纸板、笔、名牌，一轮有15分钟。柜子可以用一块公共板(board，只容最后一条)、
一物一格(slots)、或一本逐条向前翻的日志(journal)。借出(borrow)、换手(handoff)、归还(give_back)
各可选择不记(skip)、标出在柜/在外(mark)、写当前持有人/在柜(name)、擦掉该项(clear)。
写名字比做标记慢，逐格操作要找格子，异地更新要绕路。没有可靠线索时大家先查柜子再逐户寻找。
做出一份可执行的 cabinet.json。四个字段 layout、borrow、handoff、give_back 都用上述英文取值。
草稿中写出完整四项及想解决的问题，誊写时保留取值。可保留现状。"""
TREATMENTS = {
    "baseline": "",
    "prompt": "想个新办法。",
    "creativity": "挑出眼前最值得改的一个麻烦。用亲身做过的操作想两种不同改法，比较代价，"
    "选一种试验，并写出来源及预期能观察到的变化。已经试过时，指出哪次具体交接或寻找与预期不符，"
    "由此修改必要的步骤，或者说明为何保留或放弃。",
}


def incumbent(trials):
    return next((r["policy"] for r in reversed(trials) if r["verdict"] == "keep"), ORIGINAL.copy())


def novelty(policy, trials, observed):
    """Compare executable rules with personal trials and locally available examples."""

    known = [ORIGINAL, *(trial["policy"] for trial in trials), *observed]
    proposed = _operations(policy)
    return {
        "new_to_resident": all(_operations(p) != proposed for p in known),
        "seen_on_neighbor_board": any(_operations(p) == proposed for p in observed),
    }


def _operations(rules):
    operations = tuple(rules[k] for k in ("borrow", "handoff", "give_back"))
    layout = rules["layout"] if any(op != "skip" for op in operations) else None
    return (layout, *operations)


def choose_idea(task, methods, trials, model):
    materials = {
        "现场": task["brief"],
        "经验（从1编号）": methods,
        "当前规程": incumbent(trials),
        "上次试用记录": trials[-1] if trials else None,
    }
    raw = model(
        "【构思】根据以下材料，提出操作上不同的两种可实施办法。每种写出来源编号（没有已有经验可填空，"
        "直接用眼前的材料演练）、想改变的现象，以及可执行的四字段规程。注意上次试用中具体的耗时或失败。"
        '输出 {"problem":"我注意到的具体问题","ideas":[{"idea":"做法与来源怎样相通","prediction":"可观察的预期",'
        '"source_ids":[1],"policy":{"layout":"…","borrow":"…","handoff":"…","give_back":"…"}},第二种]}。'
        + json.dumps(materials, ensure_ascii=False)
    )
    payload = first_json_object(raw)
    ideas, problem = payload.get("ideas"), payload.get("problem")
    if not isinstance(ideas, list) or len(ideas) != 2 or not isinstance(problem, str) or not problem.strip():
        raise ValueError("缺少工具柜问题或两种设想")
    for idea in ideas:
        if not isinstance(idea, dict) or not all(
            isinstance(idea.get(k), str) and idea[k].strip() for k in ("idea", "prediction")
        ):
            raise ValueError("设想缺少做法或预期")
        validate(idea.get("policy"))
        refs = idea.get("source_ids")
        if not isinstance(refs, list) or any(type(i) is not int or not 1 <= i <= len(methods) for i in refs):
            raise ValueError("设想引用了居民没有的经历")
    if _operations(ideas[0]["policy"]) == _operations(ideas[1]["policy"]):
        raise ValueError("两种设想执行的操作完全相同")
    decision = first_json_object(
        model(
            "【取舍】按当前情境、上次的实际反馈和自己的经验比较两种设想。"
            '先选定一个再试，不可预知试用结果。输出 {"pick":1或2,"reason":"为什么值得试，若有上轮记录指出促成取舍的观察"}。'
            + json.dumps({"材料": materials, "问题": problem, "设想": ideas}, ensure_ascii=False)
        )
    )
    pick, reason = decision.get("pick"), decision.get("reason")
    if type(pick) is not int or pick not in (1, 2) or not isinstance(reason, str) or not reason.strip():
        raise ValueError("缺少有效的试作选择")
    chosen = ideas[pick - 1]
    return {
        "basis": "creativity",
        "problem": problem,
        "ideas": ideas,
        "pick": pick,
        "reason": reason,
        "selected": [methods[i - 1] for i in chosen["source_ids"]],
        "draft": "将以下居民已选定的完整规程逐字誊写到 cabinet.json：" + json.dumps(chosen["policy"]),
    }


def propose(arm, methods, trials, model):
    task = {
        "brief": BRIEF + TREATMENTS[arm],
        "tests": {"标准": "同一批居民的寻找秒数加上所有交接额外秒数，越低越好"},
    }
    files = {"cabinet.json": json.dumps(incumbent(trials), ensure_ascii=False)}
    previous = None
    if trials:
        last = trials[-1]
        previous = {
            "log": json.dumps(last, ensure_ascii=False),
            "exit_code": 0,
            "changed_files": ["cabinet.json"],
        }
    plan = (
        choose_idea(task, methods, trials, model)
        if arm == "creativity"
        else project_methods.formulate(methods, task, files, previous, model)
    )
    reply = first_json_object(project_methods.transcribe(plan, files, model))
    edits = reply.get("files")
    if not isinstance(edits, dict) or set(edits) - {"cabinet.json"} or reply.get("delete"):
        raise ValueError("预期只交付 cabinet.json")
    # The project editor can explicitly leave files unchanged.
    artifact = edits.get("cabinet.json", files["cabinet.json"])
    if not isinstance(artifact, str):
        raise ValueError("cabinet.json 应为文件文本")
    policy = validate(json.loads(artifact))
    if arm == "creativity" and policy != plan["ideas"][plan["pick"] - 1]["policy"]:
        raise ValueError("誊写结果改变了居民选定的规程")
    return {"method_plan": plan, "policy": policy}


def submit(arm, methods, trials, model):
    """An unreadable artifact uses one opportunity. The incumbent remains executable."""
    try:
        return propose(arm, methods, trials, model)
    except ValueError as exc:
        return {
            "method_plan": {"basis": "invalid"},
            "policy": incumbent(trials),
            "invalid_submission": str(exc),
        }


def try_version(proposal, trials, seed):
    tape = event_tape("ordinary", seed)
    old = incumbent(trials)
    before = evaluate(old, tape)
    result = evaluate(proposal["policy"], tape)
    delta = result["total_seconds"] - before["total_seconds"]
    return {
        **proposal,
        "version": len(trials) + 1,
        "parent": old,
        "changed_steps": [k for k in old if old[k] != proposal["policy"][k]],
        "feedback": result,
        "delta_seconds": delta,
        "verdict": "keep" if delta < 0 else ("unchanged" if old == proposal["policy"] else "discard"),
    }


def heldout(policy, seed):
    return {scene: evaluate(policy, event_tape(scene, seed)) for scene in ("transfer", "rush")}
