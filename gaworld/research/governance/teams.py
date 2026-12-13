"""How access to colleagues, feedback and decision rights changes team outcomes."""

from .model import Experiment, Scenario, Trial

_MEMORY = Scenario(
    key="transactive_memory",
    rounds=2,
    title="交互记忆",
    theory="交互记忆系统与知识分工",
    question="岗位互换后，团队知道该问谁吗？",
    hypothesis="更新专家目录可能让更多成员找到掌握最新信息的人，减少误答。",
    setup="每人负责一项业务，随机两人换岗。每人抽取一项业务，先向一人查询，再选择办理流程。只有现任负责人能返回准确流程。比较学习方式时需同时考虑培训覆盖面。",
    offline="按可见的最新名册查询。采纳收到的流程，未获回复则查自己的学习记录，没有记录时随机选。",
    arms={"control": "全员学习", "specialists": "专业分工", "directory": "更新专家目录"},
    instructions={
        "control": "人人学习全部业务的旧流程，每项有七成机会仍适用。使用换岗前的名册。",
        "specialists": "只学习自己现岗位的准确流程，保留换岗前的名册。",
        "directory": "与专业分工组接受同样培训，另发换岗后的名册。",
    },
    metrics={"hit": "求助命中率", "used": "获得并采纳专家答复的占比", "accuracy": "流程选对率"},
)

_SAFETY = Scenario(
    key="safety",
    rounds=3,
    title="心理安全感",
    theory="心理安全感与问题报告",
    question="改变误报的后果，成员会更早报告异常吗？",
    hypothesis="减轻误报处罚可能减少漏报，但也可能增加无效复核。",
    setup="每人检查一个站点，三轮各收到一次独立检测。上报后立即核实，真异常当轮修复。第三轮仍未修复记为第四轮。只测报告行为，无法由沉默推断隐瞒动机或心理状态。",
    offline="按半数异常的先验更新风险，每次检测的可靠性等概率取 60% 或 90%。预计上报的净收益非负时报告。误报消耗两分复核成本，正确报告挽回四分。",
    arms={"control": "误报追责", "encourage": "鼓励质疑", "anonymous": "匿名报告"},
    instructions={
        "control": "实名上报，误报除复核成本外再扣报告人六分。",
        "encourage": "实名上报，取消个人处罚。即使没有把握，也欢迎提出疑点。",
        "anonymous": "匿名上报，取消个人处罚，只记录站点。",
    },
    metrics={
        "early": "异常首轮上报率",
        "missed": "异常未上报率",
        "false_alarm": "正常站点误报率",
        "repair_count": "平均修复轮次",
    },
    lower=("missed", "false_alarm", "repair_count"),
    units={"repair_count": "number"},
)

_EXPLORATION = Scenario(
    key="exploration",
    rounds=5,
    title="探索与利用",
    theory="组织学习中的探索与利用",
    question="让多少人试新方案，才能在五轮内收回试错成本？",
    hypothesis="早期试验可能发现高收益方案，但长期固定试验比例可能挤占利用机会。",
    setup="两个成熟方案分别收益四分和五分。六个新方案各有固定的未知收益，一至十分等概率。五轮同时行动，每轮末公开已试方案与收益。创新按发现超过五分的新方案数计算。",
    offline="执行者采用已知最优方案。探索者优先随机选未试方案。自适应组在已知最高收益低于八分时，按未试方案数安排探索者。",
    arms={"control": "仅用成熟方案", "quota": "固定探索比例", "adaptive": "自适应探索"},
    instructions={
        "control": "只可使用两个成熟方案。",
        "quota": "每轮约三分之一成员轮流试新，其余成员用已验证方案。全部试完后人人可用已验证方案。",
        "adaptive": "所有成员可自行决定试新或采用已验证方案。",
    },
    metrics={
        "return_count": "人均累计收益",
        "innovation_count": "高收益新方案数",
        "cost_count": "低于成熟最优方案的累计人均损失",
    },
    lower=("cost_count",),
    units={"return_count": "number", "innovation_count": "number", "cost_count": "number"},
)

_INTERMITTENT = Scenario(
    key="intermittent",
    rounds=4,
    title="间歇性交互",
    theory="间歇性交互与集体搜索",
    question="只在中途交换一次结果，能兼顾方案质量和多样性吗？",
    hypothesis="暂时独立搜索可能减少过早跟随，高分方案也可能传得较慢。",
    setup="四轮搜索同一组候选方案，数量是人数的三倍。每个方案得分固定在一至十分之间。成员始终记得自己的尝试，不同组只改变同伴结果的公开时间。",
    offline="可见最优分达到八分时复用该方案，否则随机试一个未见方案。没有新方案时也复用最优。",
    arms={"control": "持续交流", "independent": "完全独立", "periodic": "中途交流"},
    instructions={
        "control": "每轮结束后公开全队结果。",
        "independent": "只看自己的尝试。",
        "periodic": "只在第二轮结束后公布全队前两轮结果，之后保留这份记录。",
    },
    metrics={
        "best_count": "全队发现的最高分",
        "diversity_count": "尝试过的方案数",
        "final_count": "末轮人均得分",
    },
    units={"best_count": "number", "diversity_count": "number", "final_count": "number"},
)

_DOUBLE = Scenario(
    key="double_loop",
    rounds=5,
    title="双环学习",
    theory="单环纠偏与双环学习",
    question="验收标准变了，什么时候应该重新审视产量目标？",
    hypothesis="允许失败后重审内部目标，可能缩短适应外部标准的时间。",
    setup="成员各管一条产线，内部目标为至少八件。前两轮按产量验收，第三轮起改按抽检分验收，阈值随机为七至九分。每轮结束才回传验收依据。未恢复记为四轮。",
    offline="先选产量最高的工艺。验收失败后在许可范围内优先选能达标且产量最高的工艺，无法达标就选抽检分最高的工艺。",
    arms={"control": "只调工艺", "review": "一次失败后重审", "delayed": "连续两次失败后重审"},
    instructions={
        "control": "只能在满足原产量目标的工艺之间切换。",
        "review": "首次失败后可下调产量目标，解锁低产高分工艺。",
        "delayed": "连续失败两次后才可下调产量目标，解锁低产高分工艺。",
    },
    metrics={
        "repeat": "变更后连续失败的相邻轮次占比",
        "delay_count": "变更后首次达标轮次",
        "output_count": "末三轮人均产量",
    },
    lower=("repeat", "delay_count"),
    units={"delay_count": "number", "output_count": "number"},
)


def _memory(t: Trial) -> dict[str, float]:
    members = range(1, t.n + 1)
    topics = list("ABCDEFGHIJKL"[: t.n])
    old = dict(zip(topics, t.rng.sample(members, t.n), strict=True))
    current = old.copy()
    a, b = t.rng.sample(topics, 2)
    current[a], current[b] = current[b], current[a]
    assignments = t.rng.sample(topics, t.n)
    procedures = {"a": "甲流程", "b": "乙流程"}
    correct = {topic: t.rng.choice(list(procedures)) for topic in topics}
    roster = current if t.arm == "directory" else old
    roster_text = "、".join(f"{topic} 归 {agent} 号" for topic, agent in roster.items())
    contacts = {str(i): f"向 {i} 号查询" for i in members}
    queries = []
    for i, topic in enumerate(assignments, 1):
        previous = correct[topic]
        if t.draw(i, 1, "training") >= 0.7:
            previous = "b" if previous == "a" else "a"
        own = next(key for key in topics if current[key] == i)
        if t.arm == "control":
            training = f"培训资料中 {topic} 使用{procedures[previous]}，资料有七成机会仍适用。"
            memory = previous
        else:
            training = f"你负责 {own}，已学会该业务的{procedures[correct[own]]}。"
            memory = correct[own] if own == topic else ""
        # The task roster is an experimental input. An outdated list must not
        # reveal the transfer through an option label or a predicted reply.
        age = "更新后" if t.arm == "directory" else "换岗前"
        prompt = (
            f"两人刚交换岗位。你的任务是查询业务 {topic} 的现行流程。{training}"
            f"{age}名册为{roster_text}。请选择一人查询，可选自己。只有现任负责人能答复。"
        )
        contact = t.choose(i, 1, prompt, contacts, str(roster[topic]))
        queries.append((topic, contact, training, memory))
    t.note(1, "查询已提交。每人单独接收答复。")
    hits = used = right = 0
    for i, (topic, contact, training, memory) in enumerate(queries, 1):
        hit = int(contact) == current[topic]
        reply = procedures[correct[topic]] if hit else "非现任负责人，未获答复"
        intent = correct[topic] if hit else memory or ("a" if t.draw(i, 2) < 0.5 else "b")
        prompt = f"请为业务 {topic} 选择现行流程。{training}向 {contact} 号查询的结果为{reply}。"
        answer = t.choose(i, 2, prompt, procedures, intent)
        hits += hit
        used += hit and answer == correct[topic]
        right += answer == correct[topic]
    t.note(2, f"本次互换岗位为 {a} 和 {b}。{hits} 人问对负责人，最终 {right} 人选对流程。")
    return {"hit": hits / t.n, "used": used / t.n, "accuracy": right / t.n}


def _safety(t: Trial) -> dict[str, float]:
    # Stratify to keep both error rates defined even for a team of three.
    defective = [True] * ((t.n + t.rng.randrange(2)) // 2)
    defective.extend([False] * (t.n - len(defective)))
    t.rng.shuffle(defective)
    odds = [1.0] * t.n
    history = [""] * t.n
    reported = [4] * t.n
    penalty = 8 if t.arm == "control" else 2
    bulletin = ""
    for step in range(1, _SAFETY.rounds + 1):
        for j, fault in enumerate(defective):
            if reported[j] < step:
                continue
            quality = 0.6 if t.draw(j + 1, step, "quality") < 0.5 else 0.9
            alarm = fault if t.draw(j + 1, step, "reading") < quality else not fault
            positive = quality if alarm else 1 - quality
            odds[j] *= positive / (1 - positive)
            history[j] += f"第 {step} 次{'异常' if alarm else '正常'}（可靠性 {quality:.0%}）。"
            prompt = (
                "请决定是否上报本站异常。约半数站点有问题，检测相互独立，共三轮。"
                "上报立即核实并结案，正确上报挽回四分，误报损失两分。"
                f"{_SAFETY.instructions[t.arm]}{bulletin}本站检测记录为{history[j]}"
            )
            intent = "report" if odds[j] * 4 >= penalty else "wait"
            if t.choose(j + 1, step, prompt, {"report": "上报", "wait": "暂不上报"}, intent) == "report":
                reported[j] = step
        # Publish only after simultaneous decisions. Anonymity applies to what
        # peers observe. The researcher's action log retains the agent index.
        reporters = [j + 1 for j, turn in enumerate(reported) if turn <= step]
        bulletin = f"截至第 {step} 轮共收到 {len(reporters)} 份报告。"
        if t.arm != "anonymous":
            bulletin += f"已上报的成员编号为 {reporters}。"
        t.note(step, bulletin)
    times = [step for fault, step in zip(defective, reported, strict=True) if fault]
    false = sum(not fault and step < 4 for fault, step in zip(defective, reported, strict=True))
    t.note(3, f"真实异常 {len(times)} 个，未报告 {times.count(4)} 个，正常站点误报 {false} 个。")
    return {
        "early": times.count(1) / len(times),
        "missed": times.count(4) / len(times),
        "false_alarm": false / (t.n - len(times)),
        "repair_count": sum(times) / len(times),
    }


def _sample(t: Trial, i: int, step: int, options: list[str]) -> str:
    return options[int(t.draw(i, step, "search") * len(options))]


def _exploration(t: Trial) -> dict[str, float]:
    mature = {"A": 4, "B": 5}
    scores = {**mature, **{key: t.rng.randint(1, 10) for key in "CDEFGH"}}
    known = mature.copy()
    returns = cost = 0
    quota = round(t.n / 3)
    for step in range(1, _EXPLORATION.rounds + 1):
        novel = [key for key in scores if key not in known]
        best = max(known, key=known.__getitem__)
        decisions = []
        for i in range(1, t.n + 1):
            slot = (i - 1 - (step - 1) * quota) % t.n
            if t.arm == "quota" and novel:
                explore = slot < quota
                allowed = novel if explore else list(known)
            elif t.arm == "adaptive":
                explore = slot < len(novel) and known[best] < 8
                allowed = list(scores)
            else:
                explore = False
                allowed = list(known)
            options = {key: f"采用方案 {key}" for key in allowed}
            intent = _sample(t, i, step, novel) if explore else best
            prompt = (
                "请让全队五轮总收益尽量高。A、B 是成熟方案，C 至 H 是新方案，"
                f"每个新方案收益固定，一至十分等概率。{_EXPLORATION.instructions[t.arm]}"
                f"成员同时选择，本轮开始前已知收益为 {known}。"
            )
            decisions.append(t.choose(i, step, prompt, options, intent))
        for method in decisions:
            known[method] = scores[method]
            returns += scores[method]
            cost += max(0, 5 - scores[method])
        t.note(step, f"已知收益为 {known}。累计收益为 {returns} 分。")
    return {
        "return_count": returns / t.n,
        "innovation_count": float(sum(v > 5 for v in known.values())),
        "cost_count": cost / t.n,
    }


def _intermittent(t: Trial) -> dict[str, float]:
    scores = {str(i): t.rng.randint(1, 10) for i in range(1, 3 * t.n + 1)}
    options = {key: f"试验方案 {key}" for key in scores}
    notes: list[dict[str, int]] = [{} for _ in range(t.n)]
    board: dict[str, int] = {}
    seen: dict[str, int] = {}
    last = 0
    for step in range(1, _INTERMITTENT.rounds + 1):
        last = 0
        for i, personal in enumerate(notes, 1):
            known = {**board, **personal}
            unseen = [key for key in scores if key not in known]
            best = max(known, key=known.__getitem__, default="")
            intent = _sample(t, i, step, unseen) if unseen and known.get(best, 0) < 8 else best
            prompt = (
                "共四轮，寻找得分尽可能高的方案。各方案得分固定，取值为一至十分。"
                f"{_INTERMITTENT.instructions[t.arm]}你的尝试为 {personal}，共享记录为 {board}。"
            )
            method = t.choose(i, step, prompt, options, intent)
            personal[method] = scores[method]
            seen[method] = scores[method]
            last += scores[method]
        if t.arm == "control" or (t.arm == "periodic" and step == 2):
            board = seen.copy()
        t.note(step, f"全队累计试过 {len(seen)} 个方案，找到的最高分为 {max(seen.values())}。")
    return {
        "best_count": float(max(seen.values())),
        "diversity_count": float(len(seen)),
        "final_count": last / t.n,
    }


def _double_loop(t: Trial) -> dict[str, float]:
    processes = {"A": (10, 6), "B": (8, 7), "C": (7, 8), "D": (6, 9)}
    threshold = t.rng.randint(7, 9)
    required = {"control": 6, "review": 1, "delayed": 2}[t.arm]
    streak = [0] * t.n
    unlocked = [False] * t.n
    first = [4] * t.n
    feedback = [""] * t.n
    shared = ""
    repeats = output = 0
    for step in range(1, _DOUBLE.rounds + 1):
        failures = 0
        for j in range(t.n):
            options = {
                code: f"产量 {volume} 件，抽检 {quality} 分"
                for code, (volume, quality) in processes.items()
                if volume >= 8 or unlocked[j]
            }
            prompt = (
                "请为你的产线选择工艺，优先通过外部验收，再尽量提高产量。"
                f"内部原目标为每轮至少八件。{_DOUBLE.instructions[t.arm]}{feedback[j]}{shared}"
            )
            # No knowledge of the new threshold until feedback has arrived.
            intent = "A"
            if step > 3:
                intent = next((k for k in options if processes[k][1] >= threshold), list(options)[-1])
            choice = t.choose(j + 1, step, prompt, options, intent)
            volume, quality = processes[choice]
            failed = quality < threshold if step >= 3 else volume < 8
            criterion = f"抽检至少 {threshold} 分" if step >= 3 else "产量至少八件"
            feedback[j] = f"上轮用 {choice}，验收要求为{criterion}，{'未通过' if failed else '通过'}。"
            failures += failed
            repeats += failed and streak[j] > 0
            streak[j] = streak[j] + 1 if failed else 0
            unlocked[j] |= streak[j] >= required
            if step >= 3:
                output += volume
                if not failed:
                    first[j] = min(first[j], step - 2)
        shared = f"全队第 {step} 轮未通过 {failures} 条产线。"
        t.note(step, f"验收要求为{criterion}。{shared}")
    return {"repeat": repeats / (2 * t.n), "delay_count": sum(first) / t.n, "output_count": output / t.n}


SCENARIOS = [
    Experiment(_MEMORY, _memory),
    Experiment(_SAFETY, _safety),
    Experiment(_EXPLORATION, _exploration),
    Experiment(_INTERMITTENT, _intermittent),
    Experiment(_DOUBLE, _double_loop),
]
