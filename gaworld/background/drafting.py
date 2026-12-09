"""Translate a scenario description into a validated, uncommitted indicator draft."""

import json
from collections.abc import Callable

from gaworld.llm.parsing import first_json_object

from .events import Event


class DraftError(ValueError):
    """The provider did not return a usable proposal."""


def draft_event(description: str, provider: str, size: int, seed: int, *, call: Callable) -> dict:
    if not isinstance(description, str) or not 1 <= len(description.strip()) <= 4000:
        raise ValueError("请用 1 至 4000 个字符描述场景。")
    system = """你为背景居民对照实验起草可编辑配置。只返回一个 JSON 对象，字段如下：
{"size":50000,"day":12,"event":{"title":"事件名称","indicators":[{"metric":"指标名称","unit":"单位",
"baseline":20,"rules":[{"start":3,"end":5,"group":"all","district":0,"change":15}]}]}}
为描述选取 2 至 6 个有意义、互不重名的每日可观测指标，每个指标配 1 至 12 条规则。
用户明确列出两个或更多指标时，严格保留这些指标及指定数量，不另增指标。仅在未列足两个指标时才补充。
保留用户给定的基线、日期、单位和增减量。其余数值提出可供修改的模拟假设。若需小数请转换为整数单位。
基线是每人每天的值，整数范围 ±1000000。每条规则的 change 是每天加到基线的整数（±100000）。
重叠规则可累加。start、end 含首尾，1 至 730。group 只能是 all、employed 或 not_employed。
district 是居住片区，0 表示全部，1 至 128 表示指定片区。未指定片区使用 0。
size 为 1 至 1000000。day 为首次运行至第几天，范围 1 至 730。用用户描述的语言写名称和单位。"""
    raw = call(
        json.dumps({"description": description.strip(), "default_population": size}, ensure_ascii=False),
        task="background_draft",
        system=system,
        provider=provider,
        allow_fallback=False,
        temperature=0,
        on_failure="empty",
    )
    result = first_json_object(raw)
    try:
        event = Event.parse(result.get("event", {}))
        if len(event.indicators) < 2:
            raise ValueError("至少需要两个观测指标。")
        size = result.get("size", size)
        day = result.get("day", max(rule.end for item in event.indicators for rule in item.rules))
        if type(size) is not int or not 1 <= size <= 1_000_000 or type(day) is not int or not 1 <= day <= 730:
            raise ValueError("人口或模拟日期超出范围。")
    except ValueError as exc:
        raise DraftError(f"模型未生成有效草案，请调整描述或更换模型。{exc}") from exc
    return {"event": event.definition(), "size": size, "seed": seed, "day": day}
