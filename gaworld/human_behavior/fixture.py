"""Versioned synthetic adults, shared households and a small reachable graph."""

from __future__ import annotations

import random
from typing import Any

from .boundaries import initial_boundaries
from .contracts import digest, integer
from .parameters import ROUTINE
from .quality_gate import load_gate


def rng(seed: int, *keys: object) -> random.Random:
    return random.Random(int(digest([seed, *keys]), 16))


def build_fixture(agents: int, days: int, seed: int, *, disruption: bool = True) -> dict[str, dict]:
    integer(agents, "agents", 1)
    integer(days, "days", 1)
    integer(seed, "seed", None)
    gate = load_gate()
    state: dict[str, dict[str, Any]] = {
        "meta:quality_gate": {"definition": gate, "hash": digest(gate)},
        "meta:time": {"sim_time_s": 0},
        "meta:simulation": {
            "agents": agents,
            "days": days,
            "seed": seed,
            "horizon_s": days * 86400,
            "fixture_version": "hbe-synthetic-v1",
            "disruption": disruption,
        },
        "account:external": {"balance_minor": 10**12, "reserved_minor": 0, "credit_limit_minor": 0},
        "meta:rules": {
            "external_account_id": "external",
            "activities": {
                "sleep": {"locations": ["home"]},
                "personal_care": {"locations": ["home"]},
                "meal": {"locations": ["home", "work"], "cost_minor": 500},
                "work_or_study": {"locations": ["work"], "wage_per_hour_minor": 2000},
                "housework": {"locations": ["home"]},
                "care": {"locations": ["home"]},
                "shopping": {"locations": ["shop"], "cost_minor": 1000},
                "leisure": {"locations": ["home", "public"]},
                "social": {"locations": ["home", "public"]},
                "wait": {"locations": ["home", "work", "shop", "public"]},
            },
        },
    }
    for location in ("work", "shop", "public"):
        state[f"location:{location}"] = {
            "capacity": agents,
            "type": location,
            "occupants": [],
            "incoming": {},
        }
    for index in range(agents):
        agent_id = f"a{index:04}"
        home = f"home{index // 2}"
        account = f"household{index // 2}"
        state.setdefault(f"location:{home}", {"capacity": 2, "type": "home", "occupants": [], "incoming": {}})
        state[f"location:{home}"]["occupants"].append(agent_id)
        state.setdefault(
            f"account:{account}", {"balance_minor": 100000, "reserved_minor": 0, "credit_limit_minor": 0}
        )
        state[f"agent:{agent_id}"] = {
            "agent_id": agent_id,
            "source_agent_id": index + 1,
            "home_id": home,
            "work_id": "work",
            "household_id": account,
            "occupation": ("retired" if 30 + index % 40 >= 60 else "home") if index % 5 == 0 else "worker",
            "work_weekdays": list(
                ROUTINE["shift_weekdays"] if index and index % 17 == 0 else ROUTINE["work_weekdays"]
            ),
            "age_years": 30 + index % 40,
            "wake_s": ROUTINE["wake_min_s"]
            + rng(seed, agent_id, "wake").randrange(0, ROUTINE["wake_span_s"]),
            "care_obligation": index % 3 == 0,
            "location_id": home,
            "account_id": account,
            "active_action_id": None,
            "provenance": {"kind": "synthetic", "source_ref": "hbe-synthetic-v1"},
        }
        state[f"queue:decision:{agent_id}"] = {
            "time_s": 0,
            "microstep": 0,
            "phase": 2,
            "sequence": int(digest([seed, agent_id, "fairness"])[:12], 16),
            "kind": "decision",
            "agent_id": agent_id,
        }
        for destination in ("work", "shop", "public"):
            for suffix, duration, fare in (("main", 900, 200), ("alternative", 1800, 100)):
                edge_id = f"{home}-{destination}-{suffix}"
                state[f"edge:{edge_id}"] = {
                    "from_id": home,
                    "to_id": destination,
                    "duration_s": duration,
                    "fare_minor": fare,
                    "open": True,
                }
                state[f"edge:{edge_id}-back"] = {
                    "from_id": destination,
                    "to_id": home,
                    "duration_s": duration,
                    "fare_minor": fare,
                    "open": True,
                }
    if disruption:
        day = 0 if days <= 2 else 2
        for name, when, available in (("close", 27000, False), ("reopen", 36000, True)):
            state[f"queue:external:{name}"] = {
                "time_s": day * 86400 + when,
                "microstep": 0,
                "phase": 1,
                "sequence": 0,
                "kind": "external",
                "edge_id": "home0-work-main",
                "open": available,
            }
    state.update(initial_boundaries([f"a{index:04}" for index in range(agents)], days))
    from .population import attach_contracts

    attach_contracts(state)
    return state


def paired_base(state: dict[str, dict]) -> dict[str, dict]:
    """Only the declared closure events and intervention flag differ by arm."""
    base = {
        key: value
        for key, value in state.items()
        if key not in {"queue:external:close", "queue:external:reopen"}
    }
    base["meta:simulation"] = base["meta:simulation"] | {"disruption": False}
    return base
