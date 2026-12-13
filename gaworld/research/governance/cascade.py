"""Sequential judgments from noisy private signals under three disclosure rules."""

from .model import Scenario, Trial

SPEC = Scenario(
    key="cascade",
    rounds=1,
    title="信息级联",
    theory="信息级联与社会学习",
    hypothesis="早期判断被反复转述时，后来者可能高估证据的一致性。只公开原始线索或许能减少误判。",
    question="前面的人先收到了错误线索，公开判断还是公开原始证据更容易纠错？",
    setup=(
        "货物随机送到甲、乙两仓之一。成员依次判断，每人收到一条私人线索。"
        "实验让首位成员的线索出错，9 人及以上时让前两位出错。之后每条线索独立地有 70% 机会正确。"
        "成员只知道标称准确率。后段指刻意误导结束后的全部成员。"
    ),
    offline=(
        "把自己的线索和每条可见记录各算一票，平票时采纳自己的线索。"
        "若看板只公布判断，重复转述同一信息也会被当成多票。"
    ),
    arms={"control": "独立判断", "board": "公开判断", "raw": "只传原始线索"},
    instructions={
        "control": "各自独立判断，看不到先前成员的记录。",
        "board": "看板依次公布每位成员的最终判断，隐藏私人线索。",
        "raw": "看板只依次公布每位成员收到的原始线索，隐藏其判断。",
    },
    metrics={
        "accuracy": "判断正确率",
        "late_accuracy": "后段正确率",
        "override": "有正确线索却改错的成员占比",
        "signal_accuracy": "原始线索正确率",
    },
    lower=("override",),
)

_WAREHOUSES = {"a": "甲仓", "b": "乙仓"}


def simulate(t: Trial) -> dict[str, float]:
    truth, wrong = t.rng.sample(list(_WAREHOUSES), 2)
    prefix = 2 if t.n >= 9 else 1
    signals = [wrong if i < prefix or t.rng.random() >= 0.7 else truth for i in range(t.n)]
    choices: list[str] = []
    board: list[str] = []
    for agent, signal in enumerate(signals, 1):
        records = "、".join(_WAREHOUSES[item] for item in board) or "无"
        prompt = (
            "一批货物已送到甲仓或乙仓，两种情况事先等可能。请判断实际收货仓库。"
            f"你的独立检测结果为{_WAREHOUSES[signal]}，检测标称准确率为 70%。"
            f"{SPEC.instructions[t.arm]}可见记录按先后顺序为 {records}。"
        )
        # One vote for each visible entry and one for the new private signal.
        votes = [*board, signal]
        intent = signal if votes.count(signal) * 2 >= len(votes) else ("b" if signal == "a" else "a")
        verdict = t.choose(agent, 1, prompt, _WAREHOUSES, intent)
        choices.append(verdict)
        if t.arm == "board":
            board.append(verdict)
        elif t.arm == "raw":
            board.append(signal)
    t.note(1, f"实际收货方是{_WAREHOUSES[truth]}。{t.n} 人中 {choices.count(truth)} 人判断正确。")
    return {
        "accuracy": choices.count(truth) / t.n,
        "late_accuracy": choices[prefix:].count(truth) / (t.n - prefix),
        "override": sum(s == truth and v != truth for s, v in zip(signals, choices, strict=True)) / t.n,
        "signal_accuracy": signals.count(truth) / t.n,
    }
