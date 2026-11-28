"""健康子系统：生理 / 心理双维度 + 慢性病。

* :mod:`gaworld.health.model` —— 纯模型（基线、时间、事件、医疗决策）。
* :mod:`gaworld.health.plugin` —— 把模型接进仿真的插件。

设计：``docs/proposals/2026-11-22-agent-health-model.md``。
"""

from __future__ import annotations

from .model import (
    CHRONIC_CATALOG,
    CHRONIC_KEY,
    MENTAL_KEY,
    PHYS_KEY,
    care_plan,
    daily_update,
    event_health_deltas,
    format_context,
    health_config,
    health_ext,
    initial_health,
    status,
    sync_detail,
)

__all__ = [
    "CHRONIC_CATALOG",
    "CHRONIC_KEY",
    "MENTAL_KEY",
    "PHYS_KEY",
    "care_plan",
    "daily_update",
    "event_health_deltas",
    "format_context",
    "health_config",
    "health_ext",
    "initial_health",
    "status",
    "sync_detail",
]
