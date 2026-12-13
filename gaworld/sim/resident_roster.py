"""Keep registration, active day lists and period reporting on their own clocks."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import timedelta
from typing import Any

from gaworld.population.lifecycle import PRESCHOOL_AGE
from gaworld.sim.longrun import Period, plan_horizon

CARE_ROUTINE = (
    ("00:00", "睡觉"),
    ("07:00", "家人照料"),
    ("12:00", "午睡"),
    ("15:00", "家人照料"),
    ("19:00", "睡觉"),
)


def settlement_steps(horizon: Iterable[Period], *, dynamic: bool) -> Iterator[tuple[Period, Period | None]]:
    """Settle changing populations daily, with at most one brief per requested period."""
    for period in horizon:
        if not dynamic or period.days == 1:
            yield period, period
            continue
        for day in range(period.start_day, period.end_day + 1):
            date = period.start_date and period.start_date + timedelta(days=day - period.start_day)
            yield Period("day", day, day, day, date, date), period if day == period.end_day else None


def reporting_steps(start, days, unit, start_date, *, calendar):
    """Resume the original report calendar at an interior day checkpoint."""
    last = start + days - 1
    if calendar is None or unit == "day":
        yield from settlement_steps(plan_horizon(start, days, unit, start_date=start_date), dynamic=False)
        return
    cursor = start
    while cursor <= last:
        if calendar.get("unit") != unit or not calendar["anchor"] <= cursor <= calendar["end"]:
            calendar.update(unit=unit, anchor=cursor, end=last)
        anchor, end = calendar["anchor"], calendar["end"]
        for period in plan_horizon(anchor, end - anchor + 1, unit, start_date=start_date):
            if period.end_day < cursor or period.start_day > last:
                continue
            for step, report in settlement_steps([period], dynamic=True):
                if cursor <= step.end_day <= last:
                    yield step, report
        cursor = end + 1


def resident_period(agent, report):
    """A newly independent child's first brief only covers time after home care."""
    birth = agent.get("resident_lifecycle", {}).get("birth_day")
    if birth is None:
        return report
    first = max(report.start_day, birth + PRESCHOOL_AGE * 365 + 1)
    if first <= report.start_day:
        return report
    date = report.start_date and report.start_date + timedelta(days=first - report.start_day)
    return replace(report, start_day=first, start_date=date)


def apply_development(bus, day, digest_agents, report, results, daily_logs):
    groups = {}
    for agent in digest_agents:
        days = resident_period(agent, report).days
        groups.setdefault(days, []).append(agent)
    for days, group in groups.items():
        bus.emit(
            "growth.step",
            day=day,
            period_days=days,
            agents=group,
            daily_logs=daily_logs,
            development_by_agent={
                a["id"]: (results.get(a["id"]) or {}).get("development") or [] for a in group
            },
        )


def _json_value(value: Any) -> Any:
    if isinstance(value, dict):
        if any(not isinstance(k, str) for k in value):
            return {"__gaworld_mapping__": [[k, _json_value(v)] for k, v in value.items()]}
        return {k: _json_value(v) for k, v in value.items()}
    if isinstance(value, set):
        return {"__gaworld_set__": sorted(value)}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if hasattr(value, "tolist"):
        return value.tolist()  # numeric scalar/array returned by the simulator
    return value


def _restore_value(value: Any) -> Any:
    if isinstance(value, dict):
        if value.keys() == {"__gaworld_mapping__"}:
            return {k: _restore_value(v) for k, v in value["__gaworld_mapping__"]}
        if value.keys() == {"__gaworld_set__"}:
            return set(value["__gaworld_set__"])
        return {k: _restore_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_restore_value(item) for item in value]
    return value


def roster_snapshot(registry, seed_ids, *, extension_state=None):
    snapshot = {"seed_ids": sorted(seed_ids), "residents": _json_value(list(registry.residents.values()))}
    if extension_state:
        for name in ("economy_module", "lifecycle_calendar"):
            if name in extension_state:
                snapshot[name] = _json_value(extension_state[name])
    return snapshot


def restore_run_state(extension_state, snapshot):
    for name in ("economy_module", "lifecycle_calendar"):
        if name in snapshot:
            extension_state[name] = _restore_value(snapshot[name])


def load_roster(snapshot, seed_ids):
    if snapshot is None or snapshot.get("seed_ids") != sorted(seed_ids):
        return None
    return _restore_value(snapshot["residents"])


def open_roster(ctx, agents, day, removed):
    """Refresh active views after each day; keep historical resident ids reserved."""
    registry = getattr(ctx, "resident_registry", None)
    if registry is not None:
        for aid in removed:
            resident = registry.residents.get(aid)
            if resident is not None:
                resident.setdefault("resident_lifecycle", {})["removed_day"] = day
        agents = registry.active(day)
    elif removed:
        agents[:] = [a for a in agents if int(a["id"]) not in removed]
    if registry is not None or removed:
        ctx.set_agents(agents)
        for agent in agents:
            if isinstance(agent.get("social_neighbors"), list):
                agent["social_neighbors"] = [n for n in agent["social_neighbors"] if int(n) not in removed]
    return agents, ctx.agents_by_id


def routine_stage(agent):
    """Invalidate a child's daily routine when entering education or adult life."""
    if "birth_day" not in agent.get("resident_lifecycle", {}):
        return None
    return (str(agent.get("job", "")), str(agent.get("employment", "")))


def initialize_schedule(agent, schedules, actions, *, stateful, generate_schedule, cache=None):
    """Use the seed-resident schedule pipeline for newly independent residents too."""
    from gaworld.memory.store import load_agent_actions, load_agent_schedule, save_agent_schedule
    from gaworld.population.lifecycle import needs_caregiver
    from gaworld.sim._action import (
        DeferredActions,
        build_action_space_for_agent,
        generate_actions,
        save_action_space,
        strip_fallback_only_activities,
    )
    from gaworld.sim._memory_recall import _ensure_behavioral_action_balance
    from gaworld.sim._schedule import ensure_sleep_in_schedule

    aid = agent["id"]
    if needs_caregiver(agent):
        schedules[aid] = list(CARE_ROUTINE)
        actions[aid] = {activity: [activity] for _, activity in CARE_ROUTINE}
        return

    # A child's saved schedule can belong to an earlier stage in the same run.
    use_cache = routine_stage(agent) is None
    cached = load_agent_schedule(aid) if use_cache else None
    if cached:
        schedules[aid] = ensure_sleep_in_schedule(agent, cached)
        if schedules[aid] != cached and stateful:
            save_agent_schedule(aid, schedules[aid])
    else:
        schedules[aid] = generate_schedule(agent)
        save_agent_schedule(aid, schedules[aid])
    if cache is not None and cache.candidates:
        actions[aid] = DeferredActions((name, []) for name in sorted({name for _, name in schedules[aid]}))
        return
    cached_actions = strip_fallback_only_activities(load_agent_actions(aid)) if use_cache else None
    if cached_actions:
        actions[aid] = {
            activity: _ensure_behavioral_action_balance(activity, acts)
            for activity, acts in cached_actions.items()
        }
    else:
        base_actions = generate_actions(agent, schedules[aid])
        actions[aid] = build_action_space_for_agent(agent, base_actions)
    save_action_space(aid, actions[aid])


def care_tick(sim, agent, schedule, time_str, day, daily_logs, history):
    """Receive life events and record care at home without using adult cognition."""
    from gaworld.sim._schedule import get_activity_for_time
    from gaworld.sim.step_record import build_agent_step_payload

    step = {}
    sim.bus.collect(
        "env.events.compose", agent=agent, day=day, time_str=time_str, step=step, daily_logs=daily_logs
    )
    if step.get("life_events"):
        sim.bus.emit("state.effects", agent=agent, day=day, time_str=time_str, step=step)
    activity = get_activity_for_time(schedule, time_str)
    home = agent.get("locations", {}).get("home", "")
    payload = build_agent_step_payload(
        agent, time_str, home, home, home, activity, activity, activity, "", "", "", ""
    )
    sim.recorder.record("agent.step", payload)
    agent.update(current_day=day, last_activity=activity, last_action=activity)
    for key, series in history.items():
        if key in agent["state"]:
            series.append(agent["state"][key])
    return payload
