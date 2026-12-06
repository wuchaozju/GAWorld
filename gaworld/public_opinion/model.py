"""居民对现任政府的态度。

态度有两个来源：

* **LLM**（默认）—— 把居民身上正在发生的事实和现行政策交给模型，让它说
  一句话并给一个 0–100 的支持度；成本约每天每人一次。
* **确定性**（``opinion_source: deterministic``）—— 按可观测事件推导，既是
  模型挂掉时的降级路径，也是可复现的对照模式。

**事实决定方向，模型只解释和上色。** LLM 拿到的答案被夹在确定性结论的
±:data:`SWING` 以内，所以模型故障时可以无损回落，两条轨道也永远可比。
"""

from __future__ import annotations

import re
from typing import Any

#: 支持度与信任都归一到 [0, 1]。
NEUTRAL = 0.5

#: 每件事实的权重（确定性模式）。
WEIGHTS: dict[str, float] = {
    "unemployment_benefit_paid": 0.05,
    "unemployment_benefit_missed": -0.08,
    "pension_paid": 0.03,
    "pension_missed": -0.06,
    "basic_income_paid": 0.04,
    "not_registered": -0.07,
    "benefit_cut": -0.09,
    "policy_change": 0.0,
    "disaster_loss": -0.10,
    "service_unmet": -0.04,
}

#: LLM 的支持度相对确定性结论的最大摆动。
SWING = 0.15

#: 每天向中性回归的比例（遗忘）。
FORGET = 0.98

#: 支持度怎么写在模型答案里。
_LABELLED = re.compile(r"(?:支持度|满意度|信心)\D{0,4}(\d{1,3})")
_BARE = re.compile(r"(\d{1,3})")


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    """Keep a score inside its range."""
    return max(low, min(high, float(value)))


def forget(current: float) -> float:
    """Yesterday's attitude fades a little."""
    return NEUTRAL + (float(current) - NEUTRAL) * FORGET


def _employment_status(agent: dict[str, Any]) -> str:
    """A resident's employment status, however the profile spells it."""
    economy = agent.get("economy")
    if isinstance(economy, dict):
        status = str(economy.get("employment_status") or "")
        if status:
            return status
    employment = agent.get("employment")
    if isinstance(employment, dict):
        return str(employment.get("status") or "")
    return str(employment or "")


def facts_for(agent: dict[str, Any], dossier: dict[str, Any]) -> list[str]:
    """The things that happened to a resident that the government answers for.

    ``dossier`` is :func:`gaworld.public_sector.state.resident_dossier` —
    what the government did for this resident.

    A transfer is only "missed" when the resident was **on the roll** and
    still got nothing: that is the government failing someone it had
    promised. Being left off the roll is a different, sharper complaint.
    Before the first settlement nobody is on the roll yet, so nobody is
    being failed either — the facts are simply empty.
    """
    facts: list[str] = []
    paid = dossier.get("paid") or {}
    registered = dossier.get("registered") or {}
    employment = _employment_status(agent)
    if employment == "unemployed":
        if paid.get("unemployment_benefit_daily"):
            facts.append("unemployment_benefit_paid")
        elif registered.get("unemployment_benefit_daily"):
            facts.append("unemployment_benefit_missed")
    if employment == "retired":
        if paid.get("pension_daily"):
            facts.append("pension_paid")
        elif registered.get("pension_daily"):
            facts.append("pension_missed")
    if paid.get("basic_income_daily"):
        facts.append("basic_income_paid")
    if dossier.get("cut"):
        facts.append("benefit_cut")
    if registered and not any(bool(value) for value in registered.values()):
        facts.append("not_registered")
    security = float((agent.get("state") or {}).get("econ_security", NEUTRAL) or NEUTRAL)
    if security < 0.35:
        facts.append("disaster_loss")
    if dossier.get("grievance"):
        facts.append("service_unmet")
    return facts


def deterministic_update(current: float, facts: list[str]) -> float:
    """The support a resident ends the day with, given what happened.

    Yesterday's attitude fades a little; today's events land on top.
    """
    delta = sum(WEIGHTS.get(fact, 0.0) for fact in facts or [])
    return clamp(forget(current) + delta)


def clamp_to_baseline(value: float, baseline: float, swing: float = SWING) -> float:
    """Keep a model's answer near what the facts already imply."""
    base = float(baseline)
    return clamp(min(base + swing, max(base - swing, float(value))))


def parse_support(raw: str, baseline: float, swing: float = SWING) -> tuple[float, str]:
    """Read a support score out of the model's answer.

    The model is asked to answer around the baseline the facts already
    imply, so a wild number is clamped rather than obeyed: the facts
    decide the verdict, the model explains and colours it.
    """
    text = str(raw or "").strip()
    match = _LABELLED.search(text) or _BARE.search(text)
    if not match:
        # The resident said something without a number: keep the words, and
        # let the facts carry the verdict.
        return clamp(baseline), text[:160]
    try:
        score = int(match.group(1))
    except (TypeError, ValueError):
        return clamp(baseline), text[:160]
    score = max(0, min(100, score))
    return clamp_to_baseline(score / 100.0, baseline, swing), text[:160]


def prompt_for(
    agent: dict[str, Any],
    facts: list[str],
    baseline: float,
    government_name: str,
    policies: dict[str, Any],
) -> str:
    """The prompt that asks one resident what they make of the government."""
    from gaworld.public_sector import policy as ps_policy

    lines = "\n".join(f"- {fact}" for fact in facts) or "- 今天没什么特别的事"
    readable = "；".join(ps_policy.policy_lines(policies)) or "沿用现行规定"
    return f"""
你是{agent.get("name", "一个居民")}，{agent.get("age", "")}岁，职业是{agent.get("job", "")}。
你对这个城市的管理者一向{agent.get("values", "看重实际")}。

本市现任政府：{government_name}
现行政策：{readable}

你最近遇到的事：
{lines}

系统根据这些事算出的基准态度是 {round(baseline * 100)} 分（0 最不满，100 最支持）。
请用一句中文说明你对现任政府的看法，并给出 0–100 的支持度。
支持度与基准的差距不要超过 20 分。格式：
看法：<一句话>
支持度：<0-100 的整数>
""".strip()


def aggregate(agents: list[dict[str, Any]], read) -> dict[str, Any]:
    """The day's opinion, aggregated.

    ``read`` pulls one resident's attitude record out.
    """
    supports: list[float] = []
    trusts: list[float] = []
    by_age: dict[str, list[float]] = {}
    by_income: dict[str, list[float]] = {}
    grievances: list[str] = []
    for agent in agents or []:
        record = read(agent)
        if not record:
            continue
        support = float(record.get("support", NEUTRAL) or 0.0)
        trusts.append(float(record.get("trust", NEUTRAL) or 0.0))
        supports.append(support)
        age = int(agent.get("age", 0) or 0)
        band = "young" if age < 30 else ("working" if age < 60 else "old")
        by_age.setdefault(band, []).append(support)
        income = float(((agent.get("economy") or {}).get("daily_income")) or 0.0)
        tier = "low" if income < 200 else ("middle" if income < 500 else "high")
        by_income.setdefault(tier, []).append(support)
        if record.get("grievance"):
            grievances.append(str(record["grievance"]))
    histogram = [0, 0, 0, 0, 0]
    for support in supports:
        histogram[min(4, max(0, int(support * 5)))] += 1
    # The most complained-about things first; ties keep the order they came in.
    counts: dict[str, int] = {}
    for grievance in grievances:
        counts[grievance] = counts.get(grievance, 0) + 1
    top = sorted(counts.items(), key=lambda item: -item[1])[:3]
    return {
        "residents": len(supports),
        "mean_support": round(sum(supports) / len(supports), 4) if supports else NEUTRAL,
        "mean_trust": round(sum(trusts) / len(trusts), 4) if trusts else NEUTRAL,
        "histogram": histogram,
        "by_age": {band: round(sum(values) / len(values), 4) for band, values in by_age.items()},
        "by_income": {tier: round(sum(values) / len(values), 4) for tier, values in by_income.items()},
        "top_grievances": [text for text, _ in top],
    }


__all__ = [
    "NEUTRAL",
    "SWING",
    "WEIGHTS",
    "aggregate",
    "clamp",
    "clamp_to_baseline",
    "deterministic_update",
    "facts_for",
    "forget",
    "parse_support",
    "prompt_for",
]
