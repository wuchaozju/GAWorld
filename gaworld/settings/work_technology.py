"""Settings shared by the external environment panel and world experiments."""

from __future__ import annotations

from typing import Any

DEFAULTS = {
    "enabled": False,
    "name": "AI 办公工具",
    "launch_day": 2,
    "workplace_coverage": 1.0,
    "industry": "",
    "adoption_probability": 0.6,
    "task_minutes": 60,
    "time_saving": 0.5,
}


def technology_config(patch: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(patch, dict):
        raise ValueError("work_technology 必须是配置对象")
    config = {**DEFAULTS, **patch}
    if not isinstance(config["enabled"], bool):
        raise ValueError("work_technology.enabled 必须为布尔值")
    for key in ("workplace_coverage", "adoption_probability", "time_saving"):
        value = config[key]
        if type(value) not in (int, float) or not 0 <= value <= 1:
            raise ValueError(f"work_technology.{key} 必须在 0 到 1 之间")
    for key in ("launch_day", "task_minutes"):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError(f"work_technology.{key} 必须是正整数")
    if not isinstance(config["name"], str) or not config["name"].strip():
        raise ValueError("work_technology.name 需要工具名称")
    if not isinstance(config["industry"], str):
        raise ValueError("work_technology.industry 需要行业名称，留空覆盖全部行业")
    return config
