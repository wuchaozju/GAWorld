"""Income recorded in resident profiles predating the structured CSV column."""

from __future__ import annotations

import re


def profile_monthly_income(block: str) -> float | None:
    """Monthly income in CNY as the profile states it, or None."""
    match = re.search(r"月收入[约为是：:\s]*([0-9][0-9,，]*)\s*元", block)
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", "").replace("，", ""))
    except ValueError:
        return None
