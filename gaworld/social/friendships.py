"""Reciprocal resident contacts. Trust and closeness remain personal to each resident."""

from __future__ import annotations

from collections.abc import Iterable

from gaworld.social.network import apply_closeness_delta, ensure_relationship_schema, form_tie, role_config

ORDINARY_ROLES = {"", "acquaintance", "friend"}
FRIEND_SCORE = 3
INACTIVE_DAYS = 30


def enabled(config: dict) -> bool:
    realism = config.get("human_realism") or {}
    return bool(realism.get("enabled", True) and realism.get("dynamic_friendships", True))


def _set_role(record: dict, role: str) -> None:
    defaults = role_config(role)
    record.update(
        role=role,
        decay_rate=defaults["decay_rate"],
        obligation_base=defaults["obligation_base"],
        channels=list(defaults["channels"]),
    )


def _set_neighbor(agent: dict, peer_id: int, active: bool) -> None:
    neighbors = agent.setdefault("social_neighbors", [])
    if active and peer_id not in neighbors:
        neighbors.append(peer_id)
    elif not active and peer_id in neighbors:
        neighbors.remove(peer_id)


def connect_pair(left: dict, right: dict, day: int, *, role: str, origin: str) -> bool:
    """Open or resume both sides, keeping existing roles, scores and provenance."""
    if left["id"] == right["id"]:
        return False
    changed = False
    for agent, peer in ((left, right), (right, left)):
        peer_id = peer["id"]
        record = agent.get("relationships", {}).get(str(peer_id))
        if record is None:
            record = form_tie(agent, peer_id, role=role, current_day=day, tie_origin=origin)
            changed = True
        elif record.pop("dormant", False):
            if record.get("role", "") in ORDINARY_ROLES:
                _set_role(record, role)
                record["friendship_score"] = FRIEND_SCORE if role == "friend" else 0
            record.update(last_contact_day=day, last_interaction_day=day)
            changed = True
        if not record.get("role"):
            _set_role(record, role)
        ensure_relationship_schema(record, profile={"name": peer.get("name", str(peer_id))})
        _set_neighbor(agent, peer_id, True)
    return changed


def record_encounter(left: dict, right: dict, day: int, signal: str, *, origin: str = "encounter") -> str:
    """Credit one encounter per pair per distinct day, including a resumed tie."""
    if left["id"] == right["id"]:
        return ""
    new = connect_pair(left, right, day, role="acquaintance", origin=origin)
    change = "成为熟人" if new else ""
    for agent, peer in ((left, right), (right, left)):
        record = agent["relationships"][str(peer["id"])]
        if record.get("last_encounter_day", -1) >= day:
            continue
        delta = {"positive": 0.06, "negative": -0.08}.get(signal, 0.02)
        apply_closeness_delta(agent, peer["id"], delta, current_day=day)
        record.update(last_encounter_day=day, last_contact_day=day, last_interaction_day=day)
        role = record["role"]
        if role not in ORDINARY_ROLES:
            continue
        score = record.get("friendship_score", FRIEND_SCORE if role == "friend" else 0)
        score = max(0, min(FRIEND_SCORE, score + {"positive": 1, "negative": -1}.get(signal, 0)))
        record["friendship_score"] = score
        if role != "friend" and score == FRIEND_SCORE:
            _set_role(record, "friend")
            change = "成为朋友"
        elif role == "friend" and score <= 1:
            _set_role(record, "acquaintance")
            change = "退回熟人"
    return change


def _resident_pairs(agents: list[dict]) -> Iterable[tuple[dict, dict, tuple[dict, ...]]]:
    """Walk existing records, including old one-sided ties, once per pair."""
    by_id = {str(agent["id"]): agent for agent in agents}
    for agent in agents:
        own = str(agent["id"])
        relationships = agent.get("relationships")
        if not isinstance(relationships, dict):
            continue
        for key, record in relationships.items():
            peer = by_id.get(str(key))
            if (
                peer is None
                or peer is agent
                or not isinstance(record, dict)
                or record.get("kind", "agent") != "agent"
            ):
                continue
            peer_ties = peer.get("relationships")
            reverse = peer_ties.get(own) if isinstance(peer_ties, dict) else None
            if reverse is not None and (
                not isinstance(reverse, dict) or reverse.get("kind", "agent") != "agent"
            ):
                continue
            if reverse is None:
                yield agent, peer, (record,)
            elif own < str(key):
                yield agent, peer, (record, reverse)


def merge_persisted_agent_edges(agents: list[dict], *, start_day: int = 0) -> None:
    """Restore active contacts and remove dormant pairs from newly seeded graphs."""
    for agent in agents:
        if not isinstance(agent.get("social_neighbors"), list):
            agent["social_neighbors"] = []
    for left, right, records in _resident_pairs(agents):
        active = not any(record.get("dormant") for record in records)
        if active and start_day:
            for record in records:
                if not record.get("last_contact_day") and not record.get("last_encounter_day"):
                    record["last_contact_day"] = record.get("last_interaction_day") or start_day
        _set_neighbor(left, right["id"], active)
        _set_neighbor(right, left["id"], active)


def retire_inactive_pairs(agents: list[dict], day: int) -> Iterable[tuple[dict, dict]]:
    for left, right, records in _resident_pairs(agents):
        if any(r.get("dormant") or r.get("role", "") not in ORDINARY_ROLES for r in records):
            continue
        last_contact = max(
            int(r.get("last_contact_day", r.get("last_interaction_day", day))) for r in records
        )
        if day - last_contact < INACTIVE_DAYS:
            continue
        for record in records:
            record.pop("dunbar_tier", None)
            _set_role(record, "acquaintance")
            record.update(dormant=True, friendship_score=0)
        _set_neighbor(left, right["id"], False)
        _set_neighbor(right, left["id"], False)
        yield left, right
