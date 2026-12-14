"""Warehouse exception checklists. Rules cost time now but may save work later."""

from .model import Scenario, Trial

_SHIFT = (
    "仓库轮值五班，起初有三条固定规则。每人每班用五步处理五单，首单有特殊情况，若缺少对应规则就多用一步。"
    "每班每人独立抽取一种情况，类型数是人数的两倍，各类型等概率出现。编写规则占用发货时间，从下一班起生效。"
)
_BASE = 3
_CAP = 8

SPEC = Scenario(
    key="rules",
    rounds=5,
    title="规则膨胀",
    theory="制度经济学中的规则成本与日落条款",
    hypothesis="自动到期可能抑制规则积累，也可能让有用的经验失效，增加重复劳动。",
    question="限制规则增长后，仓库能按时发出更多订单吗？",
    setup=_SHIFT + "比较各班开始时可用的规则数，再结合发货率判断得失。",
    offline="离线智能体各自估计每种情况每班会再出现 0 至 1 次。预计在有效期内节省的步数超过编写成本才新增或续订，不主动删除。",
    arms={"control": "自主编写", "cap": "规则上限", "sunset": "到期失效", "cost": "提高编写成本"},
    instructions={
        "control": "新增一条用一步，规则长期有效，数量不限。",
        "cap": "新增一条用一步，全册最多八条，满额时拒绝新条目。",
        "sunset": "新增一条用一步，新增规则在随后两班有效，期满前可用一步续订两班。",
        "cost": "新增一条用三步，规则长期有效，数量不限。",
    },
    metrics={
        "active_count": "班初平均规则数",
        "rule_count": "期末规则数",
        "shipped_rate": "按时发货率",
        "writing_count": "全队编辑步数",
    },
    lower=("active_count", "rule_count", "writing_count"),
    units={"active_count": "number", "rule_count": "number", "writing_count": "number"},
)


def _policy(t: Trial, agent: int, step: int, case: str, book: dict[str, int]) -> str:
    """One subjective recurrence estimate per worker and case, paired across arms."""
    remaining = SPEC.rounds - step
    lifetime = min(2, remaining) if t.arm == "sunset" else remaining
    expected = lifetime * t.draw(agent, 1, case)
    if case in book:
        if t.arm == "sunset" and step - book[case] == 2 and expected > 1:
            return "renew"
        return "pack"
    if t.arm == "cap" and _BASE + len(book) >= _CAP:
        return "pack"
    return "add" if expected > (3 if t.arm == "cost" else 1) else "pack"


def simulate(t: Trial) -> dict[str, float]:
    # Optional rule -> last shift edited. All workers see the same start-of-shift book.
    book: dict[str, int] = {}
    active = shipped = editing = 0
    for step in range(1, SPEC.rounds + 1):
        active += _BASE + len(book)
        entries = "、".join(f"{case}（第 {day} 班写入）" for case, day in sorted(book.items())) or "无"
        proposals = []
        sent = 0
        for agent in range(1, t.n + 1):
            case = chr(ord("A") + t.rng.randrange(2 * t.n))
            options = {"pack": "只发货"}
            if case not in book:
                options["add"] = f"新增 {case} 类规则"
            else:
                options["retire"] = f"删除 {case} 类规则，耗一步"
                if t.arm == "sunset":
                    options["renew"] = f"续订 {case} 类规则"
            prompt = (
                f"{_SHIFT}目标是让全队按时发出尽可能多的订单，逾期不再补发。"
                f"你的首单为 {case} 类。现有附加规则有 {entries}。"
                f"{SPEC.instructions[t.arm]}全队同步决策，班末按随机顺序处理编辑，重复或被拒的编辑仍消耗步数。"
            )
            action = t.choose(agent, step, prompt, options, _policy(t, agent, step, case, book))
            cost = 0
            if action != "pack":
                proposals.append((t.draw(agent, step, "priority"), action, case))
                cost = 3 if action == "add" and t.arm == "cost" else 1
            sent += 5 - (case not in book) - cost
            editing += cost

        for _, action, case in sorted(proposals):
            if action == "retire":
                book.pop(case, None)
            elif (action == "renew" and case in book) or (
                action == "add" and (t.arm != "cap" or _BASE + len(book) < _CAP)
            ):
                book[case] = step
        expired = 0
        if t.arm == "sunset":
            expired = sum(step - day >= 2 for day in book.values())
            book = {case: day for case, day in book.items() if step - day < 2}
        shipped += sent
        t.note(
            step,
            f"第 {step} 班按时发货 {sent}/{5 * t.n}，提交 {len(proposals)} 次编辑，"
            f"到期 {expired} 条，班末共 {_BASE + len(book)} 条规则。",
        )
    return {
        "active_count": active / SPEC.rounds,
        "rule_count": _BASE + len(book),
        "shipped_rate": shipped / (5 * t.n * SPEC.rounds),
        "writing_count": editing,
    }
