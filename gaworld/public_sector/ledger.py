"""政府的账本：进多少、出多少、欠多少，以及做得好不好。

账本和「每天改写经济规则」是同一件事，所以留在公共部门的核心里，不单独
成插件。收入端由经济模块的 ``move_government_pool`` 逐笔记账，支出端是
转移支付 + 医保报销 + 行政成本 + 债务利息。
"""

from __future__ import annotations

from typing import Any

#: 年化收入取近多少天的流水。
REVENUE_WINDOW_DAYS = 30

#: 每天的利息按年利率的 1/365 计。
DAILY_INTEREST = 0.03 / 365.0


def annualized_revenue(rows: list[dict[str, Any]]) -> float:
    """The last window of inflow, scaled to a year."""
    window = list(rows[-REVENUE_WINDOW_DAYS:])
    if not window:
        return 0.0
    total = sum(float(row.get("revenue") or 0.0) for row in window)
    return round(total * (365.0 / len(window)), 2)


def deficit_ratio(debt: float, annualized: float) -> float:
    """The debt over the annualized revenue."""
    if annualized <= 0:
        return 1.0 if debt > 0 else 0.0
    return round(debt / annualized, 4)


def austerity_factor(debt: float, annualized: float, limit: float, adjustable: float) -> float:
    """The share of adjustable spending that survives the deficit brake.

    Solves ``(debt − c·adjustable) / revenue ≤ limit`` for ``c``: below the
    limit nothing is cut, and a hole too big to close cuts as much as the
    brake allows — never less than half the adjustable budget in one step.
    """
    if debt <= 0 or annualized <= 0 or adjustable <= 0:
        return 1.0
    need = (debt - limit * annualized) / adjustable
    if need <= 0:
        return 1.0
    if need >= 1.0:
        return 0.5
    return round(need, 4)


def policy_response(policy_name: str, *, debt: float, annualized: float, limit: float) -> str:
    """What the deficit policy demands today: "", "austerity" or "freeze"."""
    if policy_name == "debt" or debt <= 0:
        return ""
    if deficit_ratio(debt, annualized) <= limit:
        return ""
    return str(policy_name)


def gini_of(values: list[float]) -> float:
    """The Gini coefficient of a list of non-negative numbers."""
    data = sorted(float(v) for v in values if v is not None)
    total = sum(data)
    if len(data) < 2 or total <= 0:
        return 0.0
    weighted = sum((index + 1) * value for index, value in enumerate(data))
    n = len(data)
    return round((2.0 * weighted) / (n * total) - (n + 1.0) / n, 4)


def _employment_status(agent: dict[str, Any]) -> str:
    """A resident's employment status, however the profile spells it."""
    employment = agent.get("employment")
    if isinstance(employment, dict):
        return str(employment.get("status") or "")
    if employment:
        return str(employment)
    economy = agent.get("economy")
    if isinstance(economy, dict):
        return str(economy.get("employment_status") or "")
    return ""


def metrics(agents: list[dict[str, Any]]) -> dict[str, Any]:
    """The day's performance numbers, read off the residents themselves."""
    incomes: list[float] = []
    employed = 0
    total = 0
    for agent in agents or []:
        if not isinstance(agent, dict):
            continue
        econ = agent.get("economy")
        if not isinstance(econ, dict):
            continue
        total += 1
        status = _employment_status(agent)
        if status and status != "unemployed":
            employed += 1
        income = econ.get("daily_income")
        if income is None:
            income = econ.get("lifetime_income", 0.0)
        incomes.append(float(income or 0.0))
    incomes.sort()
    median = 0.0
    if incomes:
        middle = len(incomes) // 2
        if len(incomes) % 2:
            median = incomes[middle]
        else:
            median = (incomes[middle - 1] + incomes[middle]) / 2.0
    return {
        "unemployment_rate": round(1.0 - (employed / total), 4) if total else 0.0,
        "gini": gini_of(incomes),
        "median_income": round(median, 2),
        "residents": total,
    }


__all__ = [
    "DAILY_INTEREST",
    "REVENUE_WINDOW_DAYS",
    "annualized_revenue",
    "austerity_factor",
    "deficit_ratio",
    "gini_of",
    "metrics",
    "policy_response",
]
