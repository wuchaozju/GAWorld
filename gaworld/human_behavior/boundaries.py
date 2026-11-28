"""Durable local-midnight settlement and disabled-module budget boundaries."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .execution import WorldExecutor

from .contracts import HBEError


def initial_boundaries(agents: list[str], days: int) -> dict[str, dict]:
    state: dict[str, dict] = {
        "meta:projection": {"last_closed_day": -1, "source_commit_index": 0},
    }
    for agent_id in agents:
        state[f"meta:usage:{agent_id}"] = {
            "day_index": 0,
            "decisions": 0,
            "model_requests": 0,
            "invitations": 0,
        }
    for day in range(1, days + 1):
        now = day * 86400
        for index, agent_id in enumerate(agents):
            state[f"queue:day-settle:{day}:{agent_id}"] = {
                "time_s": now,
                "microstep": 0,
                "phase": 0,
                "sequence": 2**52 + index,
                "kind": "day_settle",
                "agent_id": agent_id,
            }
        state[f"queue:day-boundary:{day}"] = {
            "time_s": now,
            "microstep": 0,
            "phase": 0,
            "sequence": 2**53,
            "kind": "day_boundary",
            "day_index": day,
        }
    return state


def settle_day(executor: WorldExecutor, event: dict) -> None:
    agent = executor.store.get(f"agent:{event['agent_id']}")
    receipt = executor.settle(agent["active_action_id"]) if agent["active_action_id"] else None
    if receipt is None:
        executor._commit(
            f"day-settle:{event['time_s']}:{event['agent_id']}",
            "DaySettlement",
            {},
            {"agent_id": event["agent_id"]},
        )


def close_day(executor: WorldExecutor, event: dict) -> None:
    store = executor.store
    day = event["day_index"]
    changes: dict[str, dict | None] = {}
    counters = {}
    for key, value in store.snapshot("meta:usage:").items():
        if value["day_index"] != day - 1:
            raise HBEError("EVENT_ORDER_INVALID", "day budget reset is out of order")
        counters[key.removeprefix("meta:usage:")] = value
        changes[key] = {"day_index": day, "decisions": 0, "model_requests": 0, "invitations": 0}
    changes[f"queue:day-projection:{day}"] = {
        "time_s": event["time_s"],
        "microstep": 0,
        "phase": 4,
        "sequence": 0,
        "kind": "day_projection",
        "day_index": day - 1,
    }
    executor._commit(
        f"day-boundary:{day}",
        "DayBoundary",
        changes,
        {
            "closed_day": day - 1,
            "usage": counters,
            "learning_status": "disabled",
            "needs_status": "disabled",
        },
    )


def project_day(executor: WorldExecutor, event: dict) -> None:
    store = executor.store
    day = event["day_index"]
    previous = store.get("meta:projection")
    if previous["last_closed_day"] != day - 1:
        raise HBEError("EVENT_ORDER_INVALID", "daily projection cursor is out of order")
    boundary = store.receipt(f"day-boundary:{day + 1}")
    if boundary is None:
        raise HBEError("REFERENCE_MISSING", "day boundary receipt")
    executor._commit(
        f"day-projection:{day}",
        "DailyProjection",
        {
            "meta:projection": {"last_closed_day": day, "source_commit_index": boundary["commit_index"]},
        },
        {
            "closed_day": day,
            "source_event_id": boundary["event_id"],
            "usage": boundary["payload"]["usage"],
            "learning_status": boundary["payload"]["learning_status"],
        },
    )
