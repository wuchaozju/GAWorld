"""The model call that picks the near-misses worth reporting.

The mechanism track's number is code-only: a world hits when the city
literally wrote the event's words. But the city often writes the same
thing in other words — 「初冬降温与昼夜温差」 for a cold wave. Those
near-misses are what the *suspect* path is for: one model call per world
reads the candidates and the signature and picks the ones that read like
the event.

A suspect never counts as a hit, so this call cannot move the frequency.
It only changes what the reader sees beside it, and a call that fails
answers nothing — an unreadable judgement leaves the near-misses
unreported rather than inventing them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from gaworld.apps.game_reactions import reply_object

#: The most candidates one judgement reads.
MAX_CANDIDATES = 8


def build_prompt(
    candidates: list[dict[str, Any]],
    signature: dict[str, Any],
    *,
    event_name: str = "",
    event_summary: str = "",
) -> str:
    """The question one judgement answers."""
    words = "、".join(str(word) for word in (signature.get("keywords") or []))
    lines = []
    for index, item in enumerate(candidates, start=1):
        lines.append(
            f"{index}. 第{item.get('day')}天｜{item.get('name') or '—'}"
            f"｜领域 {item.get('type') or '—'}/{item.get('topic') or '—'}"
            f"｜严重度 {item.get('severity')}"
            f"\n   {item.get('description') or ''}"
        )
    body = "\n".join(lines) or "（没有候选事件）"
    return f"""你是城市事件识别员。下面是某座城市最近真实发生的事件，另有一个要判断的目标事件。
请逐条判断：这条事件是不是就是「目标事件」本身——只是没有用目标事件的关键词说出口。

【目标事件】
{event_name or "（未命名事件）"}
{event_summary}
- 领域：{signature.get("type") or "不限"}/{signature.get("topic") or "不限"}
- 关键词：{words or "（无）"}

【候选事件】
{body}

【判断标准】
1. 是不是同一类事件——一个当地人会说「这就是那件事」吗。
2. 只同属一个领域不算：同属天气的晴朗清晨与寒潮不是同一件事；同属经济的小幅波动与消费走弱也不是。
3. 逐条判断，顺序与候选一致，不合并、不遗漏。

只输出一个 JSON 对象，不要其他文字：{{"verdicts": [true, false]}}"""


def parse_verdicts(raw: str, count: int) -> list[bool]:
    """One boolean per candidate, or nothing when the answer is unreadable."""
    try:
        payload, _ = reply_object(str(raw or ""))
    except Exception:
        return []
    if not isinstance(payload, dict):
        return []
    verdicts = payload.get("verdicts")
    if not isinstance(verdicts, list):
        return []
    out: list[bool] = []
    for item in verdicts[:count]:
        if isinstance(item, bool):
            out.append(item)
        elif isinstance(item, (int, float)):
            out.append(bool(item))
        elif isinstance(item, str):
            text = item.strip().lower()
            if text in {"true", "yes", "是", "y", "1"}:
                out.append(True)
            elif text in {"false", "no", "否", "n", "0"}:
                out.append(False)
            else:
                out.append(False)
        else:
            out.append(False)
    if len(out) < count:
        out.extend([False] * (count - len(out)))
    return out


def build_judge(
    react: Callable[[str], str],
    *,
    event_name: str = "",
    event_summary: str = "",
) -> Callable[[list[dict[str, Any]], dict[str, Any]], list[bool]]:
    """A judge for :func:`gaworld.forecast.signature.match_stream`."""

    def judge(candidates: list[dict[str, Any]], signature: dict[str, Any]) -> list[bool]:
        picked = list(candidates)[:MAX_CANDIDATES]
        if not picked:
            return []
        try:
            answer = react(
                build_prompt(
                    picked,
                    signature,
                    event_name=event_name,
                    event_summary=event_summary,
                )
            )
        except Exception:
            return []
        return parse_verdicts(answer, len(picked))

    return judge


def build_event_judge(
    react: Callable[[str], str],
    event: Any,
) -> Callable[[list[dict[str, Any]], dict[str, Any]], list[bool]]:
    """The judge, told which event it is judging near-misses for."""
    return build_judge(
        react,
        event_name=str(getattr(event, "name", "") or ""),
        event_summary=str(getattr(event, "summary", "") or ""),
    )


__all__ = [
    "MAX_CANDIDATES",
    "build_event_judge",
    "build_judge",
    "build_prompt",
    "parse_verdicts",
]
