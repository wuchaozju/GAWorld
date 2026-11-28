"""The record one simulation step produces.

``build_agent_step_payload`` used to live in ``gaworld/apps/visualizer.py``,
which is the *consumer* of this record: the frame writer that serialises it
for the replay page. But the format is the producer's — the simulation decides
what a step looks like — so ``gaworld/sim/_stages.py`` had to import the
renderer to write a step, and the HTTP layer ended up inside the simulation.

The record now belongs to the simulation that produces it. ``gaworld.apps.visualizer``
imports it from here and re-exports it, so every existing call path
(``gaworld.apps.visualizer.build_agent_step_payload``) keeps working.
"""

from __future__ import annotations

from typing import Any

__all__ = ["build_agent_step_payload"]


def build_agent_step_payload(
    agent: dict[str, Any],
    time_str: Any,
    location: Any,
    resolved_location: Any,
    target_location: Any,
    scheduled_activity: Any,
    activity: Any,
    action: Any,
    outcome: Any,
    perception: Any,
    plan: Any,
    reflection: Any,
    changed: bool = False,
    change_reason: str = "",
    travel: Any = None,
) -> dict[str, Any]:
    """One resident's step, flattened into a serialisable record."""
    state = {}
    for key, value in (agent.get("state", {}) or {}).items():
        if isinstance(value, (int, float)):
            state[key] = round(float(value), 4)
    payload = {
        "agent_id": int(agent.get("id", 0) or 0),
        "name": agent.get("name", str(agent.get("id", "agent"))),
        "avatar_path": str(agent.get("avatar_path", "") or ""),
        "time": str(time_str),
        "location": str(location or ""),
        "resolved_location": str(resolved_location or ""),
        "target_location": str(target_location or ""),
        "home": agent.get("locations", {}).get("home", ""),
        "workplace": agent.get("locations", {}).get("workplace", ""),
        "scheduled_activity": str(scheduled_activity or ""),
        "activity": str(activity or ""),
        "action": str(action or ""),
        "outcome": str(outcome or ""),
        "perception": str(perception or "").strip(),
        "plan": str(plan or "").strip(),
        "reflection": str(reflection or "").strip(),
        "changed": bool(changed),
        "change_reason": str(change_reason or "").strip(),
        "state": state,
        "travel": travel or {},
    }
    # The room the resident stands in (``local_physical.rooms``); the indoor
    # views seat them there instead of guessing from the activity.
    locations = agent.get("locations") or {}
    room = locations.get("room")
    if (
        isinstance(room, dict)
        and not locations.get("in_transit")
        and room.get("node") == locations.get("current")
    ):
        payload["room"] = {k: room.get(k) or "" for k in ("node", "unit", "arena", "object")}
    # The room inside their own home (``home`` plugin): which room they are
    # in and what they are doing there. The console's indoor mode draws the
    # resident's own flat from it.
    home_obs = agent.get("_home_observation") or {}
    if home_obs.get("is_at_home"):
        home_room = home_obs.get("current_room") or {}
        payload["home_room"] = {
            "key": home_room.get("key") or "",
            "name": home_room.get("name") or "",
            "activity": str(activity or scheduled_activity or ""),
        }
    # The household id (``family`` plugin): co-residents share one flat, so the
    # indoor view can show the family at home instead of the whole block.
    family = (agent.get("ext") or {}).get("family") or {}
    household_id = family.get("household_id") if isinstance(family, dict) else ""
    if household_id:
        payload["household"] = str(household_id)
    return payload
