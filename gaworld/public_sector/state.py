"""政府状态：核心插件持有的那一份，其它插件的合法出口。

跨插件只走 ``ctx.plugin_state("public_sector")`` —— 内核文档原话是「其他插件
可以读，但不得 import 拥有者的内部」。本模块把那份原始字典包成有名有姓的
读写，免得每个插件都自己去翻 ``ctx.config``。
"""

from __future__ import annotations

from typing import Any


def _state(ctx) -> dict[str, Any]:
    return ctx.plugin_state("public_sector")


def current(ctx) -> dict[str, Any]:
    """The government in office."""
    state = _state(ctx)
    return {
        "id": str(state.get("government") or ""),
        "name": str(state.get("government_name") or ""),
        "since_day": state.get("since_day"),
        "term_days": state.get("term_days"),
    }


def target_policies(ctx) -> dict[str, Any]:
    """The announced policy values — what the government says it is doing."""
    return dict(_state(ctx).get("target_policies") or {})


def effective_policies(ctx) -> dict[str, Any]:
    """The values the residents actually bear."""
    return dict(_state(ctx).get("effective_policies") or {})


def commitments(ctx) -> list[dict[str, Any]]:
    """The promises in force, including the ones already breached."""
    return list(_state(ctx).get("commitments") or [])


def ledger(ctx) -> dict[str, Any]:
    """Today's books and the running rows."""
    state = _state(ctx)
    return {
        "today": dict(state.get("today") or {}),
        "rows": list(state.get("ledger_rows") or []),
    }


def office_capacity(ctx, lever: str) -> float:
    """The capacity of the office that owns a lever."""
    from gaworld.public_sector import offices

    return offices.capacity_for(government_profile(ctx), lever)


def government_profile(ctx) -> dict[str, Any]:
    """The raw profile of the government in office."""
    return dict(_state(ctx).get("government_profile") or {})


def resident_dossier(ctx, agent) -> dict[str, Any]:
    """What the government has done for this resident.

    The opinion module reads this instead of digging into the public
    sector's private agent state: it is the one place that says what a
    resident is owed and whether they got it.
    """
    ext = ctx.agent_ext(agent, "public_sector")
    paid = (ext.get("last_paid") or {}).get("items") or {}
    registered = ext.get("registered") or {}
    return {
        "paid": {str(key): float(value or 0.0) for key, value in paid.items()},
        "registered": {str(key): bool(value) for key, value in registered.items()},
        "cut": {str(key): float(value or 0.0) for key, value in (ext.get("cut") or {}).items()},
        "grievance": str(ext.get("grievance") or ""),
    }


__all__ = [
    "commitments",
    "current",
    "effective_policies",
    "government_profile",
    "ledger",
    "office_capacity",
    "resident_dossier",
    "target_policies",
]
