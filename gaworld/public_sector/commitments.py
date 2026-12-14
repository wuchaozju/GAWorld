"""承诺继承：换届时未兑现的承诺不能凭空消失。

一份承诺是「这根杠杆不能低于这个值，对这些人是这样」。它在换届时给新政府
的值兜底；要打破它必须显式动作（``public_sector.breach_commitment``），
破约会被记下来，并成为民意惩罚的依据。

资格条件只支持两种写法：``all``（全体）或 ``age>=N``（年龄不低于 N）。
别的一律拒绝 —— 一个没人能核对的承诺不是承诺。
"""

from __future__ import annotations

import re
from typing import Any

_ALL = "all"
_AGE_AT_LEAST = re.compile(r"^age\s*>=\s*(\d+)$")


def parse_eligible(text: Any) -> tuple[str, int]:
    """Read an ``eligible`` predicate into ``(kind, age)``."""
    raw = str(text if text is not None else "all").strip().lower()
    if raw in ("", _ALL):
        return _ALL, 0
    match = _AGE_AT_LEAST.match(raw)
    if not match:
        raise ValueError(f"承诺的资格条件只能是 all 或 age>=N：{text!r}")
    return "age", int(match.group(1))


def eligible(commitment: dict[str, Any], agent: dict[str, Any]) -> bool:
    """Whether a resident falls under a commitment."""
    kind, age = parse_eligible(commitment.get("eligible"))
    if kind == _ALL:
        return True
    try:
        return int(agent.get("age", 0) or 0) >= age
    except (TypeError, ValueError):
        return False


def floors_for(
    commitments: list[dict[str, Any]], lever: str, agent: dict[str, Any] | None = None
) -> float | None:
    """The floor a promise puts on a lever.

    ``agent`` is ``None`` for a rule lever (the floor is global) and a
    resident for a transfer (the floor is per person).
    """
    best: float | None = None
    for row in commitments or []:
        if str(row.get("lever")) != str(lever):
            continue
        if row.get("breached"):
            continue
        if agent is not None and not eligible(row, agent):
            continue
        try:
            value = float(row.get("floor"))
        except (TypeError, ValueError):
            continue
        best = value if best is None else max(best, value)
    return best


def validate(rows: list[dict[str, Any]]) -> None:
    """Refuse a promise whose lever or predicate means nothing."""
    for row in rows or []:
        if not row.get("lever"):
            raise ValueError("承诺必须指明一根杠杆")
        parse_eligible(row.get("eligible"))
        if row.get("floor") is None:
            raise ValueError("承诺必须有一个下限")


__all__ = ["eligible", "floors_for", "parse_eligible", "validate"]
