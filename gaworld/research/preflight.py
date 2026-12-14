"""Protocol-level preflight and runtime compatibility, free of HTTP.

The dashboard's preflight used to sit in ``gaworld/apps/research_api.py``,
where it reached for the request's world and the caller's account budget.
Both belong to the caller, not to the protocol, so they are arguments here.
The dashboard passes its own; an exported experiment package — which runs
with no server at all — passes the local machine's. Same checks, same
numbers, one implementation.
"""

from __future__ import annotations

import copy
from typing import Any

from gaworld.research.protocol import Protocol

__all__ = ["budget_policy", "check_runtime_compatibility", "default_agents", "preflight"]


def budget_policy(
    config: dict[str, Any],
    protocol: dict[str, Any],
    *,
    member: bool = False,
    member_limit: int | None = None,
) -> dict[str, Any]:
    """The call budget this run gets. ``member`` is the caller's business."""
    from gaworld.research.budget import resolve_budget

    return resolve_budget(config, protocol, member=member, member_limit=member_limit)


def default_agents(config: dict[str, Any], repo_root: str) -> int:
    """How many residents this population holds; the runner's fallback size."""
    from gaworld.research.budget import resolved_agent_ids

    return len(resolved_agent_ids(config, repo_root)) or 5


def preflight(
    protocol: Protocol,
    *,
    base_config: dict[str, Any],
    repo_root: str,
    member: bool = False,
    member_limit: int | None = None,
) -> dict[str, Any]:
    """The gate before approval, answered the same with or without a server."""
    from gaworld.accounts import policy
    from gaworld.llm import credentials
    from gaworld.research import protocol as protocol_mod
    from gaworld.research.budget import budget_candidates, mode_checks

    source_config = base_config
    policy_error = ""
    try:
        budget = budget_policy(source_config, protocol.to_dict(), member=member, member_limit=member_limit)
    except ValueError as exc:
        policy_error = str(exc)
        budget = budget_policy(source_config, {}, member=member, member_limit=member_limit)
    agents = default_agents(source_config, repo_root)
    check = protocol_mod.preflight(protocol, default_agents=agents, call_budget=budget["call_budget"])
    check["budget"].update(
        http_budget=budget["http_budget"],
        maximum=budget["maximum"],
        policy_version=budget["version"],
    )
    protocol.budget = dict(check["budget"])
    if policy_error:
        check["errors"].append(policy_error)
    check["policy"] = budget
    check["modes"] = mode_checks(protocol, source_config, agents=agents, call_budget=budget["call_budget"])
    check["candidates"] = budget_candidates(
        protocol, source_config, call_budget=budget["call_budget"], repo_root=repo_root
    )
    if member:
        # Model-generated patches are untrusted input, just like HTTP patches.
        def inspect(value: Any, path: str) -> None:
            if isinstance(value, dict) and value:
                for key, item in value.items():
                    inspect(item, f"{path}.{key}" if path else str(key))
            else:
                reason = policy.config_update_refusal(path, value)
                if reason:
                    check["errors"].append(reason)

        for condition in protocol.conditions:
            for key, value in (condition.get("config") or {}).items():
                inspect(value, str(key))
    config = copy.deepcopy(source_config)
    if protocol.sim_provider:
        routing = config.setdefault("llm", {}).setdefault("routing", {})
        routing["default"] = protocol.sim_provider
        routing["tasks"] = dict.fromkeys(routing.get("tasks") or {}, protocol.sim_provider)
    try:
        credentials.validate_launch(config, http_budget=budget["http_budget"])
    except ValueError as exc:
        check["errors"].append(str(exc))
    check["ok"] = not check["errors"]
    return check


def check_runtime_compatibility(protocol: Protocol, config: dict[str, Any], repo_root: str) -> dict[str, Any]:
    """Reject a protocol that cannot run against this population or engine."""
    from gaworld.research.editing import validate_code_overrides
    from gaworld.research.quick import compatibility_errors, validate_sample

    for condition in protocol.conditions:
        patch = condition.get("config") or {}
        validate_code_overrides(patch)
        forbidden = set(patch) & {
            "city",
            "csv_path",
            "md_path",
            "map_path",
            "agent_ids",
            "llm",
            "long_run",
        }
        if forbidden:
            raise ValueError("研究条件不能替换共享人口、模型或运行引擎：" + ", ".join(sorted(forbidden)))
    if protocol.mode == "daily_brief":
        errors = compatibility_errors(protocol, config)
        if errors:
            raise ValueError("；".join(errors))
    return validate_sample(protocol, config, repo_root)
