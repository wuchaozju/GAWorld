"""Private skill revisions. Only the current Markdown participates in simulation.

Keep the journal beside the skill so it follows the same resident and world.
Before replacing a pre-journal file, capture what is actually on disk, even if
the caller edited its cached Skill in place. Reading alone never backfills.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from gaworld.logging_setup import get_logger
from gaworld.skills.schemas import Skill, dump_skill_markdown, parse_skill_markdown

_LOG = get_logger("gaworld.skills.history")
_WRITE_LOCK = threading.Lock()
_FIELDS = ("name", "description", "triggers", "body", "origin")


def _journal(directory: Path, skill_id: str) -> Path:
    if not skill_id or Path(skill_id).name != skill_id or skill_id.startswith("."):
        raise ValueError("Expected a single skill identifier")
    return directory / ".history" / f"{skill_id}.jsonl"


def _read(path: Path) -> list[dict[str, Any]]:
    rows = []
    try:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if (
                    isinstance(row, dict)
                    and row.get("kind") in ("created", "revised", "snapshot")
                    and all(isinstance(row.get(k), str) for k in ("name", "description", "origin", "body"))
                    and isinstance(row.get("triggers"), list)
                    and all(isinstance(t, str) for t in row["triggers"])
                    and isinstance(row.get("episodes"), list)
                    and all(isinstance(ep, dict) for ep in row["episodes"])
                ):
                    rows.append(row)
    except FileNotFoundError:
        pass
    except OSError as exc:
        _LOG.warning("Cannot read skill history %s: %s", path, exc)
    return rows


def _add(
    rows: list[dict[str, Any]], skill: Skill, kind: str, episodes: list[dict[str, Any]] | None = None
) -> None:
    # A new consolidation date alone is not a change in the method.
    snapshot = {key: getattr(skill, key) for key in _FIELDS}
    if rows and all(rows[-1][key] == snapshot[key] for key in _FIELDS):
        return
    inputs = episodes or []
    rows.append(
        {
            **snapshot,
            "kind": kind,
            "day": skill.created_day,
            "episode_count": len(inputs),
            "episodes": [
                {"day": ep.get("sim_day"), "time": ep.get("sim_time"), "text": str(ep["text"])[:200]}
                for ep in inputs[:4]
            ],
        }
    )


def versions(directory: Path, current: Skill) -> list[dict[str, Any]]:
    """Oldest first. Untracked files are snapshots of unknown prior history."""
    rows = _read(_journal(directory, current.skill_id))
    _add(rows, current, "snapshot")
    return rows


def save_version(directory: Path, skill: Skill, episodes: list[dict[str, Any]] | None) -> None:
    journal = _journal(directory, skill.skill_id)
    target = directory / f"{skill.skill_id}.md"
    markdown = dump_skill_markdown(skill)
    with _WRITE_LOCK:
        rows = _read(journal)
        recorded = len(rows)
        previous = target if target.exists() else directory / skill.skill_id / "SKILL.md"
        if previous.is_file():
            try:
                _add(rows, parse_skill_markdown(skill.skill_id, previous.read_text("utf-8")), "snapshot")
            except (ValueError, TypeError, OSError) as exc:
                _LOG.warning("Cannot snapshot skill %s: %s", previous, exc)
        _add(rows, parse_skill_markdown(skill.skill_id, markdown), "revised" if rows else "created", episodes)

        directory.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".md.tmp")
        temporary.write_text(markdown, encoding="utf-8")
        os.replace(temporary, target)
        if len(rows) == recorded:
            return
        try:
            journal.parent.mkdir(exist_ok=True)
            with journal.open("a+b") as stream:
                # A truncated last line must not swallow the next valid revision.
                if stream.tell():
                    stream.seek(-1, os.SEEK_END)
                    if stream.read(1) != b"\n":
                        stream.write(b"\n")
                for row in rows[recorded:]:
                    stream.write(json.dumps(row, ensure_ascii=False).encode("utf-8") + b"\n")
        except OSError as exc:
            # Observability must not undo a successful simulation write.
            _LOG.warning("Cannot record skill history %s: %s", journal, exc)
