"""Comparability epochs: which runs may be compared with which.

Several changes made every earlier run incomparable with every later one —
the currency overhaul, the personality corpus rewrite, anchoring income on the
profile, the vehicle-ownership ladder. Each said so in its proposal or the
changelog, and nothing else: a run carried no mark of which side of those
changes it was on, so nothing could stop an analysis from pooling or
differencing runs across them. The AAAI-27 audit names exactly this as a risk
("code, prompt/provider, population and baseline lineage were not saved
together").

An *epoch* is the span between two such changes. Every run, compare-event
directory and parallel-worlds experiment is stamped with the epoch of the code
that produced it, and the places that combine runs refuse to combine across
epochs:

* parallel-worlds replicate pooling skips seeds from another epoch;
* the research evaluator will not call a hypothesis supported or
  contradicted from seeds of different epochs;
* GAWorld-Bench Track C will not give an OK trust gate to comparisons that
  are not from the current epoch.

**When to add an epoch.** When a change alters what a run with *default
configuration* produces, in a way that makes earlier runs incomparable. An
opt-in switch that defaults off (travel, endogenous congestion) is not one:
the config snapshot in the run manifest already tells such runs apart.
Append an :class:`Epoch` to :data:`EPOCHS`; never renumber or edit old ones.

This module is a stdlib-only leaf so the benchmark harness can load it by
path without importing the simulator.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Epoch:
    number: int
    since: str  # ISO date the change landed
    change: str  # what changed, in one line
    affects: tuple[str, ...]  # which quantities moved
    source: str  # where the change is written up


#: Epoch 0 is everything before the first entry.
EPOCHS: tuple[Epoch, ...] = (
    Epoch(
        1,
        "2026-06-18",
        "经济子系统的 hook 注册在失效的模块名下——此前经济模块在仿真里根本没有运行",
        ("economy", "econ_security", "stress"),
        "memory: gaworld-economy-hooks-disabled; tests/test_extension_hooks_resolve.py",
    ),
    Epoch(
        2,
        "2026-07-04",
        "货币系统改造：守恒闭环、税与社保真实代扣、现金约束与信贷",
        ("economy",),
        "docs/proposals/2026-07-04-currency-system-panel.md",
    ),
    Epoch(
        3,
        "2026-08-21",
        "大五人格插件默认开（含情绪个人基线锚 D6）+ 人格语料重写",
        ("personality", "emotion"),
        "docs/proposals/2026-08-21-personality-corpus-rewrite.md",
    ),
    Epoch(
        4,
        "2026-09-19",
        "收入以 profile 声称值为锚（economy.use_profile_income 默认开）",
        ("economy",),
        "docs/proposals/2026-09-19-income-two-sources.md",
    ),
    Epoch(
        5,
        "2026-09-25",
        "出行方式阶梯接入拥车与两轮车拥有权（无两轮车者不再一律判 e-bike）",
        ("transport", "commute"),
        "docs/proposals/2026-09-19-endogenous-road-congestion.md §14",
    ),
    Epoch(
        6,
        "2026-10-03",
        "信息食谱：「社区医生 / 社区卫生服务」不再被当作社区工作者——综合新闻不再算作他们的本行，专业源排回前面",
        ("infosources",),
        "gaworld/infosources/diet.py PROFESSION_TOPICS; tests/test_infosources.py::TestMediaDiet",
    ),
    Epoch(
        7,
        "2026-10-03",
        "加薪 / 裁员概率按月解释（此前按天抽：默认周期一年后中位工资落到最低工资）",
        ("economy", "income", "wealth"),
        "docs/proposals/2026-10-03-monthly-shock-probabilities.md",
    ),
    Epoch(
        8,
        "2026-10-03",
        "随机裁员 30–90 天后工资回到裁员前的 85–100%（此前砍掉的 50–85% 是永久的）",
        ("economy", "income", "wealth"),
        "docs/proposals/2026-10-03-layoff-recovery.md",
    ),
    Epoch(
        9,
        "2026-10-03",
        "家庭插件（默认开）的周末判断改按仿真日历（此前一律当第 1 天是周一）",
        ("family", "perception"),
        "docs/proposals/2026-10-03-travel-leave-and-cost.md §2.1",
    ),
    Epoch(
        10,
        "2026-10-10",
        "出行习惯（默认开）：每人按自身情况有默认交通工具，每次出行有一定概率换用其他方式",
        ("transport", "economy", "traffic"),
        "gaworld/world/mobility.py; tests/test_transport_habit.py",
    ),
    Epoch(
        11,
        "2026-10-10",
        "真实工作（默认开）接单时在整个技能库里按任务搜索技能写进简报（此前只看已挂载的），"
        "交付成功后把用上的技能挂到居民身上，工作记忆里记下运用了哪些技能",
        ("work", "skills", "memory", "cognition"),
        "gaworld/work/skill_lookup.py; tests/test_skill_search.py",
    ),
    Epoch(
        12,
        "2026-10-26",
        "时间合理性层（默认开）：日程里时间与活动对不上的项被挪回合理窗口，"
        "不合时机的动作被降权，模型临时改程提出的新活动要过时间这一关",
        ("schedule", "action", "routine_change"),
        "gaworld/sim/_timefit.py; docs/proposals/2026-10-26-time-plausibility.md",
    ),
    Epoch(
        13,
        "2026-11-10",
        "社会调查/实验拟合度：居民 95% 区间退化成一个点（全员同答）且未覆盖真人均值时，"
        "文献未报离散度则这一项计入水平准确度（此前该塌缩在分数里完全不可见）",
        ("replication", "fidelity_score", "survey"),
        "gaworld/research/replication.py; tests/test_replication.py::DegenerateIntervalTest",
    ),
    Epoch(
        14,
        "2026-11-15",
        "事件影响级联：事件真的改写经济、家庭、日程与环境，且居民对同一事件的预估"
        "按人格/状态/处境分个体（此前事件的全部后果只有一组固定的心理状态增量）",
        ("events", "schedule", "economy", "family", "environment", "cognition"),
        "docs/proposals/2026-11-15-event-impact-cascade.md; gaworld/events/impact.py",
    ),
    Epoch(
        15,
        "2026-11-22",
        "健康子系统（默认开）：身体与心理分成两条 0..1 的轴，随年龄、慢性病、压力与"
        "人生事件变化，并反过来安排就医、买药、体检、请假与医疗支出"
        "（此前健康只作为情绪/压力的一部分被间接表达）",
        ("health", "cognition", "schedule", "economy"),
        "docs/proposals/2026-11-22-agent-health-model.md; gaworld/health/",
    ),
    Epoch(
        16,
        "2026-12-02",
        "公共媒体层（默认开）：城市有电视台、报纸、广播与网络媒体，每天自动播报城市要闻，"
        "居民按各自的媒体习惯与注意力被触达，读到后除了进感知与记忆，还会轻微改动"
        "压力、情绪、经济安全感与城市认同（此前居民只读城外的信息源，城内没有任何媒体）",
        ("media", "stress", "emotion", "econ_security", "city_identity", "perception", "memory"),
        "docs/design/PUBLIC_MEDIA_DESIGN.md; gaworld/media/",
    ),
    Epoch(
        17,
        "2026-12-10",
        "居民在实际交谈中结交朋友，长期失联会移出活跃社交网络，进而改变社交影响",
        ("social", "cognition", "emotion", "relationships"),
        "docs/design/SOCIAL_NETWORK_DESIGN.md; gaworld/social/friendships.py",
    ),
    Epoch(
        18,
        "2026-12-11",
        "外部环境按城市背景生成可观察的变化，允许平稳日，避免将居民反应提前写入广播",
        ("environment", "media", "perception"),
        "gaworld/env/system.py; tests/test_external_environment_bulletin.py",
    ),
    Epoch(
        19,
        "2026-12-13",
        "日内仿真在短暂打断后恢复原安排，按实际活动与时长更新需求，"
        "保护睡眠、保持出行目的地并降低短时间重复完成同一动作的倾向",
        ("schedule", "action", "cognition", "needs", "transport", "social", "memory"),
        "gaworld/sim/_stages.py; tests/test_daily_behavior.py; tests/test_schedule_continuity.py",
    ),
    Epoch(
        20,
        "2026-12-13",
        "日内感知结合当下需求与被打断前的动作，日常反思允许留空。"
        "习惯随近期重复选择变化，仅想起熟人不再算作一次社交接触。",
        ("cognition", "action", "habits", "social", "relationships", "memory"),
        "gaworld/cognition/attention.py; tests/test_habit_adaptation.py; tests/test_social_contact_memory.py",
    ),
)

#: The epoch of the code that is running now.
CURRENT_EPOCH: int = EPOCHS[-1].number if EPOCHS else 0


def describe(epoch: int | None) -> str:
    """One line for reports: what the epoch is, or that it is unknown."""
    if epoch is None:
        return "未标版本（在可比性版本标记之前产生）"
    for item in EPOCHS:
        if item.number == epoch:
            return f"版本 {epoch}（{item.since} 起：{item.change}）"
    if epoch == 0:
        return f"版本 0（{EPOCHS[0].since} 之前）" if EPOCHS else "版本 0"
    return f"版本 {epoch}（本代码不认识，可能来自更新的代码）"


def same_epoch(epochs) -> bool:
    """True when every value is the same epoch. ``None`` (unstamped) only
    matches ``None``: an unstamped run can be from any epoch."""
    values = set(epochs)
    return len(values) <= 1


__all__ = ["CURRENT_EPOCH", "EPOCHS", "Epoch", "describe", "same_epoch"]
