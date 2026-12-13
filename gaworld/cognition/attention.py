"""The resident's immediate concerns at the start of an awake tick."""

from __future__ import annotations

from typing import Any

from gaworld.behavior.activities import is_sleep_activity, is_social_activity
from gaworld.core.clock import time_str_to_minutes
from gaworld.core.text import compact_text
from gaworld.personality.anchors import anchor_block


def pressing_needs(state: dict[str, Any]) -> list[str]:
    """Planning can weigh several needs. Perception gets just the most pressing one."""
    tired = max(1 - state.get("energy", 1), state.get("fatigue_debt", 0))
    cues = (
        (state.get("hunger", 0), 0.60, "我有点饿了。"),
        (tired, 0.60, "我有点累，想找机会歇一会儿。"),
        (state.get("time_pressure", 0), 0.65, "手头的事有点赶。"),
        (state.get("social_need", 0), 0.75, "我有点想找人说说话。"),
    )
    return [cue for level, threshold, cue in sorted(cues, key=lambda row: -row[0]) if level > threshold]


def interrupted_action(agent: dict[str, Any], activity: str, day: int, time_str: str) -> str:
    """Surface the action before a short diversion on the first tick back.

    Require an observed A → diversion → scheduled A, all on the same day.
    A plan alone cannot tell us what was done or whether anything was finished.
    """
    episodes = agent.get("episodes") or []
    if len(episodes) < 2 or not activity or is_sleep_activity(activity):
        return ""
    before, diversion = episodes[-2:]
    if not isinstance(before, dict) or not isinstance(diversion, dict):
        return ""
    if (
        before.get("day") != day
        or diversion.get("day") != day
        or before.get("final_activity") != activity
        or diversion.get("scheduled_activity") != activity
        or not diversion.get("final_activity")
        or diversion["final_activity"] == activity
        or is_sleep_activity(diversion["final_activity"])
    ):
        return ""
    start = time_str_to_minutes(before.get("time", ""))
    pause = time_str_to_minutes(diversion.get("time", ""))
    now = time_str_to_minutes(time_str)
    if start is None or pause is None or now is None or not start < pause < now <= start + 120:
        return ""
    return compact_text(before.get("action"), max_chars=56)


def perception_focus(agent: dict[str, Any], activity: str, day: int, time_str: str, *, en_route: bool) -> str:
    """Keep the personal context brief so incoming messages and events stay visible."""
    lines = []
    if en_route:
        destination = compact_text((agent.get("locations") or {}).get("destination"), max_chars=40)
        lines.append(f"你还在去{destination}的路上。" if destination else "你还在路上。")
    elif activity:
        lines.append(f"这段时间原定{compact_text(activity, max_chars=48)}。")
        prior = interrupted_action(agent, activity, day, time_str)
        if prior:
            lines.append(f"上一次被打断前做的是「{prior}」。")
    lines.extend(pressing_needs(agent.get("state") or {})[:1])
    scene = "social" if not en_route and is_social_activity(activity) else "action"
    lines.extend(anchor_block(agent, scene).splitlines()[:1])
    return "\n".join(lines)
