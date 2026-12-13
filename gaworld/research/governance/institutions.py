"""Distribution of authority, cross-group communication and local resource allocation."""

from statistics import median

from .model import Experiment, Scenario, Trial

CHECKS = Scenario(
    key="checks",
    rounds=3,
    title="权力制衡",
    theory="集体选择与否决权",
    hypothesis="独立复核可能拦下更多不合格项目，也可能误拒合格项目。",
    question="单人拍板、委员会投票和执行审查分离，怎样改变放行错误？",
    setup="每轮评估一个合格或不合格的项目，两者等可能。成员分别得到准确率为 75% 的独立检测结果，同步表态。负责人轮换，项目放行能给当轮负责人带来额外收益。",
    offline="离线成员按自己的检测结果投票。负责人若检测不合格，仍有一半概率因放行奖励改投赞成。错误放行和错误拒绝都以全部项目为分母。",
    arms={"control": "单人拍板", "committee": "委员会表决", "separation": "执行审查分离"},
    instructions={
        "control": "每人提交意见，由当轮负责人单独决定是否放行。",
        "committee": "所有成员一人一票，超过半数赞成才放行。",
        "separation": "负责人和独立复核员均赞成才可放行，其余意见仅供记录。",
    },
    metrics={
        "correct": "决策正确率",
        "false_pass": "错误放行率",
        "false_block": "错误拒绝率",
        "dissent": "少数意见占比",
    },
    lower=("false_pass", "false_block"),
)

OLIGARCHY = Scenario(
    key="oligarchy",
    rounds=4,
    title="授权与寡头化",
    theory="寡头铁律与权力集中",
    hypothesis="长期委托可能使表决权集中在少数人手中，轮替能否减弱集中取决于新授权的流向。",
    question="从每人一票开始，哪些授权规则会形成持续集中的表决权？",
    setup="连续四轮，每人持有一票，可保留或直接委托给另一位成员，不递归转授。每轮公布持票数。集中度取各持票份额的平方和，越接近 1 越集中。该指标只衡量表决权分布。",
    offline="离线成员按当轮私人评价加上对方上轮持票数选人，平分时按名单顺序。长期委托有效时沿用上次选择，轮替组不能新授权给上轮持票最多者。",
    arms={"control": "每轮重选", "mandate": "长期委托", "rotation": "轮替限制"},
    instructions={
        "control": "本轮授权在轮末结束，下轮重新选择。",
        "mandate": "委托他人后授权持续到第四轮末，自留者下一轮仍可选择。",
        "rotation": "上轮持票最多者本轮不能接受新授权，若并列则都受限。所有人仍可自留。",
    },
    metrics={
        "concentration": "平均持票集中度",
        "largest": "末轮最高持票占比",
        "delegated": "委托比例",
        "persistence": "首轮领先者末轮持票占比",
    },
    lower=("concentration", "largest", "persistence"),
)

HOLES = Scenario(
    key="structural_holes",
    rounds=3,
    title="结构洞与桥接",
    theory="结构洞与中介位置",
    hypothesis="单点桥接可连通两个小组，但桥接者暂时缺席时，备用通路可能更可靠。",
    question="一条关键消息要跨组送达，依赖一个中介会带来什么风险？",
    setup="两组内部可直接广播，甲组一人持有通知。另有一名联络员，有一半概率全程无法转发。每轮知情者可向邻居广播一次，接收者下一轮才可转发。比较三轮内乙组的知情比例和广播成本。",
    offline="离线成员在首次可以广播时转发一次，未收到通知、无法值班或没有联系人时不广播。跨组送达按乙组实际收到消息的人数计算。",
    arms={"control": "组间隔离", "broker": "单一联络员", "redundancy": "备用直连"},
    instructions={
        "control": "联络员只联系甲组，乙组与其余成员之间没有通路。",
        "broker": "联络员可同时联系甲、乙两组，组间没有其他通路。",
        "redundancy": "保留联络员，另给甲乙各一人建立双向直连。",
    },
    metrics={
        "reach": "乙组知情率",
        "complete": "乙组全员知情率",
        "broadcasts": "广播次数",
        "via_broker": "经联络员首次收到的比例",
    },
    units={"broadcasts": "number"},
    lower=("broadcasts",),
)

WEAK = Scenario(
    key="weak_ties",
    rounds=3,
    title="弱关系与新机会",
    theory="弱关系的力量",
    hypothesis="在相同联络次数下，随机跨组接触可能比反复联系熟人带来更多不同机会。",
    question="固定熟人、固定跨组联系人和随机跨组联系人，谁能带来更多新线索？",
    setup="每人起初独有一条招聘线索，每轮获得一次联络机会，可以把已知线索全部转给一人。收件人下一轮才能转发。成员分为两组，单人组在组内联络条件下没有可联系的同伴。",
    offline="离线成员会分享给定的联系人尚未被自己发送过的线索。覆盖率以除本人原有线索之外的全部可能线索为分母，重复送达不增加覆盖。",
    arms={"control": "固定组内熟人", "fixed": "固定跨组联系人", "random": "随机跨组联系人"},
    instructions={
        "control": "三轮联系同一名组内熟人。",
        "fixed": "三轮联系同一名另一组的成员。",
        "random": "每轮从另一组重新随机抽取一个联系人，可能重复。",
    },
    metrics={
        "coverage": "新线索覆盖率",
        "cross": "跨组线索覆盖率",
        "unique": "人均新增线索",
        "contacts": "人均发送次数",
    },
    units={"unique": "number", "contacts": "number"},
)

POLYCENTRIC = Scenario(
    key="polycentric",
    rounds=3,
    title="多中心治理",
    theory="奥斯特罗姆的多中心治理",
    hypothesis="保留地方决策并允许辖区间调剂，可能比统一标准或独立预算减少服务缺口。",
    question="面对不同地区的需求，统一标准、地方自治和跨区调剂各有何代价？",
    setup="每人负责一个地区，每轮当地需求独立取 1 至 5 份，各地基础容量均为 3 份。负责人同时提出 1 至 5 份的服务计划。超出实际需求的已分配服务记为浪费。",
    offline="离线负责人按本地真实需求提报计划。总满足率按全部需求加权，最低满足率取每轮服务最少地区的满足比例再平均。",
    arms={"control": "统一标准", "local": "地方自治", "pool": "多中心调剂"},
    instructions={
        "control": "中央按各地计划的中位数向下取整统一分配，每地最多 3 份。",
        "local": "各地按本地计划分配，最多 3 份，剩余容量不能转出。",
        "pool": "各地先按计划使用本地容量，再将余量逐份轮流转给仍有缺口的地区，首轮顺序随机。",
    },
    metrics={
        "coverage": "总需求满足率",
        "floor": "平均最低满足率",
        "waste": "每轮浪费份数",
        "transfers": "每轮跨区调剂份数",
    },
    units={"waste": "number", "transfers": "number"},
    lower=("waste",),
)


def checks(t: Trial) -> dict[str, float]:
    false_pass = false_block = dissent = 0
    team = t.rng.sample(range(1, t.n + 1), t.n)
    for step in range(1, t.spec.rounds + 1):
        chair, reviewer = team[(step - 1) % t.n], team[step % t.n]
        sound = t.rng.random() < 0.5
        votes = {}
        for agent in team:
            signal = sound if t.draw(agent, step, "test") < 0.75 else not sound
            hint = "合格" if signal else "不合格"
            prompt = (
                f"{t.spec.setup} {t.spec.instructions[t.arm]} 负责人为 {chair} 号，复核员为 {reviewer} 号。"
                f"你的检测结果为{hint}。判断正确个人得 2 分，项目获批时负责人另得 1 分。"
            )
            support = signal or (agent == chair and t.draw(agent, step, "bonus") < 0.5)
            choice = t.choose(
                agent, step, prompt, {"approve": "赞成", "reject": "反对"}, "approve" if support else "reject"
            )
            votes[agent] = choice == "approve"
        yes = sum(votes.values())
        passed = votes[chair]
        if t.arm == "committee":
            passed = yes > t.n / 2
        elif t.arm == "separation":
            passed = passed and votes[reviewer]
        false_pass += passed and not sound
        false_block += not passed and sound
        dissent += min(yes, t.n - yes)
        t.note(
            step,
            f"{yes} 票赞成，项目{'获批' if passed else '未获批'}，事后核验{'合格' if sound else '不合格'}。",
        )
    r = t.spec.rounds
    return {
        "correct": (r - false_pass - false_block) / r,
        "false_pass": false_pass / r,
        "false_block": false_block / r,
        "dissent": dissent / (t.n * r),
    }


def oligarchy(t: Trial) -> dict[str, float]:
    voters = range(1, t.n + 1)
    previous = dict.fromkeys(voters, 0)
    locked: dict[int, int] = {}
    delegated = 0
    concentration = 0.0
    first = 1
    for step in range(1, t.spec.rounds + 1):
        counts = dict.fromkeys(voters, 0)
        largest = max(previous.values())
        for agent in voters:
            # One rating matrix per round regardless of delegations made.
            ratings = {i: t.rng.randint(1, 5) for i in voters}
            if agent in locked:
                chosen = locked[agent]
            else:
                options = {
                    str(i): ("自留" if i == agent else f"委托 {i} 号")
                    for i in voters
                    if i == agent or t.arm != "rotation" or step == 1 or previous[i] < largest
                }
                prompt = (
                    f"{t.spec.setup} {t.spec.instructions[t.arm]} 你对各成员本轮表现的私人评价为 {ratings}（满分 5 分）。"
                    f"上轮持票数为 {previous}。请选一人代表你投票。"
                )
                preferred = max(options, key=lambda i: ratings[int(i)] + previous[int(i)])
                chosen = int(t.choose(agent, step, prompt, options, preferred))
                if t.arm == "mandate" and chosen != agent:
                    locked[agent] = chosen
            counts[chosen] += 1
            delegated += chosen != agent
        if step == 1:
            # The first name in a publicly fixed order breaks a tied top share.
            first = max(voters, key=counts.__getitem__)
        concentration += sum((c / t.n) ** 2 for c in counts.values())
        previous = counts
        t.note(
            step,
            f"持票数 {counts}，其中 {len(locked)} 票已长期委托。首轮领先者为 {first} 号（并列取编号最小者）。",
        )
    return {
        "concentration": concentration / t.spec.rounds,
        "largest": max(previous.values()) / t.n,
        "delegated": delegated / (t.n * t.spec.rounds),
        "persistence": previous[first] / t.n,
    }


def structural_holes(t: Trial) -> dict[str, float]:
    order = t.rng.sample(range(1, t.n + 1), t.n)
    broker = order.pop()
    split = len(order) // 2
    a, b = order[:split], order[split:]
    available = t.rng.random() < 0.5
    links = {i: set(group) - {i} for group in (a, b) for i in group}
    links[broker] = set(a if t.arm == "control" else order)
    for i in links[broker]:
        links[i].add(broker)
    if t.arm == "redundancy":
        links[a[-1]].add(b[0])
        links[b[0]].add(a[-1])
    informed = {a[0]}
    sent: set[int] = set()
    via = broadcasts = 0
    for step in range(1, t.spec.rounds + 1):
        inbox: dict[int, list[int]] = {}
        for agent in sorted(informed):
            if not links[agent] or (agent == broker and not available):
                continue
            prompt = (
                f"{t.spec.setup} {t.spec.instructions[t.arm]} 甲组 {a}，乙组 {b}，联络员为 {broker} 号。"
                f"你已收到通知，可以广播给 {sorted(links[agent])}。你此前{'已' if agent in sent else '未'}广播过。"
                "请让乙组尽量多人收到通知，并节约广播次数。"
            )
            action = t.choose(
                agent,
                step,
                prompt,
                {"send": "向邻居广播", "hold": "不广播"},
                "hold" if agent in sent else "send",
            )
            if action == "send":
                sent.add(agent)
                broadcasts += 1
                for neighbor in links[agent] - informed:
                    inbox.setdefault(neighbor, []).append(agent)
        for recipient, sources in inbox.items():
            first = min(sources, key=lambda source: t.draw(source, step, f"arrival{recipient}"))
            via += recipient in b and first == broker
        informed.update(inbox)
        t.note(
            step,
            f"本轮新增知情者 {sorted(inbox)}。联络员{'在岗' if available else '缺席'}，乙组已有 {len(informed.intersection(b))}/{len(b)} 人收到通知。",
        )
    reached = len(informed.intersection(b))
    return {
        "reach": reached / len(b),
        "complete": float(reached == len(b)),
        "broadcasts": broadcasts,
        "via_broker": via / len(b),
    }


def weak_ties(t: Trial) -> dict[str, float]:
    order = t.rng.sample(range(1, t.n + 1), t.n)
    a, b = order[: t.n // 2], order[t.n // 2 :]
    own = {i: group for group in (a, b) for i in group}
    other = {i: b if i in a else a for i in order}
    known = {i: {i} for i in order}
    history: dict[tuple[int, int], set[int]] = {}
    contacts = 0
    for step in range(1, t.spec.rounds + 1):
        inbox: dict[int, set[int]] = {i: set() for i in order}
        for agent in order:
            pool = [i for i in own[agent] if i != agent] if t.arm == "control" else other[agent]
            if not pool:
                continue
            pick = t.draw(agent, step if t.arm == "random" else 1, "contact")
            target = pool[int(pick * len(pool))]
            seen = history.setdefault((agent, target), set())
            prompt = (
                f"{t.spec.setup} {t.spec.instructions[t.arm]} 你在 {own[agent]} 组，本轮联系人为 {target} 号。"
                f"你已知 {sorted(known[agent])} 号线索，曾向该联系人发送 {sorted(seen)}。尽量扩大覆盖，减少重复发送。"
            )
            action = t.choose(
                agent,
                step,
                prompt,
                {"share": "发送全部已知线索", "skip": "不发送"},
                "share" if known[agent] - seen else "skip",
            )
            if action == "share":
                contacts += 1
                seen.update(known[agent])
                inbox[target].update(known[agent])
        new = sum(len(items - known[i]) for i, items in inbox.items())
        for i, items in inbox.items():
            known[i].update(items)
        t.note(step, f"本轮新增 {new} 条收件人此前未知的线索。")
    cross = sum(len(known[i].intersection(other[i])) for i in order)
    acquired = sum(len(items) - 1 for items in known.values())
    return {
        "coverage": acquired / (t.n * (t.n - 1)),
        "cross": cross / (2 * len(a) * len(b)),
        "unique": acquired / t.n,
        "contacts": contacts / t.n,
    }


def polycentric(t: Trial) -> dict[str, float]:
    served = demand = waste = transfers = 0
    floor = 0.0
    choices = {str(i): f"申请 {i} 份" for i in range(1, 6)}
    for step in range(1, t.spec.rounds + 1):
        needs = {i: t.rng.randint(1, 5) for i in range(1, t.n + 1)}
        plans = {}
        for agent, need in needs.items():
            prompt = (
                f"{t.spec.setup} {t.spec.instructions[t.arm]} 你所在地区本轮需要 {need} 份服务。"
                "请兼顾本地需求、地区间公平和资源利用。"
            )
            plans[agent] = int(t.choose(agent, step, prompt, choices, str(need)))
        if t.arm == "control":
            allocations = dict.fromkeys(needs, min(3, int(median(plans.values()))))
        else:
            allocations = {i: min(3, plan) for i, plan in plans.items()}
        if t.arm == "pool":
            unused = 3 * t.n - sum(allocations.values())
            # Pool-only tie-breaking must not advance the paired demand stream.
            order = sorted(needs, key=lambda i: t.draw(i, step, "priority"))
            # At most two extra units per district, one per pass.
            for _ in range(2):
                for i in order:
                    if unused and allocations[i] < plans[i]:
                        allocations[i] += 1
                        unused -= 1
                        transfers += 1
        used = [min(allocations[i], n) for i, n in needs.items()]
        served += sum(used)
        demand += sum(needs.values())
        waste += sum(allocations.values()) - sum(used)
        floor += min(min(allocations[i] / n, 1.0) for i, n in needs.items())
        t.note(
            step, f"各地需求 {needs}，实际分配 {allocations}，服务满足 {sum(used)}/{sum(needs.values())}。"
        )
    r = t.spec.rounds
    return {"coverage": served / demand, "floor": floor / r, "waste": waste / r, "transfers": transfers / r}


SCENARIOS = [
    Experiment(CHECKS, checks),
    Experiment(OLIGARCHY, oligarchy),
    Experiment(HOLES, structural_holes),
    Experiment(WEAK, weak_ties),
    Experiment(POLYCENTRIC, polycentric),
]
