"""Human-readable text for the simulator's structured external events."""

from typing import Any

_DOMAIN_LABELS = {
    "natural": "自然",
    "economic": "经济",
    "political": "政策",
    "technology": "科技",
    "social": "社会",
    "event": "环境",
}
_TOPIC_LABELS = {
    "weather": "天气",
    "extreme": "极端事件",
    "market": "市场",
    "macro": "宏观经济",
    "policy": "政策动态",
    "adoption": "技术采用",
    "intraday": "日内动态",
    "legacy": "",
    "generated": "",
}


def format_event(event: Any) -> str:
    if not isinstance(event, dict):
        return str(event)
    domain = str(event.get("type") or "event")
    topic = str(event.get("topic") or "").strip()
    label = "·".join(filter(None, (_DOMAIN_LABELS.get(domain, domain), _TOPIC_LABELS.get(topic, topic))))
    if event.get("severity") is not None:
        label += f"（事件强度 {float(event['severity']):.2f}/1）"
    description = event.get("description") or event.get("name") or ""
    return f"{label} {description}".strip()
