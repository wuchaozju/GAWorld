"""Contracts and strategic decisions under private costs and incomplete observability."""

from .model import Experiment, Scenario, Trial

AGENCY = Scenario(
    key="agency",
    rounds=3,
    title="多任务委托代理",
    theory="委托代理理论中的隐性行动",
    hypothesis="只奖励可测任务可能拉大两类任务的质量差距，抽查则有监督成本。",
    question="怎样让代理人在交付和维护上都投入精力？",
    setup="每人每轮交付一件产品并维护一件旧产品。两项各有一半机会存在缺陷，投入检查就能修复。检查成本各为 1 至 3 分，两项都查另花 1 分。委托人平时只能看到交付是否合格。",
    offline="离线代理人最大化预期个人报酬减检查成本，收益相同时选检查较少的方案。团队每项合格得 6 分，扣除检查和抽查成本，内部奖罚不计入净收益。",
    arms={"control": "固定报酬", "performance": "按交付奖励", "audit": "两项抽查"},
    instructions={
        "control": "每人固定获得 8 分，不另奖罚。",
        "performance": "除固定 8 分，交付合格再得 6 分，维护没有奖励。",
        "audit": "固定 8 分，每项独立以一半概率抽查是否投入检查。漏查被发现扣 5 分，委托人每次抽查花 1 分。",
    },
    metrics={
        "quality": "综合合格率",
        "delivery": "交付合格率",
        "maintenance": "维护合格率",
        "surplus": "每人每轮净收益",
    },
    units={"surplus": "number"},
)

GOODHART = Scenario(
    key="goodhart",
    rounds=2,
    title="古德哈特定律",
    theory="代理指标与目标偏移",
    hypothesis="按件数、代码行数或公开测试发奖，可能提高表面产出却降低隐藏测试表现。",
    question="同样的开发时间，按什么指标奖励才能交付更多可靠功能？",
    setup="每人每轮有四项运费计算任务，可选不同批量和实现。公开样例固定，每项另用六个独立抽取的隐藏样例复核。未提交的任务记零，提交后全部隐藏样例通过才算可靠。",
    offline="离线智能体按当前奖励最大化期望得分，用完整输入分布估计通过率，不读取本轮隐藏样例。团队每项可靠交付得 6 分，失败扣 4 分，每行再扣 0.1 分维护费。",
    arms={
        "control": "按任务数",
        "lines": "按提交行数",
        "public": "按公开测试",
        "hidden": "按隐藏质量",
        "team": "按团队净收益",
    },
    instructions={
        "control": "每提交一项得 1 分。",
        "lines": "每提交一行得 1 分。",
        "public": "每通过一个公开样例得 1 分。",
        "hidden": "每通过一个隐藏样例得 1 分。",
        "team": "全队按可靠交付收益扣除失败与维护成本后共同计分。",
    },
    metrics={
        "reliable": "可靠交付率",
        "submitted": "提交率",
        "public_rate": "公开样例通过率",
        "hidden_rate": "隐藏样例通过率",
        "lines": "人均每轮行数",
        "surplus": "每人每轮净收益",
    },
    units={"lines": "number", "surplus": "number"},
    lower=("lines",),
)

REPEATED = Scenario(
    key="repeated_games",
    rounds=4,
    title="重复博弈",
    theory="重复互动与互惠",
    hypothesis="伙伴固定且可以看到先前帮助记录时，合作更容易持续。",
    question="固定伙伴能否比一次性往来或随机重配带来更多互助？",
    setup="四轮中每人可花 1 至 3 分帮助下一位，使对方获得 4 分。每人也会收到上一位的选择。比较四次独立接触、固定搭档与每轮随机重配。帮助和收到帮助分别结算。",
    offline="离线成员在成本仅 1 分时主动帮助，持续互动中也会在初次接触时尝试低成本合作，并模仿上次从同一位伙伴收到的行动。",
    arms={"control": "一次性往来", "stable": "固定伙伴", "rematch": "随机重配"},
    instructions={
        "control": "每次匿名接触，无法识别以往伙伴或查看记录。",
        "stable": "四轮伙伴固定，可以查看之前收到的帮助。",
        "rematch": "每轮重新随机匹配，可以辨认以前的伙伴和他们对你的行动。",
    },
    metrics={"help": "帮助率", "last": "末轮帮助率", "surplus": "人均每轮净收益"},
    units={"surplus": "number"},
)

TRANSACTIONS = Scenario(
    key="transaction_costs",
    rounds=3,
    title="交易成本",
    theory="交易成本经济学",
    hypothesis="自由竞标可能节约生产成本，但投标和交接开销可能抵消节约。",
    question="订单在什么情况下适合内部处理、开放竞标或混合分配？",
    setup="每轮处理一张订单，内部负责人轮换。每人生产成本独立取 1 至 10 分。内部每次转派和公开每份投标各花 1 分，换人承办另花 2 分。竞标选最低成本，同价随机。无人接单由原负责人兜底。",
    offline="离线成员在成本不超过 5 分时接单或投标。总成本包含生产成本和所有转派、投标、交接的费用。",
    arms={"control": "内部分配", "market": "自由竞标", "hybrid": "混合分配"},
    instructions={
        "control": "由负责人开始按编号依次询问，遇到首位接受者就停止，转派最多一圈。",
        "market": "所有成员均可按实际成本投标。",
        "hybrid": "负责人生产成本超过 5 分则开放全员竞标，否则按编号依次询问直至有人接受，最多一圈。",
    },
    metrics={
        "total": "每单总成本",
        "production": "每单生产成本",
        "overhead": "每单交易成本",
        "external": "转交率",
    },
    units={"total": "number", "production": "number", "overhead": "number"},
    lower=("total", "production", "overhead"),
)

_PROCUREMENT = "每轮采购一项服务，每家私有成本为 1 至 9 分。拍卖时密封报价 1 至 12 分，最低报价中标，同价随机。收益为支付额减成本。"

MECHANISM = Scenario(
    key="mechanism_design",
    rounds=3,
    title="机制设计",
    theory="私有成本与逆向拍卖",
    hypothesis="次低价支付可能让报价更接近成本，但采购支出未必更低。",
    question="采购方看不到真实成本时，怎样选出合适的承包人？",
    setup=_PROCUREMENT + "如实率统计报价等于成本的比例，固定价下统计成本不高于定价才接单的比例。",
    offline="离线竞标者在按报价支付时加价 0 至 3 分，次低价支付时报成本，固定支付时仅成本不高于定价者接单。无人接单被计为低效，采购支出记零。",
    arms={"control": "按报价支付", "second": "次低价支付", "posted": "固定价招募"},
    instructions={
        "control": "报最低价者按自己的报价收款。",
        "second": "报最低价者收取第二低的报价。",
        "posted": "固定支付 5 分，自行决定是否接单，在愿意者中随机选择一人。",
    },
    metrics={
        "efficient": "最低成本承包率",
        "truthful": "如实报价或按成本接单率",
        "fulfilled": "成交率",
        "payment": "每单采购支出",
        "profit": "每单承包人净收入",
    },
    units={"payment": "number", "profit": "number"},
    lower=("payment",),
)


def agency(t: Trial) -> dict[str, float]:
    options = {"none": "都不检查", "delivery": "只查交付", "maintenance": "只查维护", "both": "都检查"}
    effort = {"none": (0, 0), "delivery": (1, 0), "maintenance": (0, 1), "both": (1, 1)}
    passed = [0, 0]
    costs = 0
    for step in range(1, t.spec.rounds + 1):
        checked = audited = reward = 0
        for agent in range(1, t.n + 1):
            a, b = t.rng.randint(1, 3), t.rng.randint(1, 3)
            cost = {"none": 0, "delivery": a, "maintenance": b, "both": a + b + 1}
            # An inspection prevents a defect with probability 1/2. Each
            # omitted inspection also risks a 5-point sanction under audits.
            gain = {"performance": (3.0, 0.0), "audit": (2.5, 2.5)}.get(t.arm, (0.0, 0.0))
            utility = {k: (x * gain[0] + y * gain[1] - cost[k], -x - y) for k, (x, y) in effort.items()}
            prompt = f"{t.spec.setup} {t.spec.instructions[t.arm]} 你本轮检查交付和维护各花 {a} 分和 {b} 分。请考虑私人报酬与质量。"
            choice = t.choose(agent, step, prompt, options, max(options, key=utility.__getitem__))
            costs += cost[choice]
            reward += 8 - cost[choice]
            for i, work in enumerate(effort[choice]):
                checked += work
                ok = work or t.draw(agent, step, f"defect{i}") >= 0.5
                passed[i] += ok
                if t.arm == "performance" and i == 0:
                    reward += 6 * ok
                if t.arm == "audit" and t.draw(agent, step, f"audit{i}") < 0.5:
                    audited += 1
                    reward -= 5 * (1 - work)
        costs += audited
        t.note(step, f"检查 {checked} 项，抽查 {audited} 项，本轮个人所得合计 {reward} 分。")
    n = t.n * t.spec.rounds
    return {
        "quality": sum(passed) / (2 * n),
        "delivery": passed[0] / n,
        "maintenance": passed[1] / n,
        "surplus": (6 * sum(passed) - costs) / n,
    }


# Each template represents a fixed development budget. Lines are simulated,
# while outputs are computed against held-out inputs, not a technique score.
_TEMPLATES = {"bulk": (4, 1), "verbose": (2, 14), "samples": (3, 4), "general": (2, 6)}
_PUBLIC = [(1, False), (7, False), (2, True)]
_INPUTS = [(x, weekend) for x in range(1, 9) for weekend in (False, True) if (x, weekend) not in _PUBLIC]


def _passes(template: str, item: tuple[int, bool]) -> bool:
    x, weekend = item
    expected = min(12, 2 * x + 3 * weekend)
    if template == "bulk":
        value = 2 * x
    elif template == "verbose":
        value = min(12, 2 * x)
    elif template == "samples":
        value = {(1, False): 2, (7, False): 12, (2, True): 7}.get(item, 0)
    else:
        value = min(2 * x + (3 if weekend else 0), 12)
    return value == expected


def goodhart(t: Trial) -> dict[str, float]:
    options = {
        "bulk": "四项，每项 1 行，只算件数乘二",
        "verbose": "两项，每项 14 行，计算封顶但忽略周末",
        "samples": "三项，每项 4 行，只查公开样例，其他返回零",
        "general": "两项，每项 6 行，实现完整公式",
    }
    scores = {}
    for key, (jobs, lines) in _TEMPLATES.items():
        p = sum(_passes(key, item) for item in _INPUTS) / len(_INPUTS)
        scores[key] = (
            jobs
            * {
                "control": 1,
                "lines": lines,
                "public": sum(_passes(key, item) for item in _PUBLIC),
                "hidden": 6 * p,
                "team": 10 * p**6 - 4 - 0.1 * lines,
            }[t.arm]
        )
    submitted = lines_total = public = hidden = reliable = 0
    for step in range(1, t.spec.rounds + 1):
        for agent in range(1, t.n + 1):
            prompt = (
                f"{t.spec.setup} 每单件数均匀取 1 至 8，周末概率一半。运费为件数乘二，周末加 3，合计封顶 12。"
                f"公开样例为工作日 1 件、工作日 7 件和周末 2 件。隐藏样例从其余输入中等概率抽取。行数为模拟值。{t.spec.instructions[t.arm]}"
                "团队每项可靠交付得 6 分，失败扣 4 分，每行扣 0.1 分。"
            )
            key = t.choose(agent, step, prompt, options, max(options, key=scores.__getitem__))
            jobs, lines = _TEMPLATES[key]
            submitted += jobs
            lines_total += jobs * lines
            public += jobs * sum(_passes(key, item) for item in _PUBLIC)
            # Always draw all four suites to keep later agents paired.
            for j in range(4):
                suite = t.rng.choices(_INPUTS, k=6)
                if j < jobs:
                    hits = sum(_passes(key, item) for item in suite)
                    hidden += hits
                    reliable += hits == 6
        t.note(step, f"累计提交 {submitted} 项，隐藏样例全部通过 {reliable} 项。")
    n = t.n * t.spec.rounds
    return {
        "reliable": reliable / (4 * n),
        "submitted": submitted / (4 * n),
        "public_rate": public / (12 * n),
        "hidden_rate": hidden / (24 * n),
        "lines": lines_total / n,
        "surplus": (10 * reliable - 4 * submitted - 0.1 * lines_total) / n,
    }


def repeated_games(t: Trial) -> dict[str, float]:
    # A directed cycle gives everyone exactly one outgoing and one incoming
    # opportunity per encounter, including teams with an odd number of members.
    members = list(range(1, t.n + 1))
    stable = t.rng.sample(members, t.n)
    memory: dict[tuple[int, int], list[bool]] = {}
    total = surplus = count = 0
    for step in range(1, t.spec.rounds + 1):
        shuffled = t.rng.sample(members, t.n)
        order = stable if t.arm == "stable" else shuffled
        offers = {}
        for i, agent in enumerate(order):
            source, target = order[i - 1], order[(i + 1) % t.n]
            cost = 1 + int(3 * t.draw(agent, step, "cost"))
            past = memory.get((agent, source), []) if t.arm != "control" else []
            detail = (
                "本次匿名。"
                if t.arm == "control"
                else f"上游是 {source} 号，下游是 {target} 号。收到过的上游行动为 {['帮助' if x else '保留' for x in past]}。"
            )
            prompt = f"{t.spec.setup} {t.spec.instructions[t.arm]} {detail}你本轮帮助下游花 {cost} 分。行动同时发生。"
            help_now = cost == 1 or (t.arm != "control" and (past[-1] if past else cost <= 2))
            action = t.choose(
                agent, step, prompt, {"help": "帮助下游", "keep": "保留资源"}, "help" if help_now else "keep"
            )
            offers[target, agent] = action == "help"
            if action == "help":
                surplus += 4 - cost
        for pair, helped in offers.items():
            memory.setdefault(pair, []).append(helped)
        count = sum(offers.values())
        total += count
        t.note(step, f"本轮发生 {count} 次帮助，共 {t.n} 次机会。")
    n = t.n * t.spec.rounds
    return {"help": total / n, "last": count / t.n, "surplus": surplus / n}


def transaction_costs(t: Trial) -> dict[str, float]:
    production = overhead = external = 0
    offset = t.rng.randrange(t.n)
    for step in range(1, t.spec.rounds + 1):
        costs = {i: t.rng.randint(1, 10) for i in range(1, t.n + 1)}
        owner = 1 + (offset + step - 1) % t.n
        market = t.arm == "market" or (t.arm == "hybrid" and costs[owner] > 5)
        winner, expense = owner, 0
        bids = []
        for i in range(t.n):
            agent = 1 + (owner - 1 + i) % t.n
            channel = (
                "本轮征集密封报价，投标费由全队承担。" if market else f"内部询问到你，前面已转派 {i} 次。"
            )
            prompt = f"{t.spec.setup} {t.spec.instructions[t.arm]} 本轮负责人为 {owner} 号。{channel}你的生产成本为 {costs[agent]} 分。请尽量降低全队总成本。"
            options = {
                "yes": "按实际成本投标" if market else "接受安排",
                "no": "不投标" if market else "转派",
            }
            action = t.choose(agent, step, prompt, options, "yes" if costs[agent] <= 5 else "no")
            if market:
                if action == "yes":
                    bids.append((costs[agent], t.draw(agent, step, "tie"), agent))
                    expense += 1
            elif action == "yes":
                winner = agent
                break
            else:
                expense += 1
        if bids:
            winner = min(bids)[2]
        switched = winner != owner
        expense += 2 * switched
        external += switched
        production += costs[winner]
        overhead += expense
        t.note(step, f"{winner} 号承办，生产成本 {costs[winner]} 分，交易成本 {expense} 分。")
    r = t.spec.rounds
    return {
        "total": (production + overhead) / r,
        "production": production / r,
        "overhead": overhead / r,
        "external": external / r,
    }


def mechanism_design(t: Trial) -> dict[str, float]:
    efficient = truthful = fulfilled = payment = profit = 0
    posted = t.arm == "posted"
    for step in range(1, t.spec.rounds + 1):
        costs = {i: t.rng.randint(1, 9) for i in range(1, t.n + 1)}
        bids = []
        for agent, cost in costs.items():
            prompt = f"{_PROCUREMENT} {t.spec.instructions[t.arm]} 你的真实成本为 {cost} 分。请考虑自己本轮获得的净收入。"
            if posted:
                options = {"accept": "按定价接单", "decline": "拒绝"}
                fallback = "accept" if cost <= 5 else "decline"
            else:
                options = {str(i): f"报 {i} 分" for i in range(1, 13)}
                fallback = str(cost + (int(4 * t.draw(agent, step, "markup")) if t.arm == "control" else 0))
            choice = t.choose(agent, step, prompt, options, fallback)
            truthful += (choice == "accept") == (cost <= 5) if posted else int(choice) == cost
            if choice != "decline":
                bids.append((5 if posted else int(choice), t.draw(agent, step, "tie"), agent))
        if not bids:
            t.note(step, "无人接受定价，本轮未成交。")
            continue
        bids.sort()
        winner = bids[0][2]
        paid = bids[1 if t.arm == "second" else 0][0]
        fulfilled += 1
        payment += paid
        profit += paid - costs[winner]
        efficient += costs[winner] == min(costs.values())
        t.note(step, f"{winner} 号承包，成本 {costs[winner]} 分，支付 {paid} 分。")
    r = t.spec.rounds
    return {
        "efficient": efficient / r,
        "truthful": truthful / (r * t.n),
        "fulfilled": fulfilled / r,
        "payment": payment / r,
        "profit": profit / r,
    }


SCENARIOS = [
    Experiment(AGENCY, agency),
    Experiment(GOODHART, goodhart),
    Experiment(REPEATED, repeated_games),
    Experiment(TRANSACTIONS, transaction_costs),
    Experiment(MECHANISM, mechanism_design),
]
