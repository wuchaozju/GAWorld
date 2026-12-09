"""The cohort archive on disk.

``<root>/cohorts/<id>/``
    ``cohort.json``    the researched distribution (what the panel re-opens)
    ``research.md``    the raw material, verbatim, with every source URL
    ``generated.json`` one record per batch written into a world

The research file is kept for the same reason :mod:`gaworld.persona.store`
keeps one: "where did 60% male come from" has to have an answer that is a URL,
not a model's recollection, and a re-research with the same sources has to be
diffable against the old one.

``root`` is a parameter, not a constant. A multi-user world keeps its own copy
of everything, and the dashboard resolves that path through
:mod:`gaworld.worlds.paths`; this module stays out of the HTTP layer's way and
simply writes where it is told. ``GAWORLD_COHORT_DIR`` overrides it outright
(the tests use that).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from gaworld.cohort.schema import CohortProfile
from gaworld.logging_setup import get_logger
from gaworld.persona.research import Dossier

_LOG = get_logger("gaworld.cohort.store")

COHORT_DIRNAME = "cohorts"
OWNER_FILE = "owner.json"
GENERATED_FILE = "generated.json"

_SLUG_KEEP = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff]+")


def cohort_root(base: str | Path | None = None) -> Path:
    """``<base>/cohorts``, or ``GAWORLD_COHORT_DIR`` when it is set."""
    override = os.environ.get("GAWORLD_COHORT_DIR")
    if override:
        return Path(override)
    if base is not None:
        return Path(base) / COHORT_DIRNAME
    return Path(__file__).resolve().parents[2] / "output" / COHORT_DIRNAME


def new_id(group: str, description: str = "") -> str:
    """A readable, collision-free id: the group's own words plus a short hash."""
    slug = _SLUG_KEEP.sub("-", str(group or description or "cohort")).strip("-")[:24] or "cohort"
    digest = hashlib.sha1(f"{description}|{time.time()}|{uuid.uuid4()}".encode()).hexdigest()[:6]
    return f"{slug}-{digest}"


def cohort_dir(cohort_id: str, base: str | Path | None = None) -> Path:
    slug = str(cohort_id or "").strip()
    if not slug or "/" in slug or "\\" in slug or slug.startswith(".") or ".." in slug:
        raise ValueError(f"invalid cohort id: {cohort_id!r}")
    return cohort_root(base) / slug


def save(profile: CohortProfile, dossier: Dossier | None = None, base: str | Path | None = None) -> Path:
    """Write ``cohort.json`` (and the research file when there is one)."""
    if not profile.id:
        profile.id = new_id(profile.group, profile.description)
    target = cohort_dir(profile.id, base)
    target.mkdir(parents=True, exist_ok=True)
    (target / "cohort.json").write_text(
        json.dumps(profile.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if dossier is not None:
        (target / "research.md").write_text(dossier.to_markdown(), encoding="utf-8")
    return target


def load(cohort_id: str, base: str | Path | None = None) -> CohortProfile | None:
    try:
        path = cohort_dir(cohort_id, base) / "cohort.json"
    except ValueError:
        return None
    if not path.is_file():
        return None
    try:
        return CohortProfile.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        _LOG.warning("cohort %s could not be read: %s", cohort_id, exc)
        return None


def owner_path(cohort_id: str, base: str | Path | None = None) -> Path:
    return cohort_dir(cohort_id, base) / OWNER_FILE


def read_owner(cohort_id: str, base: str | Path | None = None) -> dict[str, Any]:
    try:
        payload = json.loads(owner_path(cohort_id, base).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def write_owner(cohort_id: str, stamp: dict[str, Any], base: str | Path | None = None) -> None:
    if not stamp:
        return
    owner_path(cohort_id, base).write_text(json.dumps(stamp, ensure_ascii=False), encoding="utf-8")


def record_generation(cohort_id: str, record: dict[str, Any], base: str | Path | None = None) -> None:
    """Append one batch record to ``generated.json`` (newest last)."""
    target = cohort_dir(cohort_id, base) / GENERATED_FILE
    history: list[Any] = []
    if target.is_file():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            history = list(loaded) if isinstance(loaded, list) else []
        except (OSError, json.JSONDecodeError):
            history = []
    history.append(record)
    target.write_text(json.dumps(history[-50:], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def generations(cohort_id: str, base: str | Path | None = None) -> list[dict[str, Any]]:
    target = cohort_dir(cohort_id, base) / GENERATED_FILE
    if not target.is_file():
        return []
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [item for item in loaded if isinstance(item, dict)] if isinstance(loaded, list) else []


def list_cohorts(base: str | Path | None = None) -> list[dict[str, Any]]:
    """One summary row per archived cohort, newest first."""
    root = cohort_root(base)
    if not root.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for directory in sorted(root.iterdir()):
        if not directory.is_dir():
            continue
        profile = load(directory.name, base)
        if profile is None:
            continue
        rows.append(
            {
                "id": profile.id or directory.name,
                "group": profile.group,
                "description": profile.description,
                "region": profile.region,
                "confidence": profile.confidence,
                "evidence_pages": profile.evidence_pages,
                "built_at": profile.built_at,
                "generated": len(profile.agent_ids),
                "missing": profile.missing_dimensions(),
            }
        )
    rows.sort(key=lambda row: row.get("built_at") or "", reverse=True)
    return rows


def delete(cohort_id: str, base: str | Path | None = None) -> bool:
    """Remove the archive. Residents already created are untouched."""
    try:
        target = cohort_dir(cohort_id, base)
    except ValueError:
        return False
    if not target.is_dir():
        return False
    shutil.rmtree(target, ignore_errors=True)
    return True


__all__ = [
    "cohort_dir",
    "cohort_root",
    "delete",
    "generations",
    "list_cohorts",
    "load",
    "new_id",
    "owner_path",
    "read_owner",
    "record_generation",
    "save",
    "write_owner",
]
