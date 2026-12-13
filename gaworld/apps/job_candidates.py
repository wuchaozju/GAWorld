"""Read a compact, world-local roster without building one Studio detail per resident."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from gaworld.apps import residents
from gaworld.city.config import RUN_PATHS
from gaworld.interests import KIND_SKILL, load_agent_growth_profile, load_growth_cache
from gaworld.population.lifecycle_report import read_snapshot
from gaworld.skills.registry import SkillRegistry
from gaworld.work.capabilities import load_cache
from gaworld.worlds import paths


def _field(text: str, key: str) -> str:
    match = re.search(rf"\*\*{key}\*\*[：:]([^\n]*)", text)
    return match[1].strip()[:240] if match else ""


def _state(row: dict[str, Any]) -> dict[str, float]:
    state = {}
    for key in ("stress", "econ_security", "energy", "time_pressure"):
        try:
            value = float(row.get(key, ""))
        except (ValueError, TypeError):
            continue
        if 0 <= value <= 1:
            state[key] = value
    return state


def _assets() -> tuple[str, str, str]:
    """Keep named worlds isolated even when the server overrides global cache paths."""
    config = paths.effective_config()
    if paths.current_world() or config.get("city"):
        root = Path(paths.run_root())
        return (
            str(root / RUN_PATHS["memory_dir"]),
            str(root / RUN_PATHS["real_work.capabilities_cache"]),
            str(root / RUN_PATHS["interests.cache_path"]),
        )
    caps = (config.get("real_work") or {}).get("capabilities_cache")
    growth = (config.get("interests") or {}).get("cache_path")
    return (
        paths.memory_base_dir(),
        str(Path(paths.REPO_ROOT) / caps) if caps else "",
        str(Path(paths.REPO_ROOT) / growth) if growth else "",
    )


def _labels(values: list[str]) -> list[str]:
    return list(dict.fromkeys(s.strip()[:80] for s in values if isinstance(s, str) and s.strip()))


def roster() -> list[dict[str, Any]]:
    """Keep just the job, practice, interests and constraints needed for a choice."""
    with residents.SEED_LOCK:
        _, rows = residents.read_state_rows()
        _, sections = residents.profile_sections()
    profiles = {s["id"]: s for s in sections}
    live = {r["id"]: r for r in read_snapshot(paths.records_dir())["residents"]}
    memory, caps_path, growth_path = _assets()
    registry = SkillRegistry(memory_dir=memory)
    capabilities = load_cache(caps_path)
    growth = load_growth_cache(growth_path)
    candidates = {}
    for row in rows:
        agent_id = residents.row_id(row)
        if not agent_id or agent_id < 1 or agent_id in candidates:
            continue
        card = live.get(agent_id, {})
        if card.get("death_day") is not None or card.get("removed_day") is not None:
            continue
        try:
            age = int(float(card.get("age", row.get("age"))))
        except (ValueError, TypeError, OverflowError):
            continue
        if age < 18:
            continue
        section = profiles.get(agent_id, {})
        text = section.get("text", "")
        economy = paths.read_json_file(str(Path(memory) / f"agent_{agent_id}_economy.json"), {})
        current_job = economy.get("job") if isinstance(economy, dict) else None
        job = card.get("job") or current_job or row.get("job") or _field(text, "职业与工作节奏")
        cap = capabilities.get(agent_id)
        skills = list(cap.skills) if cap else []
        interests = list(cap.interests) if cap else []
        skills.extend(s.name.lstrip("# ") for s in registry.list_private(agent_id))
        practice = load_agent_growth_profile(agent_id, memory)
        if not practice and agent_id in growth:
            practice = growth[agent_id].to_dict()
        for item in practice.get("items", []):
            if item["kind"] == KIND_SKILL and item["total_minutes"] > 0:
                skills.append(item["name"])
            else:
                interests.append(item["name"])
        candidates[agent_id] = {
            "agent_id": agent_id,
            "name": str(row.get("name") or section.get("name") or f"#{agent_id}")[:100],
            "job": str(job)[:240],
            "skills": _labels(skills),
            "interests": _labels(interests),
            "daily_life": _field(text, "日常生活与生活习惯"),
            "state": _state(row),
        }
    return list(candidates.values())
