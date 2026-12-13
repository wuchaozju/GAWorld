"""Read-only skill inspector, loaded only when Studio opens step three."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from gaworld.apps import residents
from gaworld.apps.resident_interview import resident_scope
from gaworld.city.config import RUN_PATHS
from gaworld.logging_setup import get_logger
from gaworld.skills.registry import SkillRegistry
from gaworld.work.queue import WorkQueue
from gaworld.worlds import paths

_LOG = get_logger("gaworld.dashboard")


def _work(path: Path, agent_id: int) -> list[dict[str, Any]] | None:
    """The result carries the final skill IDs. A submission alone proves no use."""
    try:
        entries = WorkQueue(str(path)).skill_results_for(agent_id)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        _LOG.warning("Cannot read work history: %s", exc)
        return None
    return [
        {
            "day": brief.sim_day,
            "time": brief.sim_time,
            "task": brief.chosen_action or brief.activity or brief.task_id,
            "status": result.status,
            "skill_ids": list(dict.fromkeys(result.skill_ids)),
        }
        for brief, result in entries
    ]


def _related_diaries(directory: Path, version: dict[str, Any]) -> list[dict[str, Any]]:
    """Context for older files only. Keyword overlap does not prove provenance."""
    day, triggers = version.get("day"), version.get("triggers")
    if not isinstance(day, int) or not triggers or version.get("origin") != "consolidation":
        return []
    matches = []
    for when in range(max(1, day - 3), day + 1):
        try:
            text = (directory / f"day_{when:03d}.md").read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for sentence in re.split(r"(?<=[。！？!?])|\n", text):
            hit = next((t for t in triggers if t and t.lower() in sentence.lower()), None)
            if hit:
                start = max(0, sentence.lower().index(hit.lower()) - 65)
                matches.append({"day": when, "trigger": hit, "text": sentence[start : start + 180].strip()})
                break
    return matches


def _inspect(agent_id: int) -> dict[str, Any]:
    config = paths.effective_config()
    queue = (config.get("real_work") or {}).get("queue_path") or "output/work/queue.jsonl"
    diaries = config.get("diary_output_dir") or "output/diaries"
    if paths.current_world() or config.get("city"):
        # Never fall back to another world's resident with the same number.
        root = Path(paths.run_root())
        config = {**config, "memory_dir": str(root / RUN_PATHS["memory_dir"])}
        queue = str(root / RUN_PATHS["real_work.queue_path"])
        diaries = str(root / RUN_PATHS["diary_output_dir"])
    registry = SkillRegistry.from_config(config, paths.REPO_ROOT)
    private = [
        {
            **skill.to_dict(),
            "source": "private",
            "versions": registry.private_versions(agent_id, skill.skill_id),
        }
        for skill in registry.list_private(agent_id)
        if skill.owner_agent_id == agent_id
    ]
    diary_dir = Path(paths.REPO_ROOT) / diaries / f"agent_{agent_id}"
    for item in private:
        for version in item["versions"]:
            if version["kind"] == "snapshot":
                version["diaries"] = _related_diaries(diary_dir, version)
    private.sort(key=lambda row: row["created_day"] if row["created_day"] is not None else -1, reverse=True)
    library = [
        {**skill.to_dict(), "source": "global"}
        for skill in registry.list_global()
        if skill.source == "global" and skill.owner_agent_id is None
    ]
    work = _work(Path(paths.REPO_ROOT) / queue, agent_id)
    return {
        "agent_id": agent_id,
        "scope": resident_scope(),
        "private_skills": private,
        "skills": library,
        "work": work or [],
        "work_unavailable": work is None,
    }


def handle_get(path: str, query: dict[str, Any]) -> tuple[dict[str, Any], int]:
    match = re.fullmatch(r"/api/skills/residents/([0-9]{1,18})", path)
    if not match or residents.agent_state(int(match[1])) is None:
        return {"error": "Agent not found"}, 404
    return _inspect(int(match[1])), 200
