"""An excludable quota versus voluntary restraint on a shared service."""

from .model import Scenario, Trial

SPEC = Scenario(
    key="commons",
    rounds=3,
    title="公地悲剧",
    theory="奥斯特罗姆的公共池资源治理",
    hypothesis="个人配额让占用额度的人承担急件失败的风险，可能减少抢占，也可能让别人的剩余额度闲置。",
    question="给每人划定额度，能否为紧急任务留出容量？常规核验要付出多少代价？",
    setup="连续三轮，每轮每人先核验三份记录，再提交一项紧急任务。全队每轮实时额度为人数的两倍。缓存免费，但有 20% 的概率过时。超额核验改用缓存，超额急件失败。损失包括过时、漏办和模拟调用费。",
    offline="离线智能体按避免过时的预期收益选择实时核验量。超出第一份后，每次扣除一份均摊的急件风险，个人配额下自己承担全部风险。若三份合计预期损失不超过漏办一件急件的损失，就遵守书面倡议。收费时再扣调用费。",
    arms={"control": "自由使用", "guidance": "书面倡议", "quota": "个人配额", "price": "按次收费"},
    instructions={
        "control": "所有人共享额度，不另设限制。",
        "guidance": "团队倡议把实时额度留给急件，所有常规核验都用缓存。系统不强制执行。",
        "quota": "额度均分，每人每轮最多调用两次，余量不能转让。",
        "price": "共享额度。每次成功调用都从调用者的模拟收益中扣 1 分。",
    },
    metrics={
        "urgent_rate": "急件完成率",
        "fresh_rate": "核验版本正确率",
        "calls_count": "每人每轮调用次数",
        "loss_count": "每人每轮损失（分）",
    },
    lower=("calls_count", "loss_count"),
    units={"calls_count": "number", "loss_count": "number"},
)

_OPTIONS = {"cache": "全部用缓存", "one": "第一份实时核验", "two": "前两份实时核验", "live": "三份都实时核验"}
_READS = tuple(_OPTIONS)  # index = number of live reads


def _policy(t: Trial, losses: list[int]) -> str:
    if t.arm == "guidance" and sum(losses) * 0.2 <= 4:
        return "cache"
    price = 1 if t.arm == "price" else 0
    risk = 4 if t.arm == "quota" else 4 / t.n
    count = sum(loss * 0.2 > price + (risk if i else 0) for i, loss in enumerate(losses))
    return _READS[count]


def simulate(t: Trial) -> dict[str, float]:
    urgent = fresh = calls = loss = 0
    agents = range(1, t.n + 1)
    previous = ""
    for step in range(1, SPEC.rounds + 1):
        requests = [(agent, 3) for agent in agents]  # index 3 is the mandatory urgent task
        stakes = {}
        for agent in agents:
            losses = sorted((t.rng.randint(2, 9) for _ in range(3)), reverse=True)
            stakes.update({(agent, i): value for i, value in enumerate(losses)})
            prompt = (
                f"{SPEC.setup} 实时核验每份消耗一次调用，每个急件消耗一次。先随机分配申请的实时核验，再随机分配急件。"
                f"请尽量减少损失。你这轮三份记录过时的损失依次为 {losses} 分，漏办自己的急件损失 4 分。"
                f"{SPEC.instructions[t.arm]}{previous}请决定实时核验哪几份。"
            )
            choice = t.choose(agent, step, prompt, _OPTIONS, _policy(t, losses))
            requests.extend((agent, i) for i in range(_READS.index(choice)))

        # Index priority and staleness by the potential request, even when
        # that request wasn't submitted in another arm of this same trial.
        requests.sort(key=lambda item: (item[1] == 3, t.draw(item[0], step, f"priority{item[1]}")))
        used = dict.fromkeys(agents, 0)
        granted: set[tuple[int, int]] = set()
        for agent, index in requests:
            if len(granted) >= 2 * t.n or (t.arm == "quota" and used[agent] >= 2):
                continue
            used[agent] += 1
            granted.add((agent, index))
        stale = [
            v
            for (agent, i), v in stakes.items()
            if (agent, i) not in granted and t.draw(agent, step, f"cache{i}") < 0.2
        ]
        done = sum((agent, 3) in granted for agent in agents)
        correct = 3 * t.n - len(stale)
        points = sum(stale) + 4 * (t.n - done) + (len(granted) if t.arm == "price" else 0)
        urgent += done
        fresh += correct
        calls += len(granted)
        loss += points
        previous = (
            f"全队第 {step} 轮申请 {len(requests) - t.n} 次实时核验，获批 {len(granted) - done} 次，"
            f"版本正确 {correct}/{3 * t.n}，急件完成 {done}/{t.n}，损失 {points} 分。"
        )
        t.note(step, previous)
    jobs = t.n * SPEC.rounds
    return {
        "urgent_rate": urgent / jobs,
        "fresh_rate": fresh / (3 * jobs),
        "calls_count": calls / jobs,
        "loss_count": loss / jobs,
    }
