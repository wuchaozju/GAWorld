"""One irreversible request with simultaneous or sequential visibility."""

from .model import Scenario, Trial

SPEC = Scenario(
    key="coordination",
    rounds=4,
    title="协调失灵",
    theory="协调博弈与责任分散",
    hypothesis="明确分工可能减少重复办理。若负责人没空，固定分工也可能增加漏办。",
    question="一张共享工单，怎样避免重复办理，又不让它无人处理？",
    setup=(
        "团队有四轮机会。每人随机从第 1 至 5 轮中的某一轮起有空，第 5 轮表示截止前都无空。"
        "每轮随机排列发言顺序。除依次行动组，成员只看到前几轮记录。办理不可撤销，分工约定靠自觉遵守。"
    ),
    offline=(
        "默认有空就办，下一轮才有空则先认领，看到别人认领就让给对方。"
        "同时认领者各自继续办理。有分工时完全遵守约定。轮次不代表实际耗时。"
    ),
    arms={
        "control": "无约定",
        "owner": "指定负责人",
        "first_claim": "先认领先办",
        "sequential": "依次行动",
        "backup": "到期交接",
    },
    instructions={
        "control": "系统没有指定负责人。",
        "owner": "只由指定负责人办理，即使负责人没空，其他人也不接手。",
        "first_claim": "先认领，再由最先认领者办理。同轮按记录顺序决定先后。",
        "sequential": "成员依次行动，可以看到本轮排在自己之前的行动。",
        "backup": "前三轮只由负责人办理。若仍未办，第四轮只由后备人选接手。",
    },
    metrics={
        "once": "恰好办理一次率",
        "missed": "漏办率",
        "repeated": "重复办理率",
        "start_count": "首次办理轮次（漏办记 5）",
    },
    lower=("missed", "repeated", "start_count"),
    units={"start_count": "number"},
)


def _intent(
    arm: str, agent: int, ready: int, step: int, claims: list[int], responsible: int, done: bool
) -> str:
    if done:
        return "wait"
    if arm in {"owner", "backup"}:
        return "execute" if agent == responsible and ready <= step else "wait"
    if arm == "first_claim":
        if not claims:
            return "claim" if ready <= step + 1 else "wait"
        return "execute" if claims[0] == agent and ready <= step else "wait"
    if claims and agent not in claims:
        return "wait"
    if ready <= step:
        return "execute"
    return "claim" if ready == step + 1 else "wait"


def simulate(t: Trial) -> dict[str, float]:
    people = list(range(1, t.n + 1))
    ready = {agent: t.rng.randint(1, 5) for agent in people}
    owner, backup = t.rng.sample(people, 2)
    convention = SPEC.instructions[t.arm]
    if t.arm != "sequential":
        convention += "每轮同时行动，同轮记录随机排序，下一轮才可见。"
    if t.arm in {"owner", "backup"}:
        convention += f"负责人是 {owner} 号。"
    if t.arm == "backup":
        convention += f"后备人选是 {backup} 号。"
    claims: list[int] = []
    completed: list[int] = []
    first = 5
    for step in range(1, SPEC.rounds + 1):
        responsible = backup if t.arm == "backup" and step == 4 else owner
        prior_claims = claims.copy()
        prior_done = completed.copy()
        for agent in t.rng.sample(people, t.n):
            seen_claims = claims if t.arm == "sequential" else prior_claims
            seen_done = completed if t.arm == "sequential" else prior_done
            prompt = (
                "请在第四轮结束前让团队把同一张工单恰好办理一次。办理不可撤销。"
                f"你从第 {ready[agent]} 轮起才能办理。认领只表示意愿，不算办理。{convention}"
                f"可见的认领顺序为 {seen_claims}，已办理的成员编号为 {seen_done}。"
            )
            options = {"wait": "等待", "claim": "认领"}
            if ready[agent] <= step:
                options["execute"] = "立即办理"
            intent = _intent(t.arm, agent, ready[agent], step, seen_claims, responsible, bool(seen_done))
            action = t.choose(agent, step, prompt, options, intent)
            if action == "claim" and agent not in claims:
                claims.append(agent)
            elif action == "execute":
                first = min(first, step)
                completed.append(agent)
        t.note(step, f"累计认领顺序 {claims}，办理记录 {completed}，共办理 {len(completed)} 次。")
    return {
        "once": float(len(completed) == 1),
        "missed": float(not completed),
        "repeated": float(len(completed) > 1),
        "start_count": float(first),
    }
