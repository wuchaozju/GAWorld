"""One-month, paired tax-and-transfer microsimulation over a fixed city roster."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from gaworld.economy.finance import calc_net_monthly_salary, employment_status
from gaworld.interview.roster import economic_population
from gaworld.public_sector import policy
from gaworld.research.base_config import base_config

DAYS = 30
SUPPORTED = {"income_tax_exemption", "income_tax_rate_scale", *policy.TRANSFERS}
METRICS = ("disposable", "tax", "transfers", "net_cost")


def _amount(value: Any, maximum: float, label: str) -> float:
    if type(value) not in (int, float) or not 0 <= value <= maximum or not math.isfinite(value):
        raise ValueError(f"{label}须为 0 到 {maximum:g} 之间的有限数值")
    return float(value)


def _arm(economy, rules, residents):
    cfg = policy.derive_economy(economy, rules)
    transfers = policy.transfer_amounts(rules)
    totals = dict.fromkeys(METRICS, 0)
    incomes = []
    for status, gross in residents:
        net, tax = gross, 0.0
        if status == "employed" and gross > 0:
            net, tax, *_ = calc_net_monthly_salary(gross, cfg)
        paid = sum(
            round(transfers[key] * 100) * DAYS
            for key, (group, _) in policy.TRANSFERS.items()
            if group in ("everyone", status)
        )
        tax_cents = round(tax * 100)
        disposable = round(net * 100) + paid
        incomes.append(disposable)
        totals["disposable"] += disposable
        totals["tax"] += tax_cents
        totals["transfers"] += paid
        totals["net_cost"] += paid - tax_cents
    return totals, incomes


def experiment(payload: dict[str, Any]) -> dict[str, Any]:
    lever = payload.get("lever")
    if not isinstance(lever, str) or lever not in SUPPORTED:
        raise ValueError("请选择支持的税收或转移支付参数")
    value = _amount(payload.get("value"), policy.LEVERS[lever]["max"], "候选参数")
    budget = _amount(payload.get("budget"), 1e15, "新增预算")
    if round(value, 2) != value or round(budget, 2) != budget:
        raise ValueError("候选参数和预算最多保留两位小数")
    city = payload.get("city", "")
    if not isinstance(city, str) or city in {".", ".."} or any(c in city for c in ("/", "\\", "\x00")):
        raise ValueError("请选择名册中的城市")

    config = base_config()
    economy = config.get("economy") or {}
    rules = {}
    if (config.get("public_sector") or {}).get("enabled"):
        try:
            _, government = policy.resolve(config)
        except KeyError as exc:
            raise ValueError("当前世界配置中的政府不存在") from exc
        rules = policy.policies_of(government)
    reference = policy.derive_economy(economy, rules)
    baseline_value = rules.get(lever)
    if baseline_value is None:
        baseline_value = (
            reference["tax"].get("monthly_exemption", 5000)
            if lever == "income_tax_exemption"
            else policy.LEVERS[lever]["neutral"]
        )

    roster = economic_population(city)
    residents = []
    seen = set()
    for person in roster:
        if person["id"] in seen:
            raise ValueError("居民名册中存在重复编号")
        seen.add(person["id"])
        try:
            income = float(person["monthly_income"])
        except (ValueError, TypeError):
            continue
        if math.isfinite(income) and income >= 0 and (person.get("employment") or person.get("job")):
            status = employment_status(person)
            # Generated rosters group retirees and students as outside the labour force.
            if status == "not_in_labor_force" and person.get("job"):
                job_status = employment_status({"job": person["job"]})
                if job_status in {"retired", "student"}:
                    status = job_status
            residents.append((status, income))
    if not residents:
        raise ValueError("这份名册中没有同时具备月收入和就业资料的居民")

    control, before = _arm(economy, rules, residents)
    candidate, after = _arm(economy, {**rules, lever: value}, residents)
    changes = [b - a for a, b in zip(before, after, strict=True)]
    by_status = defaultdict(list)
    for (status, _), change in zip(residents, changes, strict=True):
        by_status[status].append(change)
    delta = {key: candidate[key] - control[key] for key in METRICS}
    return {
        "city": city,
        "days": DAYS,
        "lever": lever,
        "baseline_value": baseline_value,
        "value": value,
        "budget": budget,
        "within_budget": delta["net_cost"] <= round(budget * 100),
        "included": len(residents),
        "excluded": len(roster) - len(residents),
        "gained": sum(d > 0 for d in changes),
        "lost": sum(d < 0 for d in changes),
        "unchanged": changes.count(0),
        "control": {key: n / 100 for key, n in control.items()},
        "candidate": {key: n / 100 for key, n in candidate.items()},
        "delta": {key: n / 100 for key, n in delta.items()},
        "groups": [
            {"status": status, "n": len(values), "mean_change": round(sum(values) / len(values) / 100, 2)}
            for status, values in sorted(by_status.items())
        ],
    }
