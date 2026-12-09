"""The daily broadcast: turning a day's city events into each outlet's digest.

A city has news whether or not anybody writes it. This module takes what the
world already produced on a given day — the city-scope environment events
(weather, the economy, politics, technology) and whatever the government
announced — and turns it into one digest per outlet, in that outlet's own
voice. No model call is involved: the digest is a deterministic function of
the day's events, so a run's media layer is reproducible and free.

Classification is coarse on purpose. A city event carries a domain
(``natural`` / ``economic`` / ``political`` / ``technology``), a name, a
description and a severity; from those the digest derives

``topic``
    which state the news moves (天气 / 经济 / 政策 / 民生 / 科技),
``tone``
    negative or positive, read off the wording and the severity,
``importance``
    how big the story is, from the severity the world already computed.

The keyword tables below are **modelling guesses** (mechanism class (c)): they
decide the sign and the size of a nudge, never the shape of a mechanism, and
they are visible in one place so an operator can argue with them.
"""

from __future__ import annotations

from typing import Any

from gaworld.media.schema import Message, Outlet

#: Environment event domain → topic bucket.
DOMAIN_TOPICS: dict[str, str] = {
    "natural": "天气",
    "economic": "经济",
    "political": "政策",
    "technology": "科技",
}

#: Wording that makes a story negative. Checked against name + description.
NEGATIVE_WORDS: tuple[str, ...] = (
    "暴雨",
    "台风",
    "寒潮",
    "高温",
    "暴雪",
    "冰雹",
    "大雾",
    "事故",
    "火灾",
    "停摆",
    "停电",
    "停水",
    "停运",
    "疫情",
    "污染",
    "拥堵",
    "延期",
    "推迟",
    "取消",
    "关闭",
    "下降",
    "亏损",
    "失业",
    "涨价",
    "欠薪",
    "欠款",
    "投诉",
    "处罚",
    "查处",
    "隐患",
)

#: Wording that makes a story positive.
POSITIVE_WORDS: tuple[str, ...] = (
    "开通",
    "落成",
    "通车",
    "投用",
    "新开",
    "新增",
    "增长",
    "回升",
    "改善",
    "升级",
    "获奖",
    "中标",
    "补贴",
    "优惠",
    "减免",
    "提速",
    "扩建",
    "修复",
    "达成",
    "签约",
)

#: The headline each kind of outlet gives the same day's news.
DIGEST_TITLES: dict[str, str] = {
    "tv": "《城市新闻联播》今日要闻",
    "newspaper": "今日头版",
    "radio": "午间快报",
    "online": "本地热帖",
}


def _clip(value: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return float(default)
    if num != num:
        return float(default)
    return max(low, min(high, num))


def _topic_of(event: dict[str, Any]) -> str:
    domain = str(event.get("type", "") or event.get("domain", "")).strip().lower()
    topic = DOMAIN_TOPICS.get(domain, "民生")
    name = str(event.get("name", "") or "")
    if domain == "natural" and not any(word in name for word in ("天气", "暴雨", "台风", "高温", "寒潮")):
        topic = "民生"
    return topic


def _tone_of(event: dict[str, Any]) -> float:
    """Negative, positive or neutral — from the wording, nudged by severity."""
    text = f"{event.get('name', '')}{event.get('description', '')}"
    negative = any(word in text for word in NEGATIVE_WORDS)
    positive = any(word in text for word in POSITIVE_WORDS)
    severity = _clip(event.get("severity", 0.3), 0.0, 1.0, 0.3)
    if negative and not positive:
        return -_clip(0.35 + severity * 0.5, 0.0, 1.0, 0.5)
    if positive and not negative:
        return _clip(0.30 + severity * 0.4, 0.0, 1.0, 0.4)
    if negative and positive:
        return -_clip(0.15 + severity * 0.2, 0.0, 1.0, 0.2)
    return 0.0


def _importance_of(event: dict[str, Any]) -> float:
    severity = _clip(event.get("severity", 0.3), 0.0, 1.0, 0.3)
    return _clip(0.22 + severity * 0.65, 0.0, 1.0, 0.4)


def items_from_env(events: Any) -> list[dict[str, Any]]:
    """City-scope environment events → digest items.

    Only city-scope events become news; an event that happened to one person
    is not the city's business.
    """
    items: list[dict[str, Any]] = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        scope = str(event.get("scope", "city") or "city").lower()
        if scope not in ("city", "public", "world"):
            continue
        name = str(event.get("name", "") or event.get("description", "") or "").strip()
        if not name:
            continue
        items.append(
            {
                "title": name,
                "body": str(event.get("description", "") or ""),
                "topic": _topic_of(event),
                "tone": _tone_of(event),
                "importance": _importance_of(event),
                "source": "env",
            }
        )
    return items


def items_from_policy(rows: Any) -> list[dict[str, Any]]:
    """Government announcements → digest items.

    The announcement itself reaches residents through the public-sector layer;
    the media only *reports* it, so it carries no tone of its own and moves
    no state. Reporting a policy is not the same as feeling it.
    """
    items: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        message = str(row.get("message", "") or "").strip()
        if not message:
            continue
        items.append(
            {
                "title": f"市政府公告：{message}",
                "body": str(row.get("note", "") or ""),
                "topic": "政策",
                "tone": 0.0,
                "importance": 0.45,
                "source": "policy",
            }
        )
    return items


def _line(item: dict[str, Any]) -> str:
    """One item as it reads in a broadcast: the headline, plus what it says.

    An event whose name is a single word (the weather system's "晴") would
    make a headline of its own; the description carries the sentence.
    """
    title = str(item.get("title", "")).strip()
    body = str(item.get("body", "")).strip()
    if body and body != title:
        return f"{title}——{body}"
    return title


def build_digest(outlet: Outlet, items: list[dict[str, Any]], *, day: int) -> Message | None:
    """One outlet's digest of the day's items, or ``None`` when there is none.

    A day with no city events and no announcements is a quiet day: the
    newspaper does not invent a headline to fill the page.
    """
    if not items:
        return None
    ordered = sorted(
        items,
        key=lambda item: (-float(item.get("importance", 0.0)), str(item.get("title", ""))),
    )
    topic = str(ordered[0].get("topic", "社会"))
    tone = sum(float(item.get("tone", 0.0)) for item in ordered) / len(ordered)
    importance = max(float(item.get("importance", 0.0)) for item in ordered)
    body = "；".join(_line(item) for item in ordered[:4])
    title_prefix = DIGEST_TITLES.get(outlet.kind, "今日要闻")
    return Message(
        id=f"auto-{day}-{outlet.id}",
        outlet_id=outlet.id,
        title=f"{outlet.name}·{title_prefix}",
        body=body,
        topic=topic,
        tone=tone,
        importance=importance,
        day=int(day),
        time_str="08:00",
        source="auto",
        meta={"items": len(ordered), "kinds": sorted({str(i.get("source", "")) for i in ordered})},
    )


__all__ = [
    "DIGEST_TITLES",
    "DOMAIN_TOPICS",
    "NEGATIVE_WORDS",
    "POSITIVE_WORDS",
    "build_digest",
    "items_from_env",
    "items_from_policy",
]
