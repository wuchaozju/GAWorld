"""Rebuild one resident from what the world left on disk.

``gaworld/interview/local.py`` used to import the CLI (``generative_city_sim``)
to rebuild the residents it interviews: their profile, their state, their
memory, their goals, their news background. The CLI is an entry point, not a
library — the architecture contract in ``tests/test_architecture.py`` says the
library must never reach back up into it — and half of what it needed were
module-level constants that only existed because the CLI happened to own
them.

This module is the missing public concept: **give me resident *n* as the
world currently sees them.** The pieces it assembles already had homes of
their own (:mod:`gaworld.sim.agent_setup` for the profile and the places,
:mod:`gaworld.memory.store` for the memory, :mod:`gaworld.goals` for the
goals); this is the one function that puts them together.

``city`` picks a city bundle instead of the configured world; ``memory_dir``
overrides where the memories and goals live. Both are optional, and by
default the answers come from :mod:`gaworld.settings` and
:mod:`gaworld.worlds.paths` — not from a module-level constant.
"""

from __future__ import annotations

from typing import Any

__all__ = ["reconstruct"]


def _city_paths(city: str | None, config: dict[str, Any]) -> tuple[str, str, str]:
    """``(csv_path, md_path, map_path)`` for the city being reconstructed."""
    if city:
        from gaworld.city.bundle import resolve_city
        from gaworld.worlds import paths as world_paths

        bundle = resolve_city(str(city), world_paths.REPO_ROOT)
        return (
            str(bundle.state_csv_path),
            str(bundle.profiles_md_path),
            str(bundle.virtual_map_path),
        )
    return (
        str(config.get("csv_path", "")),
        str(config.get("md_path", "")),
        str(config.get("map_path", "data/citymap.md")),
    )


def reconstruct(
    agent_id: int,
    city: str | None = None,
    memory_dir: str | None = None,
    frame: Any = None,
    city_map: Any = None,
    news_cache: list[Any] | None = None,
    news_sources: list[Any] | None = None,
) -> dict[str, Any]:
    """One resident, rebuilt from the world's own artefacts.

    Their profile and starting state come from the corpus, their places from
    the map (or from what they were last seen doing), their memory from the
    memory store, their goals from the goals file — and their news background
    from the same bootstrap the simulation would give them.

    ``frame``, ``city_map``, ``news_cache`` and ``news_sources`` may be passed
    in when the caller already has them: a round that interviews eighty
    residents reads the corpus and the map once, not eighty times. Leave them
    as ``None`` and they are read here.
    """
    from gaworld.goals import load_agent_goals
    from gaworld.memory.store import load_agent_memory, seed_vector_db_from_memory
    from gaworld.settings import CONFIG
    from gaworld.sim.agent_setup import build_agent
    from gaworld.sim.news import load_news_cache, load_news_sources
    from gaworld.sim.rag_bootstrap import bootstrap_external_rag
    from gaworld.world.city_map import load_city_map_for_mode

    config = CONFIG
    csv_path, md_path, map_path = _city_paths(city, config)
    if frame is None:
        import pandas as pd

        frame = pd.read_csv(csv_path)
    if city_map is None:
        city_map = load_city_map_for_mode(map_path)
    agent = build_agent(int(agent_id), frame, city_map=city_map, md_path=md_path, map_path=map_path)

    stateful = bool(config.get("stateful"))
    if stateful:
        agent["memory"] = load_agent_memory(agent["id"])
        seed_vector_db_from_memory(agent)
    else:
        agent["memory"] = []

    goals_enabled = bool((config.get("goals") or {}).get("enabled", True))
    if stateful and goals_enabled:
        agent["goals"] = load_agent_goals(
            agent["id"], memory_dir or str(config.get("memory_dir", "output/memory"))
        )
    else:
        agent["goals"] = {}

    if news_cache is None or news_sources is None:
        news_config = config.get("news") or {}
        if bool(news_config.get("enabled", False)):
            sources = load_news_sources(news_config.get("sources_path"))
            cache = load_news_cache(news_config.get("cache_path"))
        else:
            sources, cache = [], []
    else:
        sources, cache = news_sources, news_cache
    bootstrap_external_rag(agent, news_cache=cache, news_sources=sources)
    return agent
