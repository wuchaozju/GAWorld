"""Seeding a resident's background from the news, before the run starts.

The orchestrator moved out of ``generative_city_sim.py`` on 2026-11-27.
``gaworld/interview/local.py`` needs to rebuild a resident and give them the
same background the simulation would, and it may not import the CLI — so the
orchestrator had to have a home of its own.

It lives here, inside ``gaworld/sim``, because its workers live in sim
private modules (``_rag``, ``_news``) and only sim may import those. The
config is read at call time, not at import: test fixtures replace
``CONFIG["external_rag"]`` wholesale before each run, and a snapshot taken at
import misses their patches — the simulator used to silently still fire the
network-heavy bootstrap during the e2e smoke run.
"""

from __future__ import annotations

from typing import Any

from gaworld.logging_setup import get_logger
from gaworld.settings import CONFIG
from gaworld.sim._news import (
    _build_agent_preferred_sites,
    _choose_info_target,
    _domain_from_url,
)
from gaworld.sim._rag import (
    _agent_has_external_rag,
    _llm_bootstrap_external_items,
    _summarize_bootstrap_web_item,
)
from gaworld.sim._utils import _sanitize_extra_text
from gaworld.sim.external_info import store_external_info_for_agent

__all__ = ["bootstrap_external_rag"]

_LOG = get_logger("gaworld.sim.rag_bootstrap")


def _info_seek_config() -> dict[str, Any]:
    """The web-search settings the news module reads."""
    news_config = CONFIG.get("news", {})
    if not isinstance(news_config, dict):
        return {}
    seek = news_config.get("info_seek", news_config.get("curiosity_search", {}))
    return seek if isinstance(seek, dict) else {}


def bootstrap_external_rag(
    agent: dict[str, Any],
    news_cache: list[Any] | None = None,
    news_sources: list[Any] | None = None,
) -> list[dict[str, Any]]:
    """Give a resident a starting background: profile notes and a web item.

    Never raises. A failed model call degrades to "no seed for that part"
    and the run continues — the alternative is a bootstrap that can abort a
    whole simulation because one model endpoint is down.
    """
    # Read from CONFIG at call time (not the module-load snapshot
    # EXTERNAL_RAG_CONFIG): test fixtures replace CONFIG["external_rag"]
    # wholesale before each run, so the snapshot misses their patches —
    # the simulator used to silently still fire the network-heavy
    # bootstrap during the e2e smoke run. (Phase 3 perf fix.)
    bootstrap_cfg = CONFIG.get("external_rag", {}).get("bootstrap", {})
    if not isinstance(bootstrap_cfg, dict) or not bootstrap_cfg.get("enabled", False):
        return []
    # Prefer the standalone seed generator for unified bootstrap behavior.
    if bootstrap_cfg.get("use_seed_script", False):
        try:
            import generate_agent_rag_seed as rag_seed_script

            inserted, status = rag_seed_script.generate_for_runtime_agent(
                agent=agent,
                profile_items=int(bootstrap_cfg.get("profile_items", 3)),
                web_items=int(bootstrap_cfg.get("web_items", 1)),
                use_web=bool(bootstrap_cfg.get("use_web_search", True)),
                force=not bool(bootstrap_cfg.get("only_when_empty", True)),
            )
            if inserted or status == "skipped_existing":
                return inserted
        except Exception as exc:
            # Fall back to in-module bootstrap to keep simulation resilient.
            _LOG.warning("rag_seed_script bootstrap failed for agent %s: %s", agent.get("id"), exc)
    if bootstrap_cfg.get("only_when_empty", True) and _agent_has_external_rag(agent):
        return []

    stateful = bool(CONFIG.get("stateful"))
    max_chars = int(bootstrap_cfg.get("max_chars_per_item", 280))
    inserted = []
    try:
        profile_items = _llm_bootstrap_external_items(
            agent,
            max_items=int(bootstrap_cfg.get("profile_items", 3)),
            max_chars=max_chars,
        )
    except Exception as exc:
        # Match the sibling seed-script substep: degrade to no profile seed and
        # keep the simulation going (e.g. LLM endpoint down / transient error).
        _LOG.warning(
            "external_rag profile-seed bootstrap failed for agent %s: %s — skipping seed, continuing",
            agent.get("id"),
            exc,
        )
        profile_items = []
    for item in profile_items:
        payload = store_external_info_for_agent(
            agent,
            item,
            timestamp=None,
            source="init_seed_profile",
            persist=stateful,
        )
        if payload:
            inserted.append(payload)

    if not bootstrap_cfg.get("use_web_search", True):
        return inserted

    info_seek_config = _info_seek_config()
    seed_config = dict(info_seek_config)
    seed_config.update(
        {
            "prefer_source_visit_ratio": 1.0 if bootstrap_cfg.get("prefer_cached_news", True) else 0.0,
            "max_results": max(2, int(info_seek_config.get("max_results", 4))),
        }
    )
    preferred_sites = _build_agent_preferred_sites(
        agent,
        news_sources=news_sources or [],
        news_cache=news_cache or [],
        max_sites=int(info_seek_config.get("preferred_sites_per_agent", 6)),
    )
    seen_urls = set()
    used_queries = set()
    for _ in range(max(0, int(bootstrap_cfg.get("web_items", 1)))):
        target = _choose_info_target(
            agent=agent,
            news_cache=news_cache or [],
            news_sources=news_sources or [],
            preferred_sites=preferred_sites,
            seen_urls=seen_urls,
            used_queries=used_queries,
            config=seed_config,
        )
        if not target:
            break
        url = str(target.get("url", "")).strip()
        if not url:
            continue
        seen_urls.add(url)
        query = str(target.get("query", "")).strip()
        if query:
            used_queries.add(query)
        content = _sanitize_extra_text(target.get("content", ""), max_chars=900)
        if not content:
            continue
        try:
            text = _summarize_bootstrap_web_item(
                agent,
                target.get("title", ""),
                content,
                url,
                max_chars=max_chars,
            )
        except Exception as exc:
            _LOG.warning(
                "external_rag web-seed summarize failed for agent %s (%s): %s — skipping item",
                agent.get("id"),
                url,
                exc,
            )
            continue
        domain = _domain_from_url(url) or "web"
        payload = store_external_info_for_agent(
            agent,
            text,
            timestamp=target.get("fetched_at", "") or "",
            source=f"init_seed_web:{domain}",
            persist=stateful,
        )
        if payload:
            inserted.append(payload)
    return inserted
