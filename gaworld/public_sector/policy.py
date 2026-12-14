"""Governments and their policies, as pure functions over config.

A government is ``{"name", "description", "policies"}``. Its policies are
levers on rules the economy already runs (income tax, social insurance,
medical reimbursement, minimum wage) plus three transfers the public sector
pays itself (unemployment benefit, pension, basic income). Everything here is
deterministic and touches no simulation state, so the plugin and the
dashboard read the same answer.

The economy is always re-derived from the *base* economy config — the one the
run started with — rather than from whatever the previous government left, so
switching welfare → minimal → welfare lands exactly where the first welfare
term did.

:data:`LEVERS` is the one catalogue of those levers: their names, the shape
and range of their values, and the value that means "no change". The
dashboard builds its decree form from it, so the browser and the simulator
cannot disagree about what a policy is.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

#: Insurance rates the scale applies to. The housing fund is the resident's
#: own savings, not a levy, so it stays out.
SCALED_SI_RATES = ("pension_rate", "medical_rate", "unemployment_rate")

#: Upper bound on a rate scale: at 2x the top bracket is 90%.
MAX_RATE_SCALE = 2.0

#: Transfer policy key -> (recipients, label shown to residents).
TRANSFERS: dict[str, tuple[str, str]] = {
    "unemployment_benefit_daily": ("unemployed", "失业救济"),
    "pension_daily": ("retired", "养老金"),
    "basic_income_daily": ("everyone", "基本收入"),
}

#: Every lever a government can pull, with the shape of its value and the
#: value that means "no change". The dashboard renders its decree form from
#: this table, so a lever added here shows up in the panel without a second
#: edit in the browser.
#:
#: ``kind`` is one of:
#:
#: - ``number`` — a single number, clamped into ``[min, max]``;
#: - ``scale`` — a multiplier on the economy's own rates (1.0 = unchanged);
#: - ``pair`` — ``[lower, upper]``, the range a random draw is taken from.
#:
#: ``neutral`` is what a decree resets the lever to; ``None`` means "inherit
#: the economy's own setting", which is why ``min_hourly_wage`` and
#: ``medical_reimbursement`` have no neutral *number*.
LEVERS: dict[str, dict[str, Any]] = {
    "income_tax_exemption": {
        "label": "个税起征点",
        "unit": "元/月",
        "kind": "number",
        "min": 0.0,
        "max": 100000.0,
        "neutral": None,
    },
    "income_tax_rate_scale": {
        "label": "个税税负",
        "unit": "倍",
        "kind": "scale",
        "min": 0.0,
        "max": MAX_RATE_SCALE,
        "neutral": 1.0,
    },
    "social_insurance_rate_scale": {
        "label": "社保缴费",
        "unit": "倍",
        "kind": "scale",
        "min": 0.0,
        "max": MAX_RATE_SCALE,
        "neutral": 1.0,
    },
    "medical_reimbursement": {
        "label": "医保报销",
        "unit": "",
        "kind": "pair",
        "min": 0.0,
        "max": 1.0,
        "neutral": None,
    },
    "min_hourly_wage": {
        "label": "最低时薪",
        "unit": "元",
        "kind": "number",
        "min": 0.0,
        "max": 500.0,
        "neutral": None,
    },
    "unemployment_benefit_daily": {
        "label": "失业救济",
        "unit": "元/天",
        "kind": "number",
        "min": 0.0,
        "max": 10000.0,
        "neutral": 0.0,
        "transfer": True,
    },
    "pension_daily": {
        "label": "养老金",
        "unit": "元/天",
        "kind": "number",
        "min": 0.0,
        "max": 10000.0,
        "neutral": 0.0,
        "transfer": True,
    },
    "basic_income_daily": {
        "label": "基本收入",
        "unit": "元/天",
        "kind": "number",
        "min": 0.0,
        "max": 10000.0,
        "neutral": 0.0,
        "transfer": True,
    },
}


def _num(value: Any, default: float | None = None) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number == number else default


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def governments(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every configured government, keyed by id."""
    section = config.get("public_sector") or {}
    table = section.get("governments") if isinstance(section, dict) else None
    return {str(k): v for k, v in (table or {}).items() if isinstance(v, dict)}


def resolve(config: dict[str, Any], government_id: str | None = None) -> tuple[str, dict[str, Any]]:
    """``(id, government)`` for ``government_id`` or the configured one.

    Raises ``KeyError`` for an id that is not configured: silently falling
    back to another government would run the wrong experiment.
    """
    section = config.get("public_sector") or {}
    gid = str(government_id or section.get("government") or "baseline")
    table = governments(config)
    if gid not in table:
        raise KeyError(gid)
    return gid, table[gid]


def policies_of(government: dict[str, Any]) -> dict[str, Any]:
    policies = government.get("policies")
    return policies if isinstance(policies, dict) else {}


def enabled(config: dict[str, Any]) -> bool:
    return bool(
        (config.get("public_sector") or {}).get("enabled") or (config.get("country") or {}).get("standards")
    )


def national_minimums(country: dict[str, Any]) -> dict[str, float]:
    return {row["lever"]: row["daily"] for row in country.get("standards", [])}


def policies_with(
    government: dict[str, Any],
    overrides: dict[str, Any] | None = None,
    minimums: dict[str, float] | None = None,
) -> dict[str, Any]:
    """The government's own policies with the live decrees layered on top.

    A decree is law, not a setting: it is kept beside the government rather
    than written into it, so a run never mutates the config it read.
    """
    policies = dict(policies_of(government))
    for key, value in (overrides or {}).items():
        policies[str(key)] = value
    if minimums:
        local = transfer_amounts(policies)
        for lever, daily in minimums.items():
            policies[lever] = max(local[lever], daily)
    return policies


def _scaled_brackets(brackets: list[Any], scale: float) -> list[list[float]]:
    # tax = taxable * rate - quick_deduction within each bracket, so scaling
    # rate and quick deduction together scales the tax owed by exactly `scale`.
    return [
        [upper, round(float(rate) * scale, 4), round(float(quick) * scale, 2)]
        for upper, rate, quick in brackets
    ]


def derive_economy(base_economy: dict[str, Any], policies: dict[str, Any]) -> dict[str, Any]:
    """The economy config a government's policies produce from ``base_economy``."""
    from gaworld.economy.finance import DEFAULT_ECONOMY_CONFIG

    economy = deepcopy(base_economy) if isinstance(base_economy, dict) else {}

    tax = economy.setdefault("tax", {})
    exemption = _num(policies.get("income_tax_exemption"))
    if exemption is not None:
        tax["monthly_exemption"] = max(0.0, exemption)
    tax_scale = _clip(_num(policies.get("income_tax_rate_scale"), 1.0) or 0.0, 0.0, MAX_RATE_SCALE)
    if tax_scale != 1.0:
        brackets = tax.get("brackets") or DEFAULT_ECONOMY_CONFIG["tax"]["brackets"]
        tax["brackets"] = _scaled_brackets(brackets, tax_scale)

    si = economy.setdefault("social_insurance", {})
    si_scale = _clip(_num(policies.get("social_insurance_rate_scale"), 1.0) or 0.0, 0.0, MAX_RATE_SCALE)
    if si_scale != 1.0:
        defaults = DEFAULT_ECONOMY_CONFIG["social_insurance"]
        for key in SCALED_SI_RATES:
            base = _num(si.get(key), _num(defaults.get(key), 0.0)) or 0.0
            si[key] = round(base * si_scale, 5)
    reimbursement = policies.get("medical_reimbursement")
    if isinstance(reimbursement, (list, tuple)) and len(reimbursement) == 2:
        low, high = (_num(v) for v in reimbursement)
        if low is not None and high is not None:
            low, high = sorted((_clip(low, 0.0, 1.0), _clip(high, 0.0, 1.0)))
            si["medical_reimbursement_range"] = [low, high]

    wage = _num(policies.get("min_hourly_wage"))
    if wage is not None:
        economy["min_hourly_income"] = max(0.0, wage)
    return economy


def transfer_amounts(policies: dict[str, Any]) -> dict[str, float]:
    """Daily amount per transfer policy, zero for the ones not paid."""
    return {key: max(0.0, _num(policies.get(key), 0.0) or 0.0) for key in TRANSFERS}


# ---------------------------------------------------------------------------
# Levers: what a government can promulgate, and what that does to the run
# ---------------------------------------------------------------------------


def levers() -> list[dict[str, Any]]:
    """The lever catalogue, for the panel to build a decree form from."""
    return [{"key": key, **spec} for key, spec in LEVERS.items()]


def lever_label(key: str) -> str:
    """A lever's name in the words the panel shows."""
    spec = LEVERS.get(str(key))
    return str(spec["label"]) if spec else str(key)


def normalize_lever_value(key: str, value: Any) -> Any:
    """The value a decree sets on ``key``, checked against the lever's shape.

    ``None`` (or an empty string) means "back to neutral": the lever's own
    neutral value, which for a null-default lever is "inherit whatever the
    economy says". A number is clamped into the lever's range — the same
    treatment :func:`derive_economy` gives the configured policies, so a
    decree cannot smuggle in a value the config path would have refused.
    """
    spec = LEVERS.get(str(key))
    if spec is None:
        raise ValueError(f"没有这项政策：{key}")
    if value is None or value == "":
        return spec["neutral"]
    if spec["kind"] == "pair":
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError(f"{spec['label']}要两个数：[下限, 上限]")
        low, high = (_num(item) for item in value)
        if low is None or high is None:
            raise ValueError(f"{spec['label']}要两个数：[下限, 上限]")
        low, high = sorted((_clip(low, spec["min"], spec["max"]), _clip(high, spec["min"], spec["max"])))
        return [low, high]
    number = _num(value)
    if number is None:
        raise ValueError(f"{spec['label']}要一个数字")
    return _clip(number, spec["min"], spec["max"])


def describe_lever(key: str, value: Any) -> str:
    """A lever's value in the words a resident would read it in."""
    spec = LEVERS.get(str(key))
    if spec is None:
        return str(value)
    label = str(spec["label"])
    if value is None:
        return f"{label}沿用原来的规定"
    if spec["kind"] == "pair":
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            return f"{label}（未设置）"
        low, high = sorted((_num(value[0], 0.0) or 0.0, _num(value[1], 0.0) or 0.0))
        return f"{label} {_pct(low)}–{_pct(high)}"
    if spec["kind"] == "scale":
        return f"{label}为基准的 {_pct(value)}"
    unit = str(spec["unit"])
    return f"{label} {value:g} {unit}".strip()


def economy_diff(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """The economy settings a decree actually moved.

    Only the leaves that changed are listed, with the path that names them:
    this is the "what did the policy do to the running environment" answer,
    read from the two configs rather than predicted from the policy.
    """
    changed: list[dict[str, Any]] = []

    def visit(old: Any, new: Any, path: str) -> None:
        if isinstance(old, dict) and isinstance(new, dict):
            for key in sorted(set(old) | set(new)):
                visit(old.get(key), new.get(key), f"{path}.{key}" if path else str(key))
            return
        if old != new:
            changed.append({"path": path, "from": old, "to": new})

    visit(before or {}, after or {}, "")
    return changed


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def policy_lines(policies: dict[str, Any]) -> list[str]:
    """Plain-language statements of every policy that departs from neutral."""
    lines: list[str] = []
    exemption = _num(policies.get("income_tax_exemption"))
    if exemption is not None:
        lines.append(f"个税起征点 {exemption:.0f} 元/月")
    tax_scale = _num(policies.get("income_tax_rate_scale"), 1.0)
    if tax_scale is not None and tax_scale != 1.0:
        lines.append(f"个税税负为基准的 {_pct(tax_scale)}")
    si_scale = _num(policies.get("social_insurance_rate_scale"), 1.0)
    if si_scale is not None and si_scale != 1.0:
        lines.append(f"社保个人缴费为基准的 {_pct(si_scale)}")
    reimbursement = policies.get("medical_reimbursement")
    if isinstance(reimbursement, (list, tuple)) and len(reimbursement) == 2:
        low, high = (_num(v) for v in reimbursement)
        if low is not None and high is not None:
            lines.append(f"医保报销 {_pct(min(low, high))}–{_pct(max(low, high))}")
    wage = _num(policies.get("min_hourly_wage"))
    if wage is not None:
        lines.append(f"最低时薪 {wage:g} 元")
    for key, amount in transfer_amounts(policies).items():
        if amount > 0:
            lines.append(f"{TRANSFERS[key][1]} {amount:g} 元/天")
    return lines


def brief(government: dict[str, Any]) -> str:
    """One paragraph a resident reads: who governs, what they do, the rules."""
    name = str(government.get("name") or "本市政府")
    text = f"本市现任政府：{name}"
    description = str(government.get("description") or "").strip().rstrip("。.")
    if description:
        text += f"——{description}"
    lines = policy_lines(policies_of(government))
    if lines:
        text += "。现行政策：" + "；".join(lines)
    return text + "。"


def validate_config(config: dict[str, Any]) -> None:
    """Refuse to start a run whose government or schedule names nothing.

    Falling back to some other government would quietly run a different
    experiment from the one configured.
    """
    section = config.get("public_sector") or {}
    if not isinstance(section, dict) or not enabled(config):
        return
    table = governments(config)
    wanted = [str(section.get("government") or "baseline")]
    schedule = section.get("schedule") or []
    if not isinstance(schedule, list):
        raise ValueError("public_sector.schedule must be a list")
    for entry in schedule:
        if not isinstance(entry, dict) or "day" not in entry:
            raise ValueError("public_sector.schedule entries need a `day` and a `government`")
        wanted.append(str(entry.get("government") or ""))
    unknown = sorted({gid for gid in wanted if gid not in table})
    if unknown:
        raise ValueError(f"public_sector names unknown governments: {', '.join(unknown)}")


__all__ = [
    "LEVERS",
    "TRANSFERS",
    "brief",
    "derive_economy",
    "describe_lever",
    "economy_diff",
    "governments",
    "lever_label",
    "levers",
    "normalize_lever_value",
    "policies_of",
    "policy_lines",
    "resolve",
    "transfer_amounts",
    "validate_config",
]
