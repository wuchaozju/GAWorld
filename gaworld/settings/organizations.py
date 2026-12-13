"""Opt-in persistent community organizations and employer accounts."""

from __future__ import annotations

from typing import Any


def organizations_settings() -> dict[str, Any]:
    return {
        "organizations": {
            "enabled": False,
            "output_dir": "output/organizations",
            "seeds": [],
            "participation": {"enabled": False, "petition_percent": 50, "petition_days": 7},
            "founding": {"enabled": False, "minimum_members": 3, "recruitment_days": 7},
            "business": {
                "enabled": False,
                "capacity": 2,
                "unit_cost_cents": 100,
                "price_cents": 150,
                "equipment_cents": 500,
                "bankruptcy_days": 7,
            },
            "norms": {
                "enabled": False,
                "observe": True,
                "feedback": True,
                "window_days": 3,
                "threshold_percent": 67,
            },
            "factions": {"enabled": False},
            "elections": {"enabled": False, "term_days": 30, "voting_days": 3},
            "diffusion": {"enabled": False, "observe": True, "visible_days": 7},
            "opinions": {"enabled": False, "feedback": False, "minimum": 3},
            "agenda": {"enabled": False, "slots": 2, "ranking": "fifo", "days": 7},
            "collective": {"enabled": False, "workers": 1, "cost_cents": 500, "duration": 3},
            "mobility": {"enabled": False, "bequests": False},
            "labor": {"enabled": False, "days": 3},
            "delivery": {
                "enabled": False,
                "budget_cents": 10000,
                "grant_cents": 1000,
                "capacity": 2,
                "days": 7,
            },
            "migration": {"enabled": False, "cities": ["east", "west"]},
            "budget": {"enabled": False, "budget_cents": 10000},
            "spillover": {"enabled": False, "seed": 42, "amount_cents": 1000},
            "agreements": {"enabled": False, "decision_days": 7},
            "governance": {
                "enabled": False,
                "mode": "member_vote",
                "threshold": "quorum_majority",
                "voting_days": 1,
            },
        }
    }
