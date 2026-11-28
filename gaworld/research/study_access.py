"""Reading a study the caller is allowed to see.

``gaworld/apps/research_api.py`` used to own this, and
``gaworld/community/sources.py`` imported it from there to share a study
into the community panel — a domain package reaching into the HTTP layer for
one predicate.

The predicate is four conditions, all of them about the caller rather than
about the study: the study exists, the account may see it, the workspace
allows it, and it belongs to the world the caller is currently in.

``ownership.visible`` reads the request's user out of a context variable, so
it is read at call time and never cached: the same id means different things
to two callers.
"""

from __future__ import annotations

from typing import Any

__all__ = ["StudyNotFound", "load_visible_study"]


class StudyNotFound(LookupError):
    """No study with that id — or none this caller may see. The caller answers 404."""


def load_visible_study(study_id: str) -> Any:
    """The study by id, if this caller may see it.

    Raises :class:`StudyNotFound` when the study does not exist or when any
    of the four conditions above fails.
    """
    from gaworld.accounts import ownership
    from gaworld.research import study as study_mod
    from gaworld.research import workspaces
    from gaworld.worlds import paths as world_paths

    found = study_mod.load_study(study_id)
    if found is None or not ownership.visible(found.to_dict()):
        raise StudyNotFound(study_id)
    if not workspaces.visible(found.to_dict()):
        raise StudyNotFound(study_id)
    world = world_paths.current_world() or {}
    if found.world_id and found.world_id != str(world.get("id") or ""):
        raise StudyNotFound(study_id)
    return found
