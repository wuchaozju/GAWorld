"""Reject invalid dashboard inputs before queue normalization can widen a delivery."""

from __future__ import annotations

import re
from typing import Any

from gaworld.apps import residents
from gaworld.apps import world_paths as paths
from gaworld.population.lifecycle import enabled as lifecycle_enabled
from gaworld.population.lifecycle_report import read_snapshot
from gaworld.settings.overrides import coerce_positive_int_list


def _positive_integer(value: Any, message: str) -> int:
    text = str(value).strip()
    if not re.fullmatch(r"[0-9]+", text) or int(text) < 1:
        raise ValueError(message)
    return int(text)


def _targets(payload: dict[str, Any], config: dict[str, Any]) -> list[int]:
    if "agent_id" in payload and "agent_ids" in payload:
        raise ValueError("请只提供 agent_id 或 agent_ids 中的一种。")
    if "agent_id" in payload:
        values = [payload["agent_id"]]
    else:
        values = payload.get("agent_ids", [])
        if values in ("", "*", "all"):
            values = []
        elif isinstance(values, str):
            values = re.split(r"\s*[,，]\s*|\s+", values.strip())
        elif not isinstance(values, list):
            values = [values]
    ids = list(dict.fromkeys(_positive_integer(item, "居民编号必须为正整数。") for item in values))
    candidate = bool(str(payload.get("candidate_key") or "").strip())
    if candidate and len(ids) != 1:
        raise ValueError("候选事件只能指定一位居民。")
    if ids:
        fields, rows = residents.read_state_rows()
        known = {residents.row_id(row) for row in rows}
        # Legacy callers can queue before a new world's seed has been copied.
        if not fields and paths.current_world() and not candidate and "resident_scope" not in payload:
            known.update(coerce_positive_int_list(paths.effective_config().get("agent_ids")))
        if lifecycle_enabled(config):
            for row in read_snapshot(paths.records_dir())["residents"]:
                if row.get("death_day") is not None or row.get("removed_day") is not None:
                    known.discard(row["id"])
                else:
                    known.add(row["id"])
        unknown = [str(item) for item in ids if item not in known]
        if unknown:
            raise ValueError(f"当前居民名单中找不到编号 {'、'.join(unknown)}。")
    return ids


def validated_payload(
    payload: dict[str, Any], frame: dict[str, Any], config: dict[str, Any]
) -> dict[str, Any]:
    """Validate the full target set and schedule before expanding a candidate."""
    event = {**payload, "agent_ids": _targets(payload, config)}
    event.pop("agent_id", None)
    if "severity" in event:
        try:
            severity = float(event["severity"])
        except (ValueError, TypeError, OverflowError):
            severity = float("nan")
        if isinstance(event["severity"], bool) or not 0 <= severity <= 1:
            raise ValueError("事件强度必须是 0 到 1 之间的数字。")
        event["severity"] = severity

    mode = str(payload.get("schedule_mode") or payload.get("mode") or "").strip().lower()
    day, time = payload.get("day"), payload.get("time")
    has_day, has_time = day not in (None, ""), time not in (None, "")
    mode = mode or ("scheduled" if has_day or has_time else "immediate")
    if mode == "scheduled":
        if not has_day and not has_time:
            raise ValueError("请填写事件发生的仿真日。")
        event["day"] = _positive_integer(day if has_day else frame.get("day"), "仿真日必须为正整数。")
        if has_time and not re.fullmatch(r"(?:[01]?[0-9]|2[0-3]):[0-5][0-9]", str(time).strip()):
            raise ValueError("时间请用 HH:MM 格式填写，范围为 00:00 到 23:59。")
    elif mode == "immediate":
        event.pop("day", None)
        event.pop("time", None)
    else:
        raise ValueError("未知的事件触发方式。")
    event["schedule_mode"] = mode
    return event
