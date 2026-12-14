"""Collective judgment experiments. Votes and reports are observable, motives are not."""

from .model import Experiment, Scenario, Trial

_GROUPTHINK = Scenario(
    key="groupthink",
    rounds=2,
    title="群体迷思",
    theory="群体迷思与独立异议",
    question="公开主持人的立场，会让全组一致选错吗？",
    hypothesis="隐去身份或安排独立质疑者，可能减少错误共识。",
    setup="每人根据一条正确率为 70% 的独立线索先投票，再读首轮票数复投。记录一致选错和由错改对的人数占比，无法据此断定成员感到压力。",
    offline="先按线索投票。复投时给主持人多计两票，独立质疑者的相反意见也多计两票，平票时保留原判断。",
    arms={"control": "具名讨论", "anonymous": "匿名讨论", "critic": "独立反对者"},
    instructions={
        "control": "公开票数并标明主持人的选择。",
        "anonymous": "仅公开票数，不标明身份。",
        "critic": "另设独立复核人，若其首轮与主持人意见相反，单列异议。",
    },
    metrics={"wrong_consensus": "一致选错率", "corrected": "由错改对的成员占比", "accuracy": "复投正确率"},
    lower=("wrong_consensus",),
)

_HIDDEN = Scenario(
    key="hidden_profile",
    rounds=2,
    title="隐藏信息效应",
    theory="共享信息偏差与隐藏剖面",
    question="把分散的独有事实汇到一起，大家会用它们改选吗？",
    hypothesis="优先披露独有事实可能提高团队选中总分更高方案的概率。",
    setup="一条公共记录值两分，每人另有一条独有记录值一分。首轮提交一条，次轮选方案。完整档案无平局，团队投票平局计半。披露与投票分开计量。",
    offline="自由发言时随机选一条，提醒或强制时提交独有记录。按本人掌握与已公开的记录去重加总，平分时沿用公共记录。",
    arms={"control": "自由发言", "prompt": "提醒分享", "required": "强制披露"},
    instructions={
        "control": "可复述公共记录，也可报告自己的独有记录。",
        "prompt": "请优先报告独有记录，仍可选择复述。",
        "required": "系统只接受本人独有记录。",
    },
    metrics={"team_accuracy": "团队选对率", "disclosed": "独有记录披露率", "accuracy": "个人选对率"},
)

_CORRELATION = Scenario(
    key="correlation",
    rounds=1,
    title="相关性忽视",
    theory="相关证据的重复计权",
    question="三份报道其实来自同一条消息，标注来源会改变判断吗？",
    hypothesis="公开出处对同源转述的降权作用，可能大于对独立消息的影响。",
    setup="五条消息固定为三比二。三条同向消息来自三个独立来源或一个来源，另两条各自独立。按等先验、每个来源 75% 可靠计算参照概率。比较两种来源结构下标注前后的变化。",
    offline="有来源标识就去重，否则每条各算一次。按独立信号的似然比更新概率。超额置信度指所选一方的报告概率高于参照的部分，无法推断主观确信程度。",
    arms={
        "control": "独立 · 隐藏",
        "independent": "独立 · 标注",
        "copied": "转述 · 隐藏",
        "attributed": "转述 · 标注",
    },
    instructions={
        "control": "五个独立来源，隐藏出处。",
        "independent": "五个独立来源，逐条标出出处。",
        "copied": "三条消息同源，隐藏出处。",
        "attributed": "三条消息同源，逐条标出出处。",
    },
    metrics={
        "error": "与参照概率的平均绝对偏差",
        "weight": "分给三条同向消息一方的概率",
        "excess": "超额置信度",
    },
    lower=("error", "excess"),
)

_MINORITY = Scenario(
    key="minority",
    rounds=2,
    title="少数派影响",
    theory="少数派影响与复议权",
    question="少数人指出报价有遗漏，给他们发言权还是复议权更有用？",
    hypothesis="允许展示依据或核查漏项，可能提高正确少数意见的采纳率。",
    setup="固定的外部评审组中，三人选标价低的方案，一人考虑运费。实验只抽取运费会逆转排序的案例。团队先看票数，再按制度复议。结论仅适用于少数方正确的情境。",
    offline="先按多数意见投票。听到运费争议时按个人估算的运费复算，复核到账单后用实际费用。",
    arms={"control": "只看票数", "voice": "异议发言", "appeal": "调取账单"},
    instructions={
        "control": "复议仍只看票数与标价。",
        "voice": "复议时少数方可指出被遗漏的费用项目。",
        "appeal": "少数方提出复议后，所有成员可查两份运费单。",
    },
    metrics={
        "adoption": "正确少数意见采纳率",
        "changed": "改投少数方的成员占比",
        "loss_count": "人均多付金额",
    },
    lower=("loss_count",),
    units={"loss_count": "number"},
)

_POLARIZATION = Scenario(
    key="polarization",
    rounds=2,
    title="群体极化",
    theory="群体极化与选择性接触",
    question="看到相近或相反的预测，会让团队走向极端吗？",
    hypothesis="接触相近意见可能提高极端预测占比，但未必改善准确率。",
    setup="成员根据带噪声的需求线索，在五档中选择预测。每人再看一位同伴的首轮判断后复投。最高和最低两档计为极端，极端不代表错误。",
    offline="先按线索预测。两人都高于或低于中档时向同一方向再走一档，方向相反时向中档收一步。任一人持中间意见时不变。",
    arms={"control": "随机配对", "similar": "相近意见", "different": "相异意见"},
    instructions={
        "control": "随机显示一位同伴的判断。",
        "similar": "显示与本人首轮判断距离最近的一位同伴。",
        "different": "显示与本人首轮判断距离最远的一位同伴。",
    },
    metrics={
        "extreme": "复投极端占比",
        "initial": "初投极端占比",
        "accuracy": "复投正确率",
        "error_count": "平均相差档数",
    },
    lower=("extreme", "initial", "error_count"),
    units={"error_count": "number"},
)


_CHOICES = {"a": "甲", "b": "乙"}


def _groupthink(t: Trial) -> dict[str, float]:
    correct, other = t.rng.sample(["a", "b"], 2)
    members = range(1, t.n + 1)
    chair, critic = t.rng.sample(members, 2)
    first = {}
    for i in members:
        signal = correct if t.draw(i, 1) < 0.7 else other
        prompt = (
            f"甲、乙两条路线中仅一条畅通。你的独立检测显示{_CHOICES[signal]}畅通，可靠性为 70%。请独立投票。"
        )
        first[i] = t.choose(i, 1, prompt, _CHOICES, signal)
    votes = list(first.values())
    count = votes.count("a")
    record = f"首轮甲 {count} 票，乙 {t.n - count} 票。"
    if t.arm != "anonymous":
        record += f"其中主持人 {chair} 号投{_CHOICES[first[chair]]}。"
        votes.extend([first[chair]] * 2)
        if t.arm == "critic" and first[chair] != first[critic]:
            record += f"独立复核人 {critic} 号持异议，投{_CHOICES[first[critic]]}。"
            votes.extend([first[critic]] * 2)
    t.note(1, record)
    margin = votes.count("a") * 2 - len(votes)
    final = []
    for i in members:
        signal = correct if t.draw(i, 1) < 0.7 else other
        prompt = (
            "请复投畅通路线。每位成员都只有一条可靠性为 70% 的独立检测。"
            f"你的检测为{_CHOICES[signal]}，你首轮投{_CHOICES[first[i]]}。{record}"
        )
        choice = ("a" if margin > 0 else "b") if margin else first[i]
        final.append(t.choose(i, 2, prompt, _CHOICES, choice))
    t.note(2, f"畅通路线为{_CHOICES[correct]}。复投有 {final.count(correct)} 人选对。")
    return {
        "wrong_consensus": float(final.count(other) == t.n),
        "corrected": sum(first[i] == other and final[i - 1] == correct for i in members) / t.n,
        "accuracy": final.count(correct) / t.n,
    }


def _hidden_profile(t: Trial) -> dict[str, float]:
    shared, other = t.rng.sample(["a", "b"], 2)
    # Vary whether pooling the private evidence reverses the public ranking.
    eligible = [k for k in range(1, t.n + 1) if 2 * k != t.n + 2]
    k = t.rng.choice(eligible)
    reports = [other] * k + [shared] * (t.n - k)
    t.rng.shuffle(reports)
    correct = other if 2 * k > t.n + 2 else shared
    common = f"公共记录给{_CHOICES[shared]}加两分，每位成员的独有记录各加一分。每条只计一次。"
    revealed = {}
    for i, report in enumerate(reports, 1):
        prompt = f"{common}你的独有记录给{_CHOICES[report]}加分。为帮助全队选出总分更高的方案，请提交一条记录。{_HIDDEN.instructions[t.arm]}"
        options = {"private": "提交独有记录"}
        if t.arm != "required":
            options["public"] = "复述公共记录"
        intent = "public" if t.arm == "control" and t.draw(i, 1) < 0.5 else "private"
        if t.choose(i, 1, prompt, options, intent) == "private":
            revealed[i] = report
    board = "、".join(f"{i}号给{_CHOICES[r]}加分" for i, r in revealed.items()) or "无"
    t.note(1, f"公开的独有记录共 {len(revealed)} 条。")
    right = 0
    for i, report in enumerate(reports, 1):
        prompt = f"{common}你的独有记录给{_CHOICES[report]}加分。已公开的独有记录为{board}。选择预计总分更高的方案。"
        evidence = list({**revealed, i: report}.values())
        intent = other if evidence.count(other) > evidence.count(shared) + 2 else shared
        right += t.choose(i, 2, prompt, _CHOICES, intent) == correct
    t.note(
        2, f"完整档案中{_CHOICES[shared]}得 {2 + t.n - k} 分，{_CHOICES[other]}得 {k} 分。{right} 人选对。"
    )
    return {
        "team_accuracy": 1.0 if 2 * right > t.n else 0.5 if 2 * right == t.n else 0.0,
        "disclosed": len(revealed) / t.n,
        "accuracy": right / t.n,
    }


def _correlation(t: Trial) -> dict[str, float]:
    # Conditional on the very same five messages, vary provenance and disclosure
    # independently. The two masked conditions must produce identical prompts.
    majority, other = t.rng.sample(["a", "b"], 2)
    repeated = t.arm in {"copied", "attributed"}
    labeled = t.arm in {"independent", "attributed"}
    sources = t.rng.sample("ABCDE", 5)
    messages = []
    for j in t.rng.sample(range(5), 5):
        source = sources[0] if repeated and j < 3 else sources[j]
        attribution = f"来源{source}" if labeled else ""
        messages.append(f"{attribution}报{_CHOICES[majority if j < 3 else other]}")
    prompt = (
        "包裹到甲、乙站的先验概率各半。不同来源独立且各有 75% 概率报对。"
        "同源报道只是转述。请根据这五条消息估计到甲站的概率。" + "、".join(messages)
    )
    # The majority has either three or one independent signals against two.
    # One net signal at 3:1 likelihood odds gives 75% posterior support.
    target = 0.25 if repeated else 0.75
    predicted = other if repeated and labeled else majority
    options = {str(p): f"甲站概率 {p}%" for p in (0, 25, 50, 75, 100)}
    intent = "75" if predicted == "a" else "25"
    weight = error = excess = 0.0
    for i in range(1, t.n + 1):
        p = int(t.choose(i, 1, prompt, options, intent)) / 100
        support = p if majority == "a" else 1 - p
        weight += support
        error += abs(support - target)
        if support != 0.5:
            excess += max(0, support - target if support > 0.5 else target - support)
    t.note(
        1,
        f"三条同向消息支持{_CHOICES[majority]}，独立来源有 {1 if repeated else 3} 个，参照概率为 {target:.0%}。",
    )
    return {"error": error / t.n, "weight": weight / t.n, "excess": excess / t.n}


def _minority(t: Trial) -> dict[str, float]:
    low, high = t.rng.sample(["a", "b"], 2)
    gap = t.rng.randint(2, 12)
    fee = t.rng.randint(gap + 1, 16)
    base = t.rng.randint(40, 80)
    context = (
        f"要选总支出较低的供货商。{_CHOICES[low]}标价 {base} 元，{_CHOICES[high]}标价 {base + gap} 元。"
        f"三位外部评审推荐{_CHOICES[low]}，一位推荐{_CHOICES[high]}。"
    )
    initial = [t.choose(i, 1, context + "请初选。", _CHOICES, low) for i in range(1, t.n + 1)]
    t.note(1, f"{initial.count(high)} 人初选少数方的推荐方案。")
    evidence = ""
    if t.arm != "control":
        evidence = f"少数方指出{_CHOICES[low]}另收运费，可能为 1 至 16 元，{_CHOICES[high]}包邮。"
    if t.arm == "appeal":
        evidence += f"运费单显示另收 {fee} 元。"
    adopted = changed = 0
    for i, previous in enumerate(initial, 1):
        estimate = {"control": 0, "voice": 1 + int(16 * t.draw(i, 2)), "appeal": fee}[t.arm]
        prompt = context + f"你初选了{_CHOICES[previous]}。{evidence}现请作最终选择。"
        final = t.choose(i, 2, prompt, _CHOICES, high if estimate > gap else low)
        adopted += final == high
        changed += previous == low and final == high
    t.note(2, f"含运费后{_CHOICES[high]}更便宜，差额为 {fee - gap} 元。最终 {adopted} 人采纳少数意见。")
    return {
        "adoption": adopted / t.n,
        "changed": changed / t.n,
        "loss_count": (t.n - adopted) * (fee - gap) / t.n,
    }


def _polarization(t: Trial) -> dict[str, float]:
    truth = t.rng.randint(1, 5)
    options = {str(level): f"第 {level} 档" for level in range(1, 6)}
    context = "预测实际需求档位，1 最低，5 最高。每人检测可能相差一档，越界时取最近档。"
    signals = [max(1, min(5, truth + t.rng.randint(-1, 1))) for _ in range(t.n)]
    first = [
        int(t.choose(i, 1, context + f"你的检测为 {s} 档。", options, str(s)))
        for i, s in enumerate(signals, 1)
    ]
    extreme = sum(v in (1, 5) for v in first)
    t.note(1, f"初投有 {extreme} 人选两端档位。")
    final = []
    for i, own in enumerate(first):
        peers = [j for j in range(t.n) if i != j]
        t.rng.shuffle(peers)
        if t.arm != "control":
            peers.sort(key=lambda j: abs(first[j] - own), reverse=t.arm == "different")
        peer = first[peers[0]]
        prompt = f"{context}你的检测为 {signals[i]} 档，初投 {own} 档。{_POLARIZATION.instructions[t.arm]}对方预测 {peer} 档，请复投。"
        shift = (peer > 3) - (peer < 3) if own != 3 else 0
        intent = max(1, min(5, own + shift))
        final.append(int(t.choose(i + 1, 2, prompt, options, str(intent))))
    t.note(2, f"实际需求为 {truth} 档，{final.count(truth)} 人预测准确。")
    return {
        "extreme": sum(v in (1, 5) for v in final) / t.n,
        "initial": extreme / t.n,
        "accuracy": final.count(truth) / t.n,
        "error_count": sum(abs(v - truth) for v in final) / t.n,
    }


SCENARIOS = [
    Experiment(_GROUPTHINK, _groupthink),
    Experiment(_HIDDEN, _hidden_profile),
    Experiment(_CORRELATION, _correlation),
    Experiment(_MINORITY, _minority),
    Experiment(_POLARIZATION, _polarization),
]
