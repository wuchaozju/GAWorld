"""Who may call what, once accounts are on.

Members get an allowlist of writes that touch nothing shared: interviews,
games, research analysis and distilling a persona into ``output/personas/``.
What those make belongs to its maker (``gaworld.accounts.ownership``): only
they and admins list, read or delete it.
City-bundle edits need ``can_create_city`` (and, for an existing city, being
its creator — checked by the dashboard, which knows the city). World writes —
the run, its config, the residents' files, interventions — are allowed in the
request's active world to its owner (``gaworld.worlds``); in the shared default
world they stay admin-only. Everything else that writes is admin-only; reads
are open to every signed-in member (secrets are already masked by the API, and
the dashboard only lets a request into a world its user may see).
"""

from __future__ import annotations

import re
from typing import Any, Literal

Level = Literal["public", "member", "city", "world", "admin"]

#: Pages and endpoints a visitor without a session must reach to sign in.
PUBLIC_PAGES = ("/login", "/join", "/reset", "/register", "/verify", "/recover")
PUBLIC_PREFIXES = ("/site/auth/", "/site/home/")
PUBLIC_API = {
    ("GET", "/api/health"),
    ("HEAD", "/api/health"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/reset"),
    ("GET", "/api/auth/me"),
}

ADMIN_READS = (
    "/api/auth/users",
    "/api/auth/invites",
    "/api/auth/audit",
    "/api/auth/usage",
    "/api/analytics/system",
    # Crowd sessions share a service/store and are not yet owner-scoped.
    "/api/crowdsourcing/",
)

#: Requests that start model calls: refused once a member's daily quota is used
#: up (the dashboard checks; admins are exempt). Saving config, stopping a run
#: or deleting something never is.
QUOTA_GATED_EXACT = {
    "/api/job-board",
    "/api/background/interview",
    "/api/background/draft",
    "/api/resident-projects",
    "/api/parallel-worlds/start",
    "/api/parallel-worlds/interpret",
    "/api/settings/llm/test",
    "/api/run/start",
    "/api/run/schedule",
    "/api/interview",
    "/api/interview/run",
    "/api/research/analyze",
    "/api/research/digest",
    "/api/persona/distill",
    "/api/cohort/research",
    "/api/research/policy/run",
    "/api/research/governance/run",
    "/api/research/policy/housing-renewal",
    "/api/research/forecast/run",
    "/api/research/replication/extract",
    "/api/research/replication/run",
    "/api/research/games/design",
    "/api/research/games/sessions",
    "/api/arena/run",
    "/api/arena/generate",
    "/api/city/create",
    "/api/city/population",
    "/api/city/agent",
    "/api/city/knowledge",
    "/api/city/news",
}
QUOTA_GATED_PREFIX = ("/api/games/",)


STUDY_ACTIONS = frozenset(
    {
        "update",
        "approve",
        "run",
        "stop",
        "pause",
        "resume",
        "reset",
        "delete",
        "quick",
        "provider",
        "revise",
        "manuscript",
    }
)


def study_action(path: str) -> str | None:
    parts = path.strip("/").split("/")
    if parts == ["api", "research", "studies"]:
        return "create"
    if len(parts) == 5 and parts[:3] == ["api", "research", "studies"] and parts[4] in STUDY_ACTIONS:
        return parts[4]
    return None


def quota_gated(path: str) -> bool:
    path = path.rstrip("/") or "/"
    if path.startswith("/api/job-board/"):
        return path.rsplit("/", 1)[-1] in {"retry", "revise", "extract"}
    if path.startswith("/api/research/organization-intelligence/comparisons/"):
        return path.rsplit("/", 1)[-1] in {"analyze", "run", "resume"}
    if path.startswith("/api/research/team-handover/"):
        return False  # The frozen handover engine is standard-library-only: zero provider calls.
    if path.startswith("/api/research/organization-intelligence/") and path.endswith("/run"):
        return True
    if path.startswith("/api/research/replication/") and path.endswith("/interpret"):
        return True
    if path.startswith("/api/research/batches/") and path.rsplit("/", 1)[-1] in {"run", "resume"}:
        return True
    return (
        path in QUOTA_GATED_EXACT
        or path.startswith(QUOTA_GATED_PREFIX)
        or study_action(path) in {"create", "approve", "run", "resume", "reset", "manuscript"}
    )


def model_free_request(path: str, payload: Any) -> bool:
    """A model-capable route may use only storage or fixed rules for a request."""
    if not isinstance(payload, dict):
        return False
    path = path.rstrip("/")
    if path == "/api/research/games/design":
        # Template copying never falls back to generation, even for unknown ids.
        return "template_id" in payload
    if path == "/api/research/games/sessions":
        from gaworld.accounts import ownership
        from gaworld.research import game_classics, serious_game

        game = serious_game.load_game(str(payload.get("game_id") or ""))
        return bool(
            game
            and ownership.visible(game)
            and game_classics.human_decisions_only(game["spec"], payload.get("seats"))
        )
    return path == "/api/research/governance/run" and payload.get("mode", "offline") == "offline"


MEMBER_WRITES_EXACT = {
    "/api/place-library/add",
    "/api/place-library/remove",
    "/api/resident-projects",
    # Cross-world destinations are checked individually by knowledge_api.
    "/api/knowledge/preview",
    "/api/knowledge/send",
    "/api/auth/tokens",
    "/api/auth/tokens/revoke",
    "/api/population/preview",
    "/api/settings/llm/credential",
    "/api/settings/llm/test",
    "/api/todos/create",
    "/api/todos/create-form",
    "/api/todos/update",
    "/api/auth/logout",
    "/api/auth/password",
    "/api/interview",
    "/api/interview/plan",
    "/api/interview/run",
    "/api/research/analyze",
    "/api/research/digest",
    "/api/research/extract",
    "/api/research/studies",
    "/api/research/governance/run",
    "/api/research/governance/library",
    "/api/persona/distill",
    "/api/cohort/preview",
}
MEMBER_WRITES_PREFIX = (
    "/api/collaboration/organization-methods",
    "/api/research/organization-intelligence",
    "/api/research/team-handover",
    "/api/games/",
    "/api/arena/",
    "/api/research/games",
    "/api/research/policy",
    "/api/research/forecast",
    "/api/research/replication",
    "/api/research/plans/",
)

#: Deletes whose handler only removes the caller's own record.
OWNER_DELETES = {"/api/interview/delete", "/api/research/delete", "/api/persona/delete", "/api/cohort/delete"}

#: Writes that land in the active world. Each was checked to resolve its path
#: through the world-aware config (the Big Five table is the world's own copy
#: under ``seed/``). Life events still read global files and so stay admin-only.
WORLD_WRITES_EXACT = {
    "/api/job-board",
    "/api/media/publish",
    "/api/background/scenarios",
    "/api/background/advance",
    "/api/background/interview",
    "/api/background/draft",
    "/api/hbe/mobile/invite",
    "/api/hbe/mobile/revoke",
    "/api/hbe/mobile/devices",
    "/api/hbe/start",
    "/api/hbe/stop",
    "/api/hbe/resume",
    "/api/population/generate",
    "/api/population/group-run",
    "/api/population/validate",
    "/api/settings/llm/routing",
    "/api/config",
    "/api/run/start",
    "/api/run/stop",
    "/api/run/schedule",
    "/api/run/schedule/cancel",
    "/api/agents",
    "/api/population/students/preview",
    "/api/population/students/append",
    # The cohort archive lives inside the active world's directory, so
    # researching and editing a distribution are world writes too — a member
    # may not fill another owner's world with their own cohorts.
    "/api/cohort/research",
    "/api/cohort/save",
    "/api/cohort/generate",
}
WORLD_WRITES_PREFIX = ("/api/job-board/", "/api/interventions/", "/api/organizations/")
WORLD_AGENT_WRITES = ("profile", "state", "goals", "memory", "finance", "relationships", "big5")

#: City-bundle writes. `/api/city/select` repoints the shared world: admin.
CITY_WRITES = {
    "/api/city/create",
    "/api/city/population",
    "/api/city/agent",
    "/api/city/migrate",
    "/api/city/knowledge",
    "/api/city/news",
    "/api/city/delete",
}


def required(method: str, path: str) -> Level:
    path = path.rstrip("/") or "/"
    if method in ("GET", "HEAD") and (
        path
        in {
            "/",
            "/explore",
            "/plaza",
            "/site/index.html",
            "/site/theme.js",
            "/site/url.js",
            "/site/brand.css",
            "/site/city-lab.css",
        }
        or (path.startswith("/site/community/") and not path.endswith("workspace.html"))
        or re.fullmatch(r"/(publications|people|posts)/[A-Za-z0-9_-]+", path)
        or path
        in {
            "/api/community/publications",
            "/api/community/posts",
            "/api/community/comments",
            "/api/community/attachment",
        }
        or re.fullmatch(r"/api/community/(publications|people|posts)/[A-Za-z0-9_-]+", path)
    ):
        return "public"
    if path == "/api/auth/config" and method in ("GET", "HEAD"):
        return "public"
    if method == "POST" and path in {
        "/api/auth/verify",
        "/api/auth/resend",
        "/api/auth/recover",
        "/api/auth/recover/reset",
    }:
        return "public"
    if path.startswith("/api/community/"):
        return "member"
    if path in {"/api/auth/profile", "/api/auth/sessions/close-others"}:
        return "member"
    if (method, path) in PUBLIC_API or path in PUBLIC_PAGES or path.startswith(PUBLIC_PREFIXES):
        return "public"
    if method in ("GET", "HEAD"):
        return "admin" if path.startswith(ADMIN_READS) else "member"
    if path in CITY_WRITES:
        return "city"
    if path in WORLD_WRITES_EXACT or path.startswith(WORLD_WRITES_PREFIX):
        return "world"
    parts = path.split("/")  # ["", "api", "agents", "<id>", "<what>"]
    if len(parts) == 5 and parts[2] == "agents" and parts[4] in WORLD_AGENT_WRITES:
        return "world"
    if path in ("/api/worlds/settings", "/api/worlds/broadcast"):
        return "admin"
    if path in {
        "/api/hbe/mobile/exchange",
        "/api/hbe/mobile/claim",
        "/api/hbe/mobile/results",
        "/api/hbe/mobile/resume",
        "/api/hbe/mobile/release",
        "/api/hbe/mobile/leave",
    }:
        return "member"  # Device credentials are additionally scoped to one world and attempt.
    if path.startswith("/api/play/"):
        return "member"  # playing a resident; the world's openness is checked by the handler
    if path.startswith("/api/worlds/"):
        return "member"  # creating, selecting; owning the world is checked by the handler
    if path.startswith("/api/cluster/"):
        return "member"  # a world's nodes; owning the world is checked by the handler
    if study_action(path) is not None:
        return "member"  # every study handler checks ownership before reading or writing
    if len(parts) == 7 and parts[2:5] == ["research", "governance", "jobs"] and parts[6] == "stop":
        return "member"
    if path in {"/api/research/batches", "/api/research/batches/import"} or (
        len(parts) == 6
        and parts[2:4] == ["research", "batches"]
        and parts[5] in {"run", "pause", "resume", "stop", "compare"}
    ):
        return "member"  # batch handlers enforce the same user/world ownership boundary
    # Deleting is owner business: these handlers check the record's owner
    # (gaworld.accounts.ownership); every other delete stays admin-only.
    if "delete" in path.split("/"):
        owner_checked = path in OWNER_DELETES or (
            path.startswith(
                (
                    "/api/research/games/",
                    "/api/research/policy/",
                    "/api/research/governance/",
                    "/api/research/replication/",
                    "/api/research/studies/",
                    "/api/research/forecast/",
                )
            )
            and path.endswith("/delete")
        )
        return "member" if owner_checked else "admin"
    if path in MEMBER_WRITES_EXACT or path.startswith(MEMBER_WRITES_PREFIX):
        return "member"
    return "admin"


def allows(user: dict[str, Any] | None, level: Level, world: dict[str, Any] | None = None) -> bool:
    """*world* is the request's active world (None = the shared default)."""
    if level == "public":
        return True
    if user is None:
        return False
    if user.get("role") == "admin":
        return True
    if level == "member":
        return True
    if level == "city":
        return bool(user.get("can_create_city"))
    if level == "world":
        return world is not None and world.get("owner_id") == user.get("id")
    return False


#: Config sections a member may change in their running world through
#: ``POST /api/interventions/update_config``: simulation parameters. Left out on
#: purpose: model providers, web fetching (news, RAG), webhooks and code
#: adapters (real_work), outside services (moltbook, twin, distributed,
#: openclaw), plugin and pipeline assembly, worker counts.
CONFIG_PARAM_SECTIONS = frozenset({
    "education",
    "action_space", "anomaly", "car_ownership", "daily_planning", "dynamic_behavior", "economy",
    "family", "goals", "home", "human_realism", "interests", "intervention", "life_events",
    "local_physical", "location_assignment", "memory", "mode_choice", "multiplayer", "personality",
    "replan", "routine_change", "spatial_preferences", "spontaneity", "traffic", "transport_habit", "travel",
    "two_wheeler_ownership", "organizations",
})  # fmt: skip
#: Single keys outside those sections the console itself sends to a running world.
CONFIG_PARAM_KEYS = frozenset({"cluster.sync_timeout_seconds"})
#: A key naming a place (file, directory, URL) or a credential is never a
#: simulation parameter, whatever section it sits in.
_PLACE_OR_SECRET = re.compile(r"(path|dir|file|root|url|token|key|secret|hook|server)s?$", re.IGNORECASE)


def _plain(value: Any) -> bool:
    if isinstance(value, (list, tuple)):
        return all(_plain(item) for item in value)
    return value is None or isinstance(value, (bool, int, float, str))


def config_update_refusal(path: Any, value: Any) -> str | None:
    """Why a member may not ``update_config`` *path* to *value*, or None.

    The in-process intervention stays unrestricted (it is the researcher's
    API); this guards the HTTP door a world's owner reaches, which would
    otherwise let a member repoint the run's files, model endpoint or webhooks.
    """
    parts = [part for part in str(path or "").split(".") if part]
    dotted = ".".join(parts)
    if not parts:
        return None  # the intervention itself rejects an empty path
    if parts[0] not in CONFIG_PARAM_SECTIONS and dotted not in CONFIG_PARAM_KEYS:
        return f"成员只能在运行中调整仿真参数，不能改 `{parts[0]}`"
    if any(_PLACE_OR_SECRET.search(part) for part in parts):
        return f"`{dotted}` 是路径、地址或凭据，运行中不能改"
    if not _plain(value):
        return "只能设为数字、文字、开关或它们的列表"
    return None
