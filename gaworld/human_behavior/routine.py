"""Synthetic conditional routines; all choices remain executable intentions."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from .contracts import ActionIntent, HBEError
from .fixture import rng
from .parameters import ROUTINE, sample_duration


def propose(observation: Mapping[str, Any], seed: int) -> ActionIntent:
    now = observation["sim_time_s"]
    agent_id = observation["agent_id"]
    day, time = divmod(now, 86400)
    agent = observation["self"]
    place = agent["location_id"]
    home = agent["home_id"]
    wake = agent["wake_s"]
    weekday = (datetime(2026, 11, 16) + timedelta(days=day)).weekday()
    workday = agent["occupation"] == "worker" and weekday in agent.get(
        "work_weekdays", ROUTINE["work_weekdays"]
    )
    desired = home
    activity, duration = "leisure", 1800
    if time < wake:
        activity, duration = "sleep", wake - time
    elif time < wake + ROUTINE["personal_care_s"]:
        activity, duration = "personal_care", wake + ROUTINE["personal_care_s"] - time
    elif time < wake + ROUTINE["personal_care_s"] + ROUTINE["breakfast_s"]:
        activity, duration = "meal", wake + ROUTINE["personal_care_s"] + ROUTINE["breakfast_s"] - time
    elif time >= ROUTINE["sleep_start_s"]:
        activity, duration = "sleep", 86400 - time + wake
    elif ROUTINE["lunch_start_s"] <= time < ROUTINE["lunch_end_s"]:
        desired = "work" if workday and place == "work" else home
        activity, duration = "meal", ROUTINE["lunch_end_s"] - time
    elif ROUTINE["dinner_start_s"] <= time < ROUTINE["dinner_end_s"]:
        activity, duration = "meal", ROUTINE["dinner_end_s"] - time
    elif workday and ROUTINE["work_start_s"] <= time < ROUTINE["work_end_s"]:
        desired = "work"
        activity = "work_or_study"
        duration = (
            ROUTINE["lunch_start_s"] if time < ROUTINE["lunch_start_s"] else ROUTINE["work_end_s"]
        ) - time
    elif agent["care_obligation"] and ROUTINE["care_start_s"] <= time < ROUTINE["dinner_start_s"]:
        activity, duration = "care", ROUTINE["dinner_start_s"] - time
    else:
        activity = rng(seed, agent_id, "activity", now).choice(ROUTINE["flexible_activities"])
        duration = sample_duration(seed, agent_id, now)[0]
        boundaries = [
            wake,
            wake + ROUTINE["personal_care_s"],
            wake + ROUTINE["personal_care_s"] + ROUTINE["breakfast_s"],
            ROUTINE["work_start_s"],
            ROUTINE["lunch_start_s"],
            ROUTINE["lunch_end_s"],
            ROUTINE["work_end_s"],
            ROUTINE["care_start_s"],
            ROUTINE["dinner_start_s"],
            ROUTINE["dinner_end_s"],
            ROUTINE["sleep_start_s"],
            86400,
        ]
        duration = min(duration, min(b - time for b in boundaries if b > time))
    intent_id = f"{agent_id}-{now}"
    if place != desired:
        edges = [
            (key.removeprefix("edge:"), edge)
            for key, edge in observation["routes"].items()
            if edge["from_id"] == place and edge["to_id"] == desired and edge["open"]
        ]
        learned = observation.get("learned_scores", {})
        edges.sort(
            key=lambda item: (
                item[1]["duration_s"] - 120 * learned.get("route:" + item[0], 0),
                item[1]["fare_minor"],
                item[0],
            )
        )
        if not edges:
            raise HBEError("NO_FEASIBLE_ACTION", agent_id)
        route_id, edge = edges[0]
        return ActionIntent(
            intent_id,
            agent_id,
            "commute",
            desired,
            edge["duration_s"],
            cost_minor=edge["fare_minor"],
            route_id=route_id,
            decision_mode="heuristic",
            reason_code="ADAPTATION" if "alternative" in route_id else "ROLE",
        )
    return ActionIntent(
        intent_id, agent_id, activity, place, max(1, duration), cost_minor=500 if activity == "meal" else 0
    )
