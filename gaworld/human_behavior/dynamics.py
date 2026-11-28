"""Opt-in analytic synthetic needs; seconds at the boundary, hours in equations."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from .contracts import ACTIVITIES, HBEError, identifier, integer

VERSION = "hbe-dynamics-synthetic-v1"
VARIABLES = ("fatigue", "hunger", "stress", "valence", "arousal", "social_need")
PHYSIOLOGICAL = ("fatigue", "hunger")
MIN_SUSTAIN_S = 300
PARAMETERS: dict[str, dict[str, Any]] = {
    "fatigue": {"initial": 0.4, "baseline": 0.0, "k": 0.0, "awake_b": 0.035, "sleep_b": -0.09},
    "hunger": {"initial": 0.2, "baseline": 0.0, "k": 0.0, "awake_b": 0.04, "meal_b": -0.8},
    "stress": {
        "initial": 0.15,
        "baseline": 0.15,
        "k": 0.5,
        "awake_b": 0.0,
        "work_b": 0.05,
        "rejection_delta": 0.05,
        "late_delta": 0.05,
        "conflict_delta": 0.03,
        "observed_shock_delta": 0.04,
        "daily_ema_alpha": 0.1,
    },
    "valence": {"initial": 0.0, "baseline": 0.0, "k": 0.25, "awake_b": 0.0},
    "arousal": {"initial": 0.4, "baseline": 0.4, "k": 0.5, "awake_b": 0.0},
    "social_need": {"initial": 0.2, "baseline": 0.2, "k": 0.1, "awake_b": 0.01},
}
for _definition in PARAMETERS.values():
    _definition.update(
        unit="state: normalized scale; b: scale/hour; k: 1/hour",
        source=VERSION,
        kind="assumed",
        scope="adult synthetic engineering fixture; no empirical or personality causal calibration",
    )


def _finite(value: Any, name: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise HBEError("CONFIG_INVALID", f"{name}: finite number required")
    return float(value)


def energy(state: dict) -> float:
    return 1.0 - state["fatigue"]


def initial_state(agent_id: str, **values: float) -> dict:
    identifier(agent_id, "agent_id")
    if values.keys() - set(VARIABLES):
        raise HBEError("CONFIG_INVALID", "unknown dynamic state")
    state = {
        "agent_id": agent_id,
        "parameter_version": VERSION,
        "last_s": 0,
        **{name: float(definition["initial"]) for name, definition in PARAMETERS.items()},
        "urgent": [],
        "above_since_s": dict.fromkeys(PHYSIOLOGICAL),
        "last_switch_s": dict.fromkeys(PHYSIOLOGICAL, -MIN_SUSTAIN_S),
        "stress_area_h": 0.0,
        "day_elapsed_h": 0.0,
        "long_term_stress": 0.15,
        "closed_day": -1,
    }
    state.update(values)
    validate_state(state)
    return state


def validate_state(state: dict) -> None:
    allowed = set(initial_keys())
    if (
        not isinstance(state, dict)
        or not allowed <= state.keys()
        or state.keys() - allowed - {"version", "schema_version"}
    ):
        raise HBEError("CONFIG_INVALID", "physiology fields")
    identifier(state["agent_id"], "agent_id")
    if state["parameter_version"] != VERSION:
        raise HBEError("SCHEMA_UNSUPPORTED", "dynamics parameters")
    integer(state["last_s"], "last_s")
    integer(state["closed_day"], "closed_day", -1)
    for name in (*VARIABLES, "long_term_stress"):
        value = _finite(state[name], name)
        if not (-1 if name == "valence" else 0) <= value <= 1:
            raise HBEError("CONFIG_INVALID", f"{name}: outside scale")
    for name in ("stress_area_h", "day_elapsed_h"):
        if _finite(state[name], name) < 0:
            raise HBEError("CONFIG_INVALID", name)
    if (
        not isinstance(state["urgent"], list)
        or any(not isinstance(name, str) or name not in PHYSIOLOGICAL for name in state["urgent"])
        or len(state["urgent"]) != len(set(state["urgent"]))
        or set(state["urgent"]) - set(PHYSIOLOGICAL)
    ):
        raise HBEError("CONFIG_INVALID", "urgent needs")
    for field in ("above_since_s", "last_switch_s"):
        if not isinstance(state[field], dict) or set(state[field]) != set(PHYSIOLOGICAL):
            raise HBEError("CONFIG_INVALID", field)
        for value in state[field].values():
            if value is None and field == "above_since_s":
                continue
            integer(value, field, -MIN_SUSTAIN_S if field == "last_switch_s" else 0)
            if value > state["last_s"]:
                raise HBEError("TIME_INVALID", "future dynamics cursor")


def initial_keys() -> tuple[str, ...]:
    return (
        "agent_id",
        "parameter_version",
        "last_s",
        *VARIABLES,
        "urgent",
        "above_since_s",
        "last_switch_s",
        "stress_area_h",
        "day_elapsed_h",
        "long_term_stress",
        "closed_day",
    )


def coefficients(name: str, activity: str) -> tuple[float, float, float]:
    parameter = PARAMETERS[name]
    b = parameter["awake_b"]
    if name == "fatigue" and activity == "sleep":
        b = parameter["sleep_b"]
    elif name == "hunger" and activity == "meal":
        b = parameter["meal_b"]
    elif name == "stress" and activity == "work_or_study":
        b = parameter["work_b"]
    # A P1 social label is not evidence of qualified joint interaction.
    return float(b), float(parameter["k"]), float(parameter["baseline"])


def _evolve(x: float, hours: float, b: float, k: float, baseline: float) -> tuple[float, float]:
    if k == 0:
        return x + b * hours, x * hours + b * hours * hours / 2
    target = baseline + b / k
    decay = -math.expm1(-k * hours)
    return x + (target - x) * decay, target * hours + (x - target) * decay / k


def crossing_seconds(x: float, target: float, b: float, k: float, baseline: float) -> float | None:
    """Future analytic crossing, or None when the trajectory never reaches it."""
    if x == target:
        return 0.0
    if k == 0:
        return (target - x) / b * 3600 if b and (target - x) / b > 0 else None
    equilibrium = baseline + b / k
    if x == equilibrium:
        return None
    ratio = (target - equilibrium) / (x - equilibrium)
    return -math.log(ratio) / k * 3600 if 0 < ratio < 1 else None


def advance(
    state: dict,
    to_s: int,
    activity: str,
    *,
    shock: dict | None = None,
    completion: bool = False,
    enter: float = 0.85,
    exit_threshold: float = 0.65,
) -> dict:
    validate_state(state)
    integer(to_s, "to_s", state["last_s"])
    if (
        not isinstance(activity, str)
        or activity not in ACTIVITIES
        or not 0 <= _finite(exit_threshold, "exit_threshold") < _finite(enter, "enter") <= 1
    ):
        raise HBEError("CONFIG_INVALID", "dynamics activity or thresholds")
    seconds = to_s - state["last_s"]
    if seconds == 0 and not shock and not completion:
        return deepcopy(state)
    result = deepcopy(state)
    for name in VARIABLES:
        value, integral = _evolve(state[name], seconds / 3600, *coefficients(name, activity))
        result[name] = min(1.0, max(-1.0 if name == "valence" else 0.0, value))
        if name == "stress":
            result["stress_area_h"] += integral
    result["day_elapsed_h"] += seconds / 3600
    if completion and activity == "meal":
        result["hunger"] = max(0.0, result["hunger"] - 0.05)
    for name, value in (shock or {}).items():
        if name not in VARIABLES:
            raise HBEError("CONFIG_INVALID", "unknown shock field")
        result[name] = min(1.0, max(-1.0 if name == "valence" else 0.0, result[name] + _finite(value, name)))
    for name in PHYSIOLOGICAL:
        if result[name] < enter:
            result["above_since_s"][name] = None
        elif result["above_since_s"][name] is None:
            crossed = (
                0.0
                if state[name] >= enter
                else crossing_seconds(state[name], enter, *coefficients(name, activity))
            )
            result["above_since_s"][name] = (
                to_s if crossed is None or crossed > seconds else state["last_s"] + math.ceil(crossed - 1e-9)
            )
        since = result["above_since_s"][name]
        if name not in result["urgent"] and since is not None and to_s - since >= MIN_SUSTAIN_S:
            result["urgent"].append(name)
            result["last_switch_s"][name] = to_s
        elif (
            name in result["urgent"]
            and result[name] <= exit_threshold
            and to_s - result["last_switch_s"][name] >= MIN_SUSTAIN_S
        ):
            result["urgent"].remove(name)
            result["last_switch_s"][name] = to_s
    result["urgent"].sort()
    result["last_s"] = to_s
    validate_state(result)
    return result


def next_check(
    state: dict, activity: str, *, enter: float = 0.85, exit_threshold: float = 0.65
) -> int | None:
    times = []
    for name in PHYSIOLOGICAL:
        active = name in state["urgent"]
        target = exit_threshold if active else enter
        x = state[name]
        crossed = (
            0.0
            if (x <= target if active else x >= target)
            else crossing_seconds(x, target, *coefficients(name, activity))
        )
        if crossed is None:
            continue
        when = state["last_s"] + math.ceil(crossed - 1e-9)
        if active:
            when = max(when, state["last_switch_s"][name] + MIN_SUSTAIN_S)
        else:
            since = state["above_since_s"][name]
            when = (when if since is None else since) + MIN_SUSTAIN_S
        times.append(max(state["last_s"] + 1, when))
    return min(times) if times else None


def install(state: dict, config: dict) -> None:
    """Extend an isolated input, never the source population or old run."""
    state["meta:needs"] = {
        "parameter_version": VERSION,
        "parameters": deepcopy(PARAMETERS),
        "threshold_enter": config["needs"]["threshold_enter"],
        "threshold_exit": config["needs"]["threshold_exit"],
        "check_method": "analytic_threshold",
    }
    for key in list(state):
        if key.startswith("agent:"):
            agent_id = key[6:]
            state[f"physiology:{agent_id}"] = initial_state(agent_id)


def _thresholds(store: Any) -> dict:
    config = store.get("meta:needs")
    return {"enter": config["threshold_enter"], "exit_threshold": config["threshold_exit"]}


def _activity(store: Any, agent: dict, changes: dict | None = None) -> str:
    action_id = agent["active_action_id"]
    if not action_id:
        return "wait"
    key = f"action:{action_id}"
    action = (changes or {}).get(key) or store.get(key)
    return action["activity"]


def prepare_effects(executor: Any, changes: dict, payload: dict, event_type: str) -> tuple[dict, dict]:
    """Add dynamic deltas to the same transaction as the actual action effects."""
    store = executor.store
    now = executor.clock.sim_time_s
    actors = {
        value["agent_id"]
        for key, value in changes.items()
        if value is not None and key.startswith(("agent:", "action:"))
    }
    joint_seconds = (
        {
            value["actor"]: value["actual_s"]
            for key, value in changes.items()
            if key.startswith("memory:") and value and value.get("interpretation") == "shared_time"
        }
        if executor.p3
        else {}
    )
    actors.update(joint_seconds)
    if payload.get("agent_id"):
        actors.add(payload["agent_id"])
    if payload.get("intent"):
        actors.add(payload["intent"]["agent_id"])
    if event_type == "DayBoundary":
        actors.update(key[11:] for key in store.snapshot("physiology:"))
    changes = dict(changes)
    details = {}
    for agent_id in sorted(actors):
        state_key = f"physiology:{agent_id}"
        previous = store.get(state_key)
        agent = store.get(f"agent:{agent_id}")
        activity = _activity(store, agent)
        shock = None
        stress_rule = PARAMETERS["stress"]
        if event_type == "ActionRejected":
            shock = {"stress": stress_rule["rejection_delta"]}
        if event_type == "IntentProposed" and payload.get("routing"):
            features = payload["routing"]["features"]
            exposure_key = f"meta:stress_exposure:{agent_id}"
            exposure = (
                store.get(exposure_key)
                if store.contains(exposure_key)
                else {"late_day": -1, "conflict_day": -1}
            )
            day, second = divmod(now, 86400)
            from .parameters import ROUTINE

            intent = payload["intent"]
            late = (
                agent.get("occupation") == "worker"
                and intent["activity"] == "commute"
                and intent["location_id"] == agent.get("work_id")
                and ROUTINE["work_start_s"] < second < ROUTINE["work_end_s"]
            )
            delta = stress_rule["observed_shock_delta"] if features["novelty"] else 0.0
            if late and exposure["late_day"] != day:
                delta += stress_rule["late_delta"]
                exposure["late_day"] = day
            if features["goal_conflict"] >= 0.85 and exposure["conflict_day"] != day:
                delta += stress_rule["conflict_delta"]
                exposure["conflict_day"] = day
            if delta:
                shock = {"stress": delta, "valence": -delta, "arousal": delta}
                changes[exposure_key] = exposure
        if agent_id in joint_seconds:
            shock = (shock or {}) | {"social_need": -0.1 * joint_seconds[agent_id] / 3600}
        completed = event_type == "ActionCompleted" and agent["active_action_id"] == payload.get("action_id")
        current = advance(
            previous,
            now,
            activity,
            completion=completed,
            shock=shock,
            **_thresholds(store),
        )
        if event_type == "DayBoundary" and current["closed_day"] < payload["closed_day"]:
            elapsed = current["day_elapsed_h"]
            mean = current["stress_area_h"] / elapsed if elapsed else current["stress"]
            alpha = stress_rule["daily_ema_alpha"]
            current["long_term_stress"] = (1 - alpha) * current["long_term_stress"] + alpha * mean
            current.update(stress_area_h=0.0, day_elapsed_h=0.0, closed_day=payload["closed_day"])
        if current != previous:
            changes[state_key] = current
            details[agent_id] = {
                "from_s": previous["last_s"],
                "to_s": now,
                "activity": activity,
                "urgent": current["urgent"],
                "completion": completed,
                "shock": shock,
            }
        new_agent = changes.get(f"agent:{agent_id}") or agent
        due = next_check(current, _activity(store, new_agent, changes), **_thresholds(store))
        queue_key = f"queue:needs:{agent_id}"
        if due is not None and due < store.get("meta:simulation")["horizon_s"]:
            changes[queue_key] = {
                "kind": "needs_check",
                "time_s": due,
                "phase": 1,
                "microstep": 0,
                "sequence": int.from_bytes(agent_id.encode(), "big") % 2**48,
                "agent_id": agent_id,
            }
        elif store.contains(queue_key):
            changes[queue_key] = None
    if event_type == "DayBoundary":
        payload = payload | {"needs_status": "enabled"}
    return changes, payload | ({"dynamics": details, "dynamics_version": VERSION} if details else {})


def check_needs(executor: Any, event: dict) -> None:
    store = executor.store
    agent_id = event["agent_id"]
    agent = store.get(f"agent:{agent_id}")
    activity = _activity(store, agent)
    state = store.get(f"physiology:{agent_id}")
    current = advance(state, executor.clock.sim_time_s, activity, **_thresholds(store))
    unmet = [name for name in current["urgent"] if ("sleep" if name == "fatigue" else "meal") != activity]
    if unmet and agent["active_action_id"] and activity != "commute":
        executor.interrupt(agent["active_action_id"], "NEED")
    else:
        executor._commit(
            f"needs:{agent_id}:{event['time_s']}",
            "NeedsChecked",
            {},
            {"agent_id": agent_id, "unmet": unmet, "in_transit": activity == "commute"},
        )
