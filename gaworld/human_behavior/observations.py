"""Visible, immutable observations and non-binding candidate descriptions."""

import hashlib
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from .contracts import canonical, digest
from .storage import Store

VISIBILITY_VERSION = "hbe-own-public-v1"
CANDIDATE_VERSION = "hbe-candidates-v1"


def observation_digest(observation: dict, routes_json: bytes) -> str:
    """Hash the exact canonical document, reusing the unchanged public graph bytes."""
    result = hashlib.sha256(b"{")
    for index, key in enumerate(sorted(observation)):
        if index:
            result.update(b",")
        result.update(canonical(key).encode())
        result.update(b":")
        result.update(routes_json if key == "routes" else canonical(observation[key]).encode())
    result.update(b"}")
    return result.hexdigest()


def decorate_observation(
    store: Store,
    observation: dict,
    run_id: str,
    world_id: str,
    *,
    content_hash: str | None = None,
    route_versions: Mapping[str, int] | None = None,
) -> dict:
    agent = observation["self"]
    return {
        "run_id": run_id,
        "world_id": world_id,
        "content_hash": digest(observation) if content_hash is None else content_hash,
        "visibility_policy_version": VISIBILITY_VERSION,
        "entity_versions": MappingProxyType(
            {
                f"agent:{agent['agent_id']}": agent["version"],
                f"account:{agent['account_id']}": observation["own_account"]["version"],
                **(
                    {key: value["version"] for key, value in observation["routes"].items()}
                    if route_versions is None
                    else route_versions
                ),
            }
        ),
        "known_roles": (agent.get("occupation", "unspecified"),),
        "observable_relations": (),
        "visible_event_ids": tuple(store.get("meta:visible_events")["event_ids"])
        if store.contains("meta:visible_events")
        else (),
    }


def candidates(observation: Mapping[str, Any]) -> list[dict]:
    """No locks or hidden counterparty/capacity balances are exposed to policies."""
    place = observation["self"]["location_id"]
    rows = []
    # P1 public graph nodes are fixed; private homes require own-household membership.
    accessible = {observation["self"].get("home_id"), "work", "shop", "public"}
    for key, edge in observation["routes"].items():
        if edge["from_id"] == place and edge["open"] and edge["to_id"] in accessible:
            rows.append(
                {
                    "candidate_id": key,
                    "activity_code": "commute",
                    "location_id": edge["to_id"],
                    "route_id": key[5:],
                    "duration_bounds_s": [edge["duration_s"], edge["duration_s"]],
                    "estimated_cost_minor": edge["fare_minor"],
                    "participant_ids": [],
                    "preconditions": ["route_open", "destination_available", "funds_available"],
                    "interrupt_policy": "continue_to_safe_endpoint",
                    "candidate_set_version": CANDIDATE_VERSION,
                }
            )
    location_type = observation["current_location"]["type"]
    activities = [
        activity
        for activity, rule in observation["activity_rules"].items()
        if location_type in rule["locations"]
        and (activity != "work_or_study" or observation["self"].get("occupation") == "worker")
    ]
    for activity in activities:
        rows.append(
            {
                "candidate_id": f"{activity}:{place}",
                "activity_code": activity,
                "location_id": place,
                "route_id": None,
                "duration_bounds_s": [60, 86400],
                "estimated_cost_minor": observation["activity_rules"][activity].get("cost_minor", 0),
                "participant_ids": [],
                "preconditions": ["role", "opening_window", "funds_available"],
                "interrupt_policy": "settle_elapsed_then_release",
                "candidate_set_version": CANDIDATE_VERSION,
            }
        )
    return rows
