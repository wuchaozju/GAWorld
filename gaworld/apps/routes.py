"""The dashboard API modules that answer a whole path prefix on their own.

Each listed module has ``handle_get(path, query)`` and/or
``handle_post(path, payload)`` returning ``(body, status)``; the dashboard turns
that into the JSON response. Order matters as it did in the old ``if`` chain:
the first matching route wins. Routes that need the request's user, the account
store or a cookie (auth, worlds, cluster, play, city writes) stay in
``dashboard_server``'s handler, ahead of or after this table where they were.

A new subsystem adds one line here instead of another branch to the handler.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Route:
    module: str
    prefix: str
    #: Also answer the prefix without its trailing slash (``/api/interventions``).
    bare: bool = False

    def matches(self, path: str) -> bool:
        return path.startswith(self.prefix) or (self.bare and path == self.prefix.rstrip("/"))


@dataclass(frozen=True)
class Download:
    """A delegate-owned authorized download, sent using the shared handler."""

    content: bytes
    media_type: str
    filename: str


GET_ROUTES = (
    Route("place_library_api", "/api/place-library/", bare=True),
    Route("countries_api", "/api/countries/", bare=True),
    Route("background_api", "/api/background/"),
    Route("resident_lifecycle_api", "/api/resident-lifecycle/", bare=True),
    Route("education_api", "/api/education/"),
    Route("hbe_api", "/api/hbe/"),
    Route("organization_artifacts_api", "/api/collaboration/files/"),
    Route("community_api", "/api/community/"),
    Route("workspace_api", "/api/workspace/"),
    Route("health_api", "/api/health"),
    # Kernel surface: generic interventions (the SSE record stream and the
    # OpenAPI spec are answered by the handler, ahead of this table).
    Route("kernel_api", "/api/interventions/", bare=True),
    Route("organizations_api", "/api/organizations/", bare=True),
    Route("resident_feed_api", "/api/resident-feed/"),
    Route("infosources_api", "/api/infosources/"),
    # The city's press: what it published, who read it, how far it reached.
    Route("media_api", "/api/media/"),
    Route("bench_api", "/api/bench/"),
    Route("economy_api", "/api/economy/"),
    # Population Studio / group mode.
    Route("population_api", "/api/population"),
    Route("import_api", "/api/import"),
    # LLM persona authoring/enrichment (Agent Studio / population panel).
    Route("persona_generate_api", "/api/persona-generate", bare=True),
    # 按群体生成：检索群体特征分布 → 复核 → 批量建人 (Agent Studio).
    Route("resident_skills_api", "/api/skills/residents/"),
    Route("resident_project_api", "/api/resident-projects/", bare=True),
    Route("job_board_api", "/api/job-board/", bare=True),
    Route("knowledge_api", "/api/knowledge/"),
    Route("cohort_api", "/api/cohort/"),
    # 游戏场 (playground). The arena keeps its own older namespace; every other
    # game hangs off /api/games/<game>/.
    Route("arena_api", "/api/arena"),
    Route("games_api", "/api/games/"),
    Route("family_api", "/api/family"),
    # Trailing slash on purpose: the single-agent `POST /api/interview` is a
    # different, older endpoint and must not be shadowed.
    Route("interview_api", "/api/interview/"),
    Route("organization_methods_api", "/api/collaboration/organization-methods/", bare=True),
    Route("organization_comparison_api", "/api/research/organization-intelligence/comparisons/", bare=True),
    Route("team_handover_api", "/api/research/team-handover/", bare=True),
    Route("organization_intelligence_api", "/api/research/organization-intelligence/", bare=True),
    Route("research_batches_api", "/api/research/batches", bare=True),
    Route("research_api", "/api/research/"),
    Route("persona_api", "/api/persona/"),
    Route("external_systems_api", "/api/external-systems"),
    Route("parallel_worlds_api", "/api/parallel-worlds"),
    Route("settings_api", "/api/settings"),
    Route("city_api", "/api/city"),
    Route("moltbook_api", "/api/moltbook"),
    Route("home_api", "/api/home"),
)

POST_ROUTES = (
    Route("place_library_api", "/api/place-library/", bare=True),
    Route("countries_api", "/api/countries/", bare=True),
    Route("background_api", "/api/background/"),
    Route("hbe_api", "/api/hbe/"),
    Route("student_samples_api", "/api/population/students/"),
    Route("community_api", "/api/community/"),
    Route("kernel_api", "/api/interventions/"),
    Route("life_event_cancel_api", "/api/life-events/cancel/", bare=True),
    Route("organizations_api", "/api/organizations/", bare=True),
    Route("analysis_api", "/api/analysis/"),
    Route("bench_api", "/api/bench/"),
    Route("population_api", "/api/population"),
    Route("import_api", "/api/import"),
    Route("persona_generate_api", "/api/persona-generate", bare=True),
    Route("resident_project_api", "/api/resident-projects/", bare=True),
    Route("job_board_api", "/api/job-board/", bare=True),
    Route("knowledge_api", "/api/knowledge/"),
    Route("cohort_api", "/api/cohort/"),
    Route("arena_api", "/api/arena"),
    Route("games_api", "/api/games/"),
    Route("family_api", "/api/family"),
    Route("interview_api", "/api/interview/"),
    Route("organization_methods_api", "/api/collaboration/organization-methods/", bare=True),
    Route("organization_comparison_api", "/api/research/organization-intelligence/comparisons/", bare=True),
    Route("team_handover_api", "/api/research/team-handover/", bare=True),
    Route("organization_intelligence_api", "/api/research/organization-intelligence/", bare=True),
    Route("research_batches_api", "/api/research/batches", bare=True),
    Route("research_api", "/api/research/"),
    Route("persona_api", "/api/persona/"),
    Route("external_systems_api", "/api/external-systems"),
    Route("parallel_worlds_api", "/api/parallel-worlds"),
    Route("settings_api", "/api/settings"),
    Route("moltbook_api", "/api/moltbook"),
    Route("media_api", "/api/media/"),
)


def find(routes: tuple[Route, ...], path: str) -> Route | None:
    return next((route for route in routes if route.matches(path)), None)


def dispatch_get(path: str, query: dict) -> tuple[Any, int] | None:
    """``(body, status)`` from the module owning *path*, or None if none does."""
    route = find(GET_ROUTES, path)
    if route is None:
        return None
    return importlib.import_module(f"gaworld.apps.{route.module}").handle_get(path, query)


def dispatch_post(path: str, payload: dict) -> tuple[Any, int] | None:
    route = find(POST_ROUTES, path)
    if route is None:
        return None
    return importlib.import_module(f"gaworld.apps.{route.module}").handle_post(path, payload)
