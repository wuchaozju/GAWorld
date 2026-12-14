"""Where a resident lives, works and currently is.

Home / workplace inference via category-based spatial matching, commute memory,
transit progress, and the ``move_agent`` dispatcher. Everything here reads the
city map and uses the resident's own clock and location state.

Moved out of ``gaworld/sim/_location.py``: it is geography, it only ever
imported ``gaworld.world.city_map``, and ``gaworld/family`` needed
``_infer_workplace`` without importing a sim private module. The sim module of
that name is now a re-export shim.

Intentionally still elsewhere:

* ``init_agent_locations`` / ``persist_agent_locations_if_changed`` — they
  depend on ``STATEFUL`` and ``memory_store`` persistence.
* ``resolve_location`` — 180+ line dispatcher with many module-level config
  constants; needs its own dedicated extraction phase.
* ``_timeline_step_minutes`` — reads the module-level ``TIME_STEP_MINUTES``
  fallback; will move when the runtime context object is introduced.
"""

from __future__ import annotations

import random
from typing import Any

from gaworld.behavior.activities import is_sleep_activity
from gaworld.core.clock import minutes_to_time_str as _minutes_to_time_str
from gaworld.core.clock import time_str_to_minutes as _time_str_to_minutes
from gaworld.settings import CONFIG
from gaworld.world.away import is_away
from gaworld.world.city_map import (
    all_locations as city_all_locations,
)
from gaworld.world.city_map import (
    job_to_workplace_categories,
    map_center_name,
    node_by_name,
    resolve_best_location,
)
from gaworld.world.city_map import (
    travel_plan as build_travel_plan,
)
from gaworld.world.mobility import MODE_LABELS

# Home / workplace assignment. "nearest" is the original behaviour, kept so a
# run can be compared against one made before this existed.
# 0 = no cap: consider every node of the right category inside the search
# radius. A fixed top-k cuts the pool at whatever distance the k-th nearest
# node happens to sit — measured on the default map, 8 of 20 residential
# blocks were never candidates because the cut landed at 3.06 km on a map
# 19 km across. The radius and the gravity weight are the real limits.
_NO_CAP = 10**6
_DEFAULT_LOCATION_ASSIGNMENT = {
    "mode": "gravity",
    "workplace_candidates": 0,
    "home_candidates": 0,
    # Workplaces decay with distance *from home* — that is the real force
    # shortening commutes. Homes decay with distance from the city centre,
    # which is a much weaker preference and is not the same statement, so it
    # gets its own, gentler exponent. Sharing one value made two of twenty-one
    # residential blocks house 44% of the town purely because they sit 250m
    # from the centre.
    "distance_decay": 1.5,
    "home_distance_decay": 0.5,
}


def _candidate_cap(value: Any) -> int:
    try:
        cap = int(value)
    except (TypeError, ValueError):
        return _NO_CAP
    return cap if cap > 0 else _NO_CAP


def _assignment_cfg() -> dict[str, Any]:
    cfg = CONFIG.get("location_assignment", {})
    merged = dict(_DEFAULT_LOCATION_ASSIGNMENT)
    if isinstance(cfg, dict):
        merged.update({k: v for k, v in cfg.items() if k in merged})
    return merged


def _gravity_pick(city_map: Any, candidates: list, decay: float, rng=None) -> str:
    """Pick one candidate with probability proportional to size / distance^decay.

    Taking the *nearest* match instead sends everyone whose job maps to the
    same category into the same building. On the default map that put 56% of
    commuters at one node and left 89% of the road network carrying no
    traffic at all, which makes any spatial quantity measured on it
    meaningless. Weighting by a node's capacity is the standard gravity form:
    large employers draw more people, distant ones draw fewer.
    """
    weights = []
    for node_id, distance in candidates:
        node = node_by_name(city_map, node_id)
        size = float(node.get("capacity", 1) or 1) if node else 1.0
        span = (1.0 + max(0.0, float(distance))) ** max(0.0, float(decay))
        weights.append(max(1e-6, size / span))
    picker = rng or random
    threshold = picker.random() * sum(weights)
    cumulative = 0.0
    for (node_id, _distance), weight in zip(candidates, weights, strict=False):
        cumulative += weight
        if cumulative >= threshold:
            return node_id
    return candidates[-1][0]


# ---------------------------------------------------------------------------
# Location lookup primitives.
# ---------------------------------------------------------------------------


def _pick_first_available(candidates: list[str], location_set: set[str]) -> str | None:
    for c in candidates:
        if c in location_set:
            return c
    return None


def _central_origin(city_map: Any, preferred: str = "Central Block") -> str:
    """A valid central origin node for spatial inference.

    Prefers the virtual map's ``Central Block``; on a real map (where that name
    is absent) falls back to the node nearest the geometric centre so home/work
    inference stays anchored instead of degenerating to a random node."""
    if node_by_name(city_map, preferred) is not None:
        return preferred
    return map_center_name(city_map) or preferred


def _infer_workplace(agent: dict[str, Any], city_map: Any, home_node: str | None = None) -> str:
    """Infer the agent's workplace using category-based spatial matching.

    Uses the agent's job profile to determine workplace categories, then
    finds the nearest matching node from the city map.  Falls back to the
    legacy hardcoded lookup when the map-based search yields nothing.
    """
    location_set = set(city_all_locations(city_map))
    job_str = agent.get("job", "")
    categories = job_to_workplace_categories(job_str)

    # Also check profile blob for Chinese keywords → categories
    profile_blob = " ".join(
        [
            job_str,
            agent.get("personality", ""),
            agent.get("daily_life", ""),
            agent.get("values", ""),
        ]
    )
    if any(k in profile_blob for k in ["学生", "硕士", "博士", "学校", "上课", "老师", "教师", "教育"]):
        categories = list(dict.fromkeys(["education", *categories]))
    if any(k in profile_blob for k in ["医院", "医生", "护士", "医疗", "诊所"]):
        categories = list(dict.fromkeys(["medical", *categories]))
    if any(k in profile_blob for k in ["警察", "公安", "消防"]):
        categories = list(dict.fromkeys(["government", *categories]))

    if not categories:
        categories = ["commerce", "industry"]

    # Search from home or a central location
    origin = home_node or _central_origin(city_map)
    cfg = _assignment_cfg()
    candidates = resolve_best_location(
        city_map,
        origin,
        categories,
        top_k=_candidate_cap(cfg["workplace_candidates"]),
        max_radius_km=20.0,
    )
    if candidates:
        # Prefer candidates that really exist in the location set, but a slug
        # mismatch must not empty the pool.
        known = [pair for pair in candidates if pair[0] in location_set]
        pool = known or candidates
        if str(cfg["mode"]) == "gravity":
            return _gravity_pick(city_map, pool, cfg["distance_decay"])
        return pool[0][0]

    # Fallback: legacy hardcoded names
    return _pick_first_available(
        ["C-01 (Village Center)", "Riverside Night Market", "Market St"],
        location_set,
    )


def _infer_home(agent: dict[str, Any], city_map: Any) -> str:
    """Infer the agent's home using category-based spatial matching.

    Picks a residential node, preferring those near the city centre.
    Falls back to legacy hardcoded names then random selection.
    """
    location_set = set(city_all_locations(city_map))
    cfg = _assignment_cfg()
    residential = resolve_best_location(
        city_map,
        _central_origin(city_map),
        ["residential"],
        top_k=_candidate_cap(cfg["home_candidates"]),
        max_radius_km=30.0,
    )
    if residential:
        known = [pair for pair in residential if pair[0] in location_set]
        pool = known or residential
        if str(cfg["mode"]) == "gravity":
            # Same reasoning as the workplace side: a flat choice over the five
            # most central blocks packs the whole town into five addresses.
            return _gravity_pick(city_map, pool, cfg["home_distance_decay"])
        node_id, _ = random.choice(pool[: min(5, len(pool))])
        return node_id

    # Fallback
    candidates = ["Central Block", "North Block", "South Block"]
    home = _pick_first_available(candidates, location_set)
    if home:
        return home
    return random.choice(list(location_set)) if location_set else "Home"


# ---------------------------------------------------------------------------
# Agent location initialisation (in-memory; persistence stays in caller).
# ---------------------------------------------------------------------------


def assign_agent_locations(agent: dict[str, Any], city_map: Any) -> dict[str, Any]:
    home = _infer_home(agent, city_map)
    workplace = _infer_workplace(agent, city_map, home_node=home) or home
    return {
        "home": home,
        "workplace": workplace,
        "current": home,
        "destination": home,
        "in_transit": False,
        "transport_mode": "",
        "travel_minutes": 0,
        "travel_progress": 1.0,
        "travel_route": [home],
        "travel_congestion": 1.0,
        "travel_cost": 0.0,
        "rush_hour": False,
        "arrival_time": "",
        # Commute memory: tracks frequent places and preferred transport modes
        "frequent_places": {},  # {location_id: visit_count}
        "preferred_modes": {},  # {mode: use_count}
        "commute_route": {  # primary commute (home <-> work)
            "mode": "",
            "distance_km": 0.0,
            "avg_minutes": 0,
            "trip_count": 0,
        },
        "daily_travel_cost": 0.0,  # accumulated cost for the current day
    }


# ---------------------------------------------------------------------------
# Commute memory bookkeeping.
# ---------------------------------------------------------------------------


def _update_commute_memory(
    agent: dict[str, Any], destination: str, mode: str, travel_cost: float, *, origin: str | None = None
) -> None:
    """Update the agent's commute memory after a completed trip."""
    locs = agent.get("locations", {})

    # Update frequent places
    freq = locs.setdefault("frequent_places", {})
    freq[destination] = freq.get(destination, 0) + 1

    # Update preferred modes
    modes = locs.setdefault("preferred_modes", {})
    if mode:
        modes[mode] = modes.get(mode, 0) + 1

    # Update daily travel cost
    locs["daily_travel_cost"] = locs.get("daily_travel_cost", 0.0) + travel_cost

    # Update commute route stats if this is a home<->work trip
    home = locs.get("home", "")
    work = locs.get("workplace", "")
    current = origin if origin is not None else locs.get("current", "")
    is_commute = (current == home and destination == work) or (current == work and destination == home)
    if is_commute and mode:
        cr = locs.setdefault("commute_route", {})
        prev_count = cr.get("trip_count", 0)
        prev_avg = cr.get("avg_minutes", 0)
        new_mins = locs.get("travel_minutes", 0)
        cr["mode"] = mode
        cr["distance_km"] = locs.get("travel_distance_km", 0.0)
        cr["avg_minutes"] = round((prev_avg * prev_count + new_mins) / (prev_count + 1), 1)
        cr["trip_count"] = prev_count + 1


# ---------------------------------------------------------------------------
# Activity continuity and transit progress.
# ---------------------------------------------------------------------------


# These are self-contained interruptions from the behaviour and cognition
# engines. Match the *whole* label so "回复消息后去买菜" is still an outing.
COMMUTE_TO_WORK = frozenset({"通勤上班", "上班通勤"})
COMMUTE_TO_HOME = frozenset({"下班通勤", "通勤回家"})
COMMUTE_ACTIVITIES = COMMUTE_TO_WORK | COMMUTE_TO_HOME | {"通勤"}

_IN_PLACE = frozenset(
    {
        "回复消息",
        "处理待办",
        "整理待办",
        "反复确认计划",
        "休息片刻",
        "小憩片刻",
        "午休",
        "午睡",
        "刷手机",
        "查看新闻",
        "查看突发新闻",
        "关注本地动态",
        "刷一下热搜",
        "就地避险",
        "发消息聊天",
        "发消息给朋友",
        "打电话给家人",
        "刷社交媒体",
        "听音乐",
        "坐下来发呆",
        "深呼吸放松",
        "来回踱步",
    }
)


def activity_destination(agent: dict[str, Any], activity: str, time_str: str, day: int) -> str | None:
    """An anchored destination before location filters and validation, or None to draw a new one."""
    if is_away(agent):
        return ""
    locs = agent.get("locations") or {}
    text = activity.strip()
    continuing = (
        text
        and locs.get("destination_activity") == text
        and (locs.get("in_transit") or locs.get("destination_day") == day)
    )
    if continuing or text in _IN_PLACE or still_in_transit(agent, time_str, day):
        # An unfinished trip's "current" is still the origin. On arrival an
        # interruption there must not send the resident straight back.
        return locs.get("destination") if locs.get("in_transit") else locs.get("current")
    if text == "通勤":
        return locs.get("home") if locs.get("current") == locs.get("workplace") else locs.get("workplace")
    if (
        text in COMMUTE_TO_HOME
        or text in {"回家", "下班回家", "返家"}
        or text.startswith(("居家", "宅家", "留家", "回家休息", "起床洗漱"))
        or (text.startswith("在家") and not text.startswith(("在家附近", "在家门口", "在家乡")))
    ):
        return locs.get("home")
    if (
        text in COMMUTE_TO_WORK
        or text in {"工作", "上午工作", "下午工作", "上班", "到岗", "返岗"}
        or text.startswith(("开门营业", "继续看店", "在店里", "留店", "在办公室", "在单位"))
    ):
        return locs.get("workplace")
    if is_sleep_activity(text) and "午睡" not in text and not text.startswith("在"):
        return locs.get("home")
    return None


def describe_transit(movement: dict[str, Any]) -> tuple[str, str]:
    """Describe what the resident is doing now and how much of this trip remains."""
    travel = movement["travel"]
    mode = travel.get("mode")
    verb = MODE_LABELS.get(mode, "")
    if mode in {"bike", "e-bike"}:
        verb = f"骑{verb}"
    elif mode in {"bus", "metro"}:
        verb = f"乘{verb}"
    target = movement["target_location"]
    minutes = travel.get("minutes", 0)
    if travel["status"] == "arrived" or movement.get("just_arrived"):
        action = f"{verb}抵达{target}"
        return action, f"{action}，用时 {minutes} 分钟"
    if travel["status"] == "in_transit":
        remaining = max(1, round(minutes * (1 - travel["progress"])))
        action = f"继续{verb}前往{target}"
        return action, f"{action}，预计还需 {remaining} 分钟"
    action = f"{verb}前往{target}"
    return action, (
        f"从【{movement['resolved_location']}】出发，{action}，"
        f"全程约 {travel.get('distance_km', 0.0):.1f} 公里，预计 {minutes} 分钟"
    )


def _transit_fraction(locations: dict[str, Any], current_minutes: int, day: int | None) -> float:
    """Fraction of a trip already travelled, including checkpoints from before day tracking."""
    arrival_minutes = _time_str_to_minutes(locations.get("arrival_time", ""))
    if arrival_minutes is None:
        return 1.0
    travel_minutes = max(1, int(locations.get("travel_minutes", 1) or 1))
    start_minutes = _time_str_to_minutes(locations.get("depart_time", ""))
    if start_minutes is None:
        start_minutes = current_minutes

    elapsed = current_minutes - start_minutes
    departure_day = locations.get("destination_day")
    if departure_day is None and locations.get("street_path"):
        departure_day = locations.get("street_departure_day")  # legacy street checkpoint
    if day is not None and departure_day is not None and day >= departure_day:
        elapsed += (day - departure_day) * 24 * 60
    else:
        if current_minutes == arrival_minutes:
            return 1.0
        if elapsed < 0:
            elapsed += 24 * 60
    return max(0.0, min(1.0, elapsed / travel_minutes))


def still_in_transit(agent: dict[str, Any], time_str: str, day: int | None = None) -> bool:
    """Check a pending trip before decisions, without settling or charging for it."""
    locations = agent.get("locations") or {}
    if not locations.get("in_transit") or is_away(agent):
        return False
    return _transit_fraction(locations, _time_str_to_minutes(time_str) or 0, day) < 1.0


def _update_transit_progress(agent: dict[str, Any], current_minutes: int, day: int | None = None) -> bool:
    locations = agent.get("locations", {})
    if not locations.get("in_transit"):
        return False
    locations["travel_progress"] = _transit_fraction(locations, current_minutes, day)
    if locations["travel_progress"] < 1.0:
        return False
    locations["in_transit"] = False
    dest = locations.get("destination", locations.get("current", ""))
    _update_commute_memory(
        agent,
        dest,
        locations.get("transport_mode", ""),
        float(locations.get("travel_cost", 0.0) or 0.0),
    )
    locations["current"] = dest
    return True


# ---------------------------------------------------------------------------
# Main movement dispatcher.
# ---------------------------------------------------------------------------


def move_agent(
    agent: dict[str, Any],
    desired_location: str,
    activity: str,
    time_str: str,
    step_minutes: int,
    city_map: Any,
    *,
    day: int | None = None,
) -> dict[str, Any]:
    locations = agent.setdefault("locations", {})
    current_minutes = _time_str_to_minutes(time_str)
    if current_minutes is None:
        current_minutes = 0
    if is_away(agent):
        # A trip or a real device fix supersedes an outstanding local route.
        desired_location = ""
        locations["in_transit"] = False
        locations.pop("destination_activity", None)
    if (
        city_map
        and city_map.get("street_graph_path")
        and locations.get("in_transit")
        and not locations.get("street_path")
    ):
        # A checkpoint made with abstract routing has no street geometry.
        # Replan its outstanding trip from its last resolved place.
        if desired_location:
            desired_location = locations.get("destination") or desired_location
        locations["in_transit"] = False
    if not locations.get("in_transit"):
        locations.pop("street_path", None)
    just_arrived = _update_transit_progress(agent, current_minutes, day)
    street_path = locations.get("street_path")
    if locations.get("in_transit"):
        return {
            "display_location": f"Transit to {locations.get('destination', '')}",
            "resolved_location": locations.get("current", locations.get("home", "Home")),
            "target_location": locations.get(
                "destination", locations.get("current", locations.get("home", "Home"))
            ),
            "travel": {
                "mode": locations.get("transport_mode", ""),
                "distance_km": float(locations.get("travel_distance_km", 0.0) or 0.0),
                "minutes": int(locations.get("travel_minutes", 0) or 0),
                "progress": float(locations.get("travel_progress", 0.0) or 0.0),
                "route": locations.get("travel_route", []),
                "congestion": float(locations.get("travel_congestion", 1.0) or 1.0),
                **({"street_path": street_path} if street_path else {}),
                "status": "in_transit",
            },
            "just_arrived": False,
        }

    origin = locations.get("current", locations.get("home", "Home"))
    target = desired_location or origin
    if target == origin:
        if desired_location and activity.strip() not in _IN_PLACE:
            locations["destination_activity"] = activity.strip()
            locations["destination_day"] = day
        locations["destination"] = target
        locations["travel_progress"] = 1.0
        # The trip was counted on departure. Keep the completed leg in its
        # arrival frame for travel-time accounting and street replay.
        if not just_arrived:
            locations["transport_mode"] = ""
            locations["travel_minutes"] = 0
            locations["travel_distance_km"] = 0.0
            locations["travel_route"] = [origin]
            locations["arrival_time"] = time_str
            locations["depart_time"] = time_str
        return {
            "display_location": origin,
            "resolved_location": origin,
            "target_location": target,
            "travel": {
                "mode": locations.get("transport_mode", ""),
                "distance_km": locations.get("travel_distance_km", 0.0),
                "minutes": locations.get("travel_minutes", 0),
                "progress": 1.0,
                "route": locations.get("travel_route", [origin]),
                "congestion": locations.get("travel_congestion", 1.0) if just_arrived else 1.0,
                **({"street_path": locations.pop("street_path")} if street_path else {}),
                "status": "stationary",
            },
            "just_arrived": just_arrived,
        }

    completed = {}
    if just_arrived and street_path:
        completed["completed_street_path"] = locations.pop("street_path")

    # Pass time_str for rush-hour detection; weather from environment if available
    _weather = agent.get("_env_weather")
    deviation, trip_rng = 0.0, None
    if agent.get("default_transport"):
        # Keyed on the resident's own trip count, so whether this trip breaks
        # the habit does not depend on the order agents are stepped in.
        trip_no = int(locations.get("trips_taken", 0) or 0) + 1
        locations["trips_taken"] = trip_no
        habit_cfg = CONFIG.get("transport_habit", {}) or {}
        deviation = float(habit_cfg.get("deviation_probability", 0.0) or 0.0)
        trip_rng = random.Random(f"trip:{CONFIG.get('random_seed')}:{agent.get('id')}:{trip_no}")
    travel = build_travel_plan(
        agent,
        city_map,
        origin,
        target,
        activity=activity,
        time_str=time_str,
        weather=_weather,
        deviation=deviation,
        rng=trip_rng,
    )
    if travel.get("status") == "unreachable":
        travel.update(completed)
        return {
            "display_location": origin,
            "resolved_location": origin,
            "target_location": target,
            "travel": travel,
            "just_arrived": False,
        }
    street_path = travel.get("street_path")
    if street_path:
        locations["street_path"] = street_path
    travel_minutes = max(1, int(travel.get("travel_minutes", 1) or 1))
    arrival_minutes = (current_minutes + travel_minutes) % (24 * 60)
    arrival_time = _minutes_to_time_str(arrival_minutes)
    travel_cost = float(travel.get("travel_cost", 0.0) or 0.0)
    is_rush = travel.get("rush_hour", False)
    locations["destination"] = target
    locations["destination_activity"] = activity.strip()
    locations["destination_day"] = day
    locations["transport_mode"] = travel.get("mode", "")
    locations["travel_minutes"] = travel_minutes
    locations["travel_distance_km"] = float(travel.get("distance_km", 0.0) or 0.0)
    locations["travel_cost"] = travel_cost
    locations["rush_hour"] = is_rush
    locations["travel_route"] = travel.get("route", [origin, target])
    locations["travel_congestion"] = float(travel.get("congestion", 1.0) or 1.0)
    locations["depart_time"] = time_str
    locations["arrival_time"] = arrival_time

    if not street_path and travel_minutes <= max(1, int(step_minutes or 1)):
        locations["current"] = target
        locations["in_transit"] = False
        locations["travel_progress"] = 1.0
        _update_commute_memory(agent, target, travel.get("mode", ""), travel_cost, origin=origin)
        return {
            "display_location": target,
            "resolved_location": target,
            "target_location": target,
            "travel": {
                "mode": travel.get("mode", ""),
                "mode_reason": travel.get("mode_reason", "model"),
                "distance_km": float(travel.get("distance_km", 0.0) or 0.0),
                "minutes": travel_minutes,
                "free_flow_minutes": travel.get("free_flow_minutes"),
                "progress": 1.0,
                "route": travel.get("route", [origin, target]),
                "cost": travel_cost,
                "rush_hour": is_rush,
                "congestion": float(travel.get("congestion", 1.0) or 1.0),
                "status": "arrived",
            },
            "just_arrived": True,
        }

    locations["in_transit"] = True
    # The next tick can be irregular. Its elapsed time is not part of this frame.
    locations["travel_progress"] = 0.0
    return {
        "display_location": f"Transit to {target}",
        "resolved_location": origin,
        "target_location": target,
        "travel": {
            "mode": travel.get("mode", ""),
            "mode_reason": travel.get("mode_reason", "model"),
            "distance_km": float(travel.get("distance_km", 0.0) or 0.0),
            "minutes": travel_minutes,
            "free_flow_minutes": travel.get("free_flow_minutes"),
            "progress": float(locations["travel_progress"]),
            "route": travel.get("route", [origin, target]),
            "cost": travel_cost,
            "rush_hour": is_rush,
            "congestion": float(travel.get("congestion", 1.0) or 1.0),
            **completed,
            **({"street_path": street_path} if street_path else {}),
            "status": "departed",
        },
        "just_arrived": False,
    }


#: Public spellings for the two inferences other packages call. The private
#: names stay: they are what the tests and ``assign_agent_locations`` use, and
#: renaming them buys nothing but churn.
infer_home = _infer_home
infer_workplace = _infer_workplace


__all__ = [
    "_infer_home",
    "_infer_workplace",
    "_pick_first_available",
    "_update_commute_memory",
    "_update_transit_progress",
    "activity_destination",
    "assign_agent_locations",
    "describe_transit",
    "infer_home",
    "infer_workplace",
    "move_agent",
    "still_in_transit",
]
