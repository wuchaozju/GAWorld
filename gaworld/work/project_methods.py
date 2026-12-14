"""Separate a resident's documented repertoire, task decisions and file transcription."""

import json

from gaworld.llm.parsing import first_json_object


def repertoire(resident, model):
    """Elicit before showing the assignment. Keep only methods with a verbatim source."""
    raw = model(
        "【经历提取】仅阅读以下居民材料，提出本人曾练习或有证据支持的可操作做法。"
        "按记录的具体程度描述：单有职业名称只说明工作领域；兴趣、未来计划、阅读新闻不等于已掌握技能。"
        "保留可跨领域使用的生活经验、熟悉的场景和表达手法。不可由笼统称谓推断特定高级技法。"
        '输出 {"methods":[{"source":"材料中的连续原文","method":"这段经历实际支持的做法"}]}。'
        "最多八项；未记录时可为空。\n" + resident
    )
    methods = first_json_object(raw).get("methods")
    if not isinstance(methods, list):
        raise ValueError("无法读取居民经验清单 / Invalid repertoire")
    verified = []
    for item in methods:
        if not isinstance(item, dict):
            continue
        source, method = item.get("source"), item.get("method")
        if not isinstance(source, str) or not isinstance(method, str):
            continue
        source, method = source.strip(), method.strip()
        if source and source in resident and len(source) <= 500 and method and len(method) <= 600:
            card = {"source": source, "method": method}
            if card not in verified:
                verified.append(card)
        if len(verified) == 8:
            break
    return verified


def _direct_trial(materials, model):
    raw = model(
        "【直接演练】你手边只有委托和眼前的材料。选一个很小但有代表性的实例，亲手做一遍。"
        "若是数据任务，就在纸上按动作读写、比较和核对具体的值；若是创作，就把一个具体故事的"
        "动作、原句、冲突与结尾当场写出来；其他任务也留下能照做的一次实演。"
        "演练记录只写实际做过的动作，每项注明对象和可观察的变化。让下一位制作人可以把同样的"
        "动作重复在其他输入上，保留边界与交付格式。止于这一遍得到的结果。"
        "deliverable 仅写文件名、接口与交付格式，sample 写演练的输入和结果，actions 顺序记录"
        "这一次确实做过的操作。不要写代码、第二套实现或未来优化建议。"
        '输出 {"deliverable":"…","sample":"…","actions":["…"]}。\n'
        + json.dumps(materials, ensure_ascii=False)
    )
    trial = first_json_object(raw)
    header, sample, actions = trial.get("deliverable"), trial.get("sample"), trial.get("actions")
    if (
        not isinstance(actions, list)
        or not actions
        or not all(isinstance(x, str) and x.strip() for x in [header, sample, *actions])
    ):
        raise ValueError("直接演练记录无效 / Invalid worked example")
    return "\n".join([header, sample, *(f"{i}. {step}" for i, step in enumerate(actions, 1))])


def formulate(methods, task, files, previous, model):
    # The selector can route to recorded procedures. It cannot pass an invented
    # technique or an answer to the person drafting the work.
    selection = model(
        "【选择做法】读委托并选择能实际操作的既有经验。选择的依据是两者共享的操作步骤或创作对象。"
        "实际用过的工具、练过的工序或写过的对象，只要有一项能用于当前委托，就选入；无须曾经解决整道题。只有职业名称、态度、表面比喻或相同名词时留空。"
        '输出 {"use":[编号]}，从1开始，可为空。\n'
        + json.dumps({"委托": task["brief"], "经验": methods}, ensure_ascii=False)
    )
    indices = first_json_object(selection).get("use")
    if not isinstance(indices, list) or any(
        type(i) is not int or not 1 <= i <= len(methods) for i in indices
    ):
        raise ValueError("经验编号无效 / Unknown repertoire entry")
    selected = [methods[i - 1] for i in dict.fromkeys(indices)]
    basis = "practice" if selected else "direct"
    workflow = "以记录中练过的具体操作为起点，逐步迁移到本次任务。"
    feedback = None
    if previous is not None:
        feedback = {k: previous.get(k) for k in ("log", "exit_code", "changed_files")}
        if previous.get("exit_code") is not None:
            basis = "revision"
            workflow += "已经有实际试作。根据前一版文件和测出的错误，可以学习并采用新的修订方法。"
    materials = {
        "本轮工作方式": workflow,
        "已选做法": selected,
        "委托": task["brief"],
        "当前文件": files,
        "公开测试": task["tests"],
        "上一次结果": feedback,
    }
    if basis == "direct":
        # No open-ended task solver is called after an unaided demonstration.
        # Only the observed procedure is forwarded, including on novel domains.
        draft = _direct_trial({k: v for k, v in materials.items() if k != "本轮工作方式"}, model)
    else:
        draft = _adapt(materials, model)
    if not isinstance(draft, str) or not draft.strip() or len(draft) > 24000:
        raise ValueError("居民工作草稿无效 / Invalid working draft")
    return {"basis": basis, "selected": selected, "draft": draft.strip()}


def _adapt(materials, model):
    raw = model(
        "【居民工作草稿】用下方的工作方式做出本人这一轮能够完成的实物。可用的基础操作包括阅读、"
        "记录、比较、计数、遍历、组合、观察和日常表达。对陌生部分，逐项用这些操作得到可核对的结果。"
        "若要引入专门技巧，要有已选做法里的实际步骤，或已有作品和实验现象支持这个变化。"
        "题目要求的性能或风格本身不会授予对应技巧。保留真实试作，即使还有局限；有依据的高效实现同样保留。"
        "在草稿里完成实质决策。程序说明接口、操作和边界；文章写出人物行动、场景、对话原句与结尾。"
        "保留交付路径、格式、篇幅和必要素材，下一步的誊写员只看这份草稿和当前文件。"
        '输出 {"draft":"足够具体、可照着制作的工作草稿"}。\n' + json.dumps(materials, ensure_ascii=False)
    )
    return first_json_object(raw).get("draft")


def transcribe(plan, files, model):
    # The editor never receives a persona, the original problem or the test suite.
    # Domain choices have already been made by the resident, including on repair.
    return model(
        "【制作文件】按照居民的工作草稿落实修改。保留其解决方法、复杂度、情节、措辞和未解决处。"
        "负责具体语法、流畅表达和文件格式；只补全实现该草稿的局部细节，不能替作者重新解题、"
        '换用更高级的算法或另写情节。输出 {"files":{"相对路径":"完整文件内容"},"delete":[]}。'
        "未改动的文件不用返回。\n"
        + json.dumps({"工作草稿": plan["draft"], "当前文件": files}, ensure_ascii=False)
    )
