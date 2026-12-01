"""处室与执行度：政策不是瞬间生效的。

每一根杠杆归一个处室管，处室有能力值。能力有两处用法：

* **规则类杠杆**（税率、社保、报销、最低时薪）—— 能力是推进速度的乘子，
  政策公布后按 ``execution_rate × capacity`` 每日向目标值靠近。
* **转移支付** —— 能力是**登记率**，也就是有多大比例的合资格居民真的被
  登记在册、真的拿到了钱。

两种用法分开，是因为把「数值打折」和「发不出去」混成一个数会让面板上的
「公告 vs 生效」读不出含义。
"""

from __future__ import annotations

from typing import Any

#: 每根杠杆归哪个处室管。
OFFICE_OF: dict[str, str] = {
    "income_tax_exemption": "tax",
    "income_tax_rate_scale": "tax",
    "social_insurance_rate_scale": "social",
    "medical_reimbursement": "medical",
    "min_hourly_wage": "labor",
    "unemployment_benefit_daily": "welfare",
    "pension_daily": "welfare",
    "basic_income_daily": "welfare",
}

#: 转移支付不打折，改用登记率。
TRANSFER_LEVERS = frozenset(
    {"unemployment_benefit_daily", "pension_daily", "basic_income_daily"}
)


def office_of(lever: str) -> str:
    """The office that owns a lever."""
    return OFFICE_OF.get(str(lever), "tax")


def capacity_for(government: dict[str, Any] | None, lever: str) -> float:
    """The capacity of the office that owns a lever, clamped to [0, 1]."""
    offices = (government or {}).get("offices")
    value = offices.get(office_of(lever)) if isinstance(offices, dict) else None
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 1.0


def registration_rate(government: dict[str, Any] | None) -> float:
    """The share of eligible residents the welfare office has on the roll."""
    return capacity_for(government, "unemployment_benefit_daily")


def base_value(lever: str, base_economy: dict[str, Any]) -> Any:
    """What the lever reads before any government touches it.

    This is where the execution curve starts: a new government does not
    begin from zero, it begins from whatever the economy itself says. A
    run's base config is often partial, so a missing setting falls back to
    the economy's own default — the same place ``derive_economy`` looks.
    """
    from gaworld.economy.finance import DEFAULT_ECONOMY_CONFIG

    key = str(lever)
    economy = base_economy if isinstance(base_economy, dict) else {}
    if key == "income_tax_exemption":
        default = DEFAULT_ECONOMY_CONFIG["tax"]["monthly_exemption"]
        return float((economy.get("tax") or {}).get("monthly_exemption", default) or 0.0)
    if key in ("income_tax_rate_scale", "social_insurance_rate_scale"):
        return 1.0
    if key == "medical_reimbursement":
        default = DEFAULT_ECONOMY_CONFIG["social_insurance"]["medical_reimbursement_range"]
        span = (economy.get("social_insurance") or {}).get("medical_reimbursement_range")
        if not isinstance(span, (list, tuple)) or len(span) != 2:
            span = default
        return [float(span[0]), float(span[1])]
    if key == "min_hourly_wage":
        default = DEFAULT_ECONOMY_CONFIG["min_hourly_income"]
        return float(economy.get("min_hourly_income", default) or 0.0)
    return 0.0


def advance(current: Any, target: Any, step: float) -> Any:
    """One day of the curve: move ``current`` a ``step`` of the way to ``target``.

    A ``None`` target means "inherit the economy's own setting", so there is
    nothing to phase in and the value stays ``None``. A pair target (the
    medical reimbursement range) moves both ends independently.
    """
    if target is None:
        return None
    if current is None:
        return target
    if isinstance(target, (list, tuple)):
        if not isinstance(current, (list, tuple)) or len(current) != len(target):
            return [float(target[0]), float(target[1])]
        return [
            round(float(c) + (float(t) - float(c)) * step, 4)
            for c, t in zip(current, target)
        ]
    return round(float(current) + (float(target) - float(current)) * step, 4)


def options_of(ctx) -> dict[str, Any]:
    """The public sector's ``options`` block."""
    section = (getattr(ctx, "config", {}) or {}).get("public_sector") or {}
    options = section.get("options") if isinstance(section, dict) else None
    return options if isinstance(options, dict) else {}


def step_for(ctx, government: dict[str, Any] | None, lever: str) -> float:
    """How far one day moves a rule lever toward its target."""
    try:
        rate = float(options_of(ctx).get("execution_rate", 0.25))
    except (TypeError, ValueError):
        rate = 0.25
    return max(0.0, min(1.0, rate * capacity_for(government, lever)))


def delay_for(ctx) -> int:
    """How many days pass before a policy starts moving."""
    try:
        return max(0, int(options_of(ctx).get("execution_delay_days", 1)))
    except (TypeError, ValueError):
        return 1


__all__ = [
    "OFFICE_OF",
    "TRANSFER_LEVERS",
    "advance",
    "base_value",
    "capacity_for",
    "delay_for",
    "office_of",
    "options_of",
    "registration_rate",
    "step_for",
]
