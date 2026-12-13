"""Volunteer’s dilemma with an assigned duty or lower personal opportunity cost."""

from .model import Scenario, Trial

SPEC = Scenario(
    key="volunteer",
    rounds=4,
    title="搭便车",
    theory="志愿者困境与公共品供给",
    hypothesis="代班降低了报名成本，可能既减少空缺又增加重复报名。轮值则让成员知道谁会承担任务。",
    question="只需一人值班，轮值和代班哪种方式能减少空缺，又避免多人重复报名？",
    setup=(
        "若四轮结束仍无人报名，服务中断会让每人损失 8 小时。"
        "每名报名者需值班 1 小时并补做原工作 3 小时。报名不可撤销，每轮同时行动，下一轮才能看到名单。"
        "不报名不一定是搭便车，行动记录无法证明动机。"
    ),
    offline=(
        "无人报名时，每轮按单次志愿者困境的对称混合策略抽签，概率为 1 − (个人成本 / 8)^(1 / (人数 − 1))。"
        "轮值组则由当值者直接报名。这只是行为假设，未求解四轮动态均衡。"
    ),
    arms={"control": "自愿报名", "rotation": "点名轮值", "cover": "后备代班"},
    instructions={
        "control": "由成员自行决定是否报名。",
        "rotation": "按轮值表由本周当值的人报名，其他人无需报名。",
        "cover": "后备人员会接手报名者原有的工作，报名者只需付出 1 小时。",
    },
    metrics={
        "once": "恰好一人报名率",
        "missed": "无人报名率",
        "repeated": "多人报名率",
        "first_share": "首轮报名人数占比",
    },
    lower=("missed", "repeated"),
)


def simulate(t: Trial) -> dict[str, float]:
    duty = t.rng.randint(1, t.n)
    instruction = SPEC.instructions[t.arm]
    if t.arm == "rotation":
        instruction += f"本周是 {duty} 号当值。"
    cost = 1 if t.arm == "cover" else 4
    threshold = 1 - (cost / 8) ** (1 / (t.n - 1))
    signed: list[int] = []
    first = 0
    for step in range(1, SPEC.rounds + 1):
        prompt = (
            "团队需要一人值班。第四轮结束仍无人报名，服务中断会让每人损失 8 小时。"
            "值班需 1 小时，通常还要补做原工作 3 小时。重复报名不能增加收益。"
            f"{instruction}每轮同时行动，报名不可撤销，每人只计一次。截至本轮开始已报名的成员编号为 {signed}。"
        )
        new = []
        for agent in range(1, t.n + 1):
            willing = agent == duty if t.arm == "rotation" else t.draw(agent, step) < threshold
            intent = "join" if not signed and willing else "wait"
            action = t.choose(agent, step, prompt, {"join": "报名", "wait": "不新增报名"}, intent)
            if action == "join" and agent not in signed:
                new.append(agent)
        signed.extend(new)
        if step == 1:
            first = len(signed)
        t.note(step, f"新增报名 {new}，累计 {len(signed)} 人报名。")
    return {
        "once": float(len(signed) == 1),
        "missed": float(not signed),
        "repeated": float(len(signed) > 1),
        "first_share": first / t.n,
    }
