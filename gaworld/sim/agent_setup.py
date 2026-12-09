"""Building one resident from the corpus: profile, state, home and work.

These three functions used to live in ``generative_city_sim.py``. They moved
because ``gaworld/interview/local.py`` has to rebuild a resident to interview
them, and it may not import the CLI — so the building blocks needed a home of
their own, next to the profile parser they already used
(:mod:`gaworld.sim.agents_loader`).

They live in ``gaworld/sim`` rather than in ``gaworld/worldrun`` because they
read the world's map and the memory store, which are simulation concerns.
``gaworld/worldrun/resident.py`` is the public API on top of them.
"""

from __future__ import annotations

import re
from typing import Any

from gaworld.core.text import stable_json_marker
from gaworld.memory.store import load_agent_locations, save_agent_locations
from gaworld.settings import CONFIG
from gaworld.sim.agents_loader import _safe_text, parse_profile
from gaworld.world.city_map import load_city_map_for_mode
from gaworld.world.location import assign_agent_locations

__all__ = ["build_agent", "init_agent_locations", "load_profile_from_md"]


def load_profile_from_md(agent_id: int, md_path: str | None = None) -> str:
    """The profile block for one resident, out of the corpus Markdown.

    ``md_path`` defaults to the configured corpus; it is read at call time so
    a test that moves the corpus does not have to reload the module.
    """
    path = md_path or str(CONFIG.get("md_path", ""))
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    pattern = rf"## Profile {agent_id:02d}｜.*?(?=\n## Profile |\Z)"
    match = re.search(pattern, text, re.S)
    if not match:
        raise ValueError(f"Profile {agent_id} not found")
    return match.group(0)


def build_agent(
    agent_id: int,
    df: Any,
    city_map: Any = None,
    md_path: str | None = None,
    map_path: str | None = None,
    stateful: bool | None = None,
) -> dict[str, Any]:
    """The resident *agent_id*: their profile, their starting state, their places.

    ``df`` is the population table (the corpus CSV, read once per round).
    ``stateful`` decides whether the resident's places are remembered between
    runs; ``None`` means "ask the config".
    """
    row = df[df["id"] == agent_id].iloc[0]
    # An optional column added to an old city leaves pandas NaN in every
    # untouched row. Keep the profile fallback for those residents.
    metadata = row.reindex(["employment", "industry", "monthly_income"]).fillna("")
    block = load_profile_from_md(agent_id, md_path=md_path)
    text = parse_profile(block)
    agent = {
        "id": agent_id,
        **text,
        "gender": row.get("gender", ""),
        "hukou": row.get("hukou", ""),
        "residence": row.get("residence", ""),
        # Fitted by the population synthesiser. Absent on hand-written or
        # pre-2026-09 corpora, where the profile prose remains the only source.
        "employment": _safe_text(metadata["employment"]),
        "industry": _safe_text(metadata["industry"]),
        "state": {
            "emotion": float(row["emotion"]),
            "stress": float(row["stress"]),
            "econ_security": float(row["econ_security"]),
            "city_identity": float(row["city_identity"]),
            "policy_sensitivity": float(row.get("policy_sensitivity", 0.5)),
            "platform_dependence": float(row.get("platform_dependence", 0.5)),
            "risk_preference": float(row.get("risk_preference", 0.5)),
            "voice_propensity": float(row.get("voice_propensity", 0.5)),
            "mobility_intent": float(row.get("mobility_intent", 0.5)),
            "fatigue_debt": float(row.get("fatigue_debt", 0.20)),
            "self_control": float(row.get("self_control", 0.60)),
            "time_pressure": float(row.get("time_pressure", 0.25)),
            "stance_score": float(row.get("stance_score", 0.0)),
            "toxicity_score": float(row.get("toxicity_score", 0.0)),
            "misinformation_risk": float(row.get("misinformation_risk", 0.0)),
            "cross_viewpoint_exposure": float(row.get("cross_viewpoint_exposure", 0.0)),
            "intervention_reward": float(row.get("intervention_reward", 0.0)),
        },
        "memory": [],
        "social_neighbors": [],
    }
    if (CONFIG.get("education") or {}).get("enabled"):
        from gaworld.population.education import education_attributes

        evidence = {
            k: row.get(k) if k in row and row.get(k) == row.get(k) else ""
            for k in ("education", "student_status", "job")
        }
        agent.update(education_attributes(evidence, block))
    # The CSV figure is the synthesiser's own number; the profile prose is a
    # rendering of it, so prefer the column when the corpus has one.
    csv_income = _safe_text(metadata["monthly_income"])
    if csv_income:
        try:
            agent["monthly_income"] = float(csv_income)
        except ValueError:
            pass
    if city_map is None:
        city_map = load_city_map_for_mode(map_path or str(CONFIG.get("map_path", "data/citymap.md")))
    init_agent_locations(agent, city_map, stateful=stateful)
    return agent


def init_agent_locations(
    agent: dict[str, Any],
    city_map: Any,
    stateful: bool | None = None,
) -> dict[str, Any]:
    """Where this resident lives and works — remembered, or assigned now."""
    if stateful is None:
        stateful = bool(CONFIG.get("stateful"))
    cached_locations = load_agent_locations(agent["id"]) if stateful else {}
    if cached_locations:
        agent["locations"] = cached_locations
        agent["locations"].setdefault("current", agent["locations"].get("home", "Home"))
        agent["locations"].setdefault(
            "destination", agent["locations"].get("current", agent["locations"].get("home", "Home"))
        )
        agent["locations"].setdefault("in_transit", False)
        agent["locations"].setdefault("transport_mode", "")
        agent["locations"].setdefault("travel_minutes", 0)
        agent["locations"].setdefault("travel_progress", 1.0)
        agent["locations"].setdefault(
            "travel_route", [agent["locations"].get("current", agent["locations"].get("home", "Home"))]
        )
        agent["locations"].setdefault("arrival_time", "")
        agent["_persisted_locations_marker"] = stable_json_marker(agent["locations"])
        return agent["locations"]
    agent["locations"] = assign_agent_locations(agent, city_map)
    if stateful:
        save_agent_locations(agent["id"], agent["locations"])
    agent["_persisted_locations_marker"] = stable_json_marker(agent["locations"])
    return agent["locations"]
