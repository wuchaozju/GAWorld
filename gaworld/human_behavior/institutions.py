"""Scoped public attendance rule for synthetic neighborhood councils."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .contracts import HBEError, identifier, integer
from .storage import Store

POLICY_KEY = "meta:institution:policy"
RULE = "public-attendance-v1"
PREFIXES = ("meta:institution:", "meta:forum:", "meta:norm:")


def install(state: dict, households: list[str]) -> None:
    """Freeze jurisdiction and public agenda before any invitations are issued."""
    state[POLICY_KEY] = {"rule": RULE, "delay_s": 1, "standing_limit": 10}
    for index, hid in enumerate(households):
        house = state["household:" + hid]
        council = f"council-{index // 2}"
        for actor in house["member_ids"]:
            state["meta:norm:" + actor] = {
                "institution": council,
                "actor": actor,
                "heard": 0,
                "fulfilled": 0,
                "standing": 0,
            }
        for day in range(0, state["meta:simulation"]["days"], 2):
            source = f"meeting-{hid}-{day}"
            state["meta:forum:" + source] = {
                "source": source,
                "sponsor": house["member_ids"][day % len(house["member_ids"])],
                "institution": council,
                "source_event": None,
                "witnesses": [],
                "audience": [],
                "positive": False,
                "departed": None,
                "published_s": None,
            }


def view(store: Store, actor: str) -> dict:
    entry = store.get("meta:norm:" + actor)
    return {key: entry[key] for key in ("institution", "heard", "fulfilled", "standing")}


def support_threshold(entry: dict) -> float:
    # Each notice contributes an observed completed or interrupted public activity.
    # The neutral prior keeps households with no delivered evidence at baseline.
    return max(
        0.70, min(0.99, 0.95 + 0.04 * (2 * entry["fulfilled"] - entry["heard"]) / (2 + entry["heard"]))
    )


def publication(executor: Any, changes: dict, event_type: str, payload: dict) -> None:
    from .p3 import delivery

    store = executor.store
    for key, meeting in list(changes.items()):
        if not key.startswith("interaction:") or not meeting or not meeting["actual_s"]:
            continue
        source = meeting["interaction_id"]
        forum_key = "meta:forum:" + source
        if not store.contains(forum_key):
            continue
        forum = store.get(forum_key)
        if forum["source_event"] or forum["sponsor"] != meeting["initiator"]:
            continue
        witnesses = sorted(
            a
            for a in meeting["action_ids"]
            if store.get("meta:norm:" + a)["institution"] == forum["institution"]
        )
        if not witnesses:
            continue
        audience = set(witnesses)
        for actor in witnesses:
            audience.update(
                other
                for other in store.get("meta:contacts:" + actor)["neighbors"]
                if store.get("meta:norm:" + other)["institution"] == forum["institution"]
            )
        departed = None
        if meeting["status"] == "interrupted" and event_type in {
            "ActionInterrupted",
            "ActionCompleted",
            "ActionCancelled",
        }:
            departed = next(
                (a for a in witnesses if meeting["action_ids"][a] == payload.get("action_id")), None
            )
        now = executor.clock.sim_time_s
        changes[forum_key] = forum | {
            "source_event": f"e-{store.commit_index() + 1}",
            "witnesses": witnesses,
            "audience": sorted(audience),
            "positive": meeting["status"] == "completed",
            "departed": departed,
            "published_s": now,
        }
        for actor in sorted(audience):
            changes.update(
                delivery("norm_notice", source, now + store.get(POLICY_KEY)["delay_s"], actor=actor)
            )


def receive(executor: Any, subject: str, actor: str) -> dict:
    store = executor.store
    receipt_key = f"norm:{subject}:{actor}"
    prior = store.receipt(receipt_key)
    if prior:
        return prior
    forum = store.get("meta:forum:" + subject)
    key = "meta:norm:" + actor
    old = store.get(key)
    if (
        not forum["source_event"]
        or actor not in forum["audience"]
        or old["institution"] != forum["institution"]
        or executor.clock.sim_time_s != forum["published_s"] + store.get(POLICY_KEY)["delay_s"]
    ):
        raise HBEError("INTENT_INVALID", "norm notice outside published jurisdiction or delivery time")
    reward = int(forum["positive"] and actor in forum["witnesses"]) - int(actor == forum["departed"])
    limit = store.get(POLICY_KEY)["standing_limit"]
    standing = max(-limit, min(limit, old["standing"] + reward))
    return executor._commit(
        receipt_key,
        "NormNoticeDelivered",
        {
            key: old
            | {
                "standing": standing,
                "heard": old["heard"] + 1,
                "fulfilled": old["fulfilled"] + int(forum["positive"]),
            }
        },
        {
            "rule": RULE,
            "source": subject,
            "recipient": actor,
            "standing_delta": standing - old["standing"],
            "source_event": forum["source_event"],
            "institution": forum["institution"],
        },
    )


def validate(key: str, value: dict) -> None:
    from .schemas import _boolean, _fields, _ids

    if key == POLICY_KEY:
        _fields(value, "rule delay_s standing_limit", metadata=True)
        if (value["rule"], value["delay_s"], value["standing_limit"]) != (RULE, 1, 10):
            raise HBEError("CONFIG_INVALID", "unregistered institution rule")
    elif key.startswith("meta:norm:"):
        _fields(value, "institution actor heard fulfilled standing", metadata=True)
        identifier(value["institution"], "institution")
        if (
            key != "meta:norm:" + identifier(value["actor"], "member")
            or integer(value["fulfilled"], "fulfilled") > integer(value["heard"], "heard")
            or integer(value["standing"], "standing", -10) > 10
        ):
            raise HBEError("CONFIG_INVALID", "council member")
    elif key.startswith("meta:forum:"):
        _fields(
            value,
            "source sponsor institution source_event witnesses audience positive departed published_s",
            metadata=True,
        )
        for field in ("source", "sponsor", "institution"):
            identifier(value[field], field)
        for field in ("witnesses", "audience"):
            _ids(value[field], field)
        _boolean(value["positive"], "public outcome")
        if (
            key != "meta:forum:" + value["source"]
            or not set(value["witnesses"]) <= set(value["audience"])
            or (value["departed"] is not None and value["departed"] not in value["witnesses"])
        ):
            raise HBEError("CONFIG_INVALID", "forum audience")
        if value["source_event"] is None:
            if value["audience"] or value["positive"] or value["published_s"] is not None:
                raise HBEError("CONFIG_INVALID", "unwitnessed publication")
        else:
            identifier(value["source_event"], "public event")
            integer(value["published_s"], "publication time")
    else:
        raise HBEError("SCHEMA_UNSUPPORTED", key)


def audit(event: dict, changes: dict, state: dict, fail: Callable) -> None:
    """Verify recipients from frozen membership and actual witnesses prior to delivery."""
    now = event["sim_time_s"]
    if (
        event["event_type"] == "NormNoticeDelivered"
        and "meta:norm:" + event["payload"].get("recipient", "") not in changes
    ):
        fail("NORM_DELIVERY_MISSING", event["event_id"])
    for key, new in changes.items():
        if key.startswith("interaction:") and new and new["actual_s"]:
            forum_key = "meta:forum:" + new["interaction_id"]
            forum = state.get(forum_key)
            if (
                forum
                and forum["sponsor"] == new["initiator"]
                and not forum["source_event"]
                and forum_key not in changes
            ):
                fail("NORM_PUBLICATION_MISSING", forum_key)
        elif key.startswith("meta:forum:"):
            old = state.get(key)
            if (
                not old
                or not new
                or old["source_event"]
                or any(new[f] != old[f] for f in ("institution", "source", "sponsor"))
            ):
                fail("NORM_PUBLICATION", key)
                continue
            meeting = changes.get("interaction:" + old["source"])
            if (
                not meeting
                or not meeting["actual_s"]
                or meeting["initiator"] != old["sponsor"]
                or new["source_event"] != event["event_id"]
            ):
                fail("NORM_SOURCE", key)
                continue
            witnesses = {
                a
                for a in meeting["action_ids"]
                if state["meta:norm:" + a]["institution"] == old["institution"]
            }
            local = {
                n
                for actor in witnesses
                for n in state["meta:contacts:" + actor]["neighbors"]
                if state["meta:norm:" + n]["institution"] == old["institution"]
            }
            departed = (
                next(
                    (a for a in witnesses if meeting["action_ids"][a] == event["payload"].get("action_id")),
                    None,
                )
                if meeting["status"] == "interrupted"
                else None
            )
            if (
                not witnesses
                or set(new["witnesses"]) != witnesses
                or set(new["audience"]) != witnesses | local
                or new["published_s"] != now
                or new["departed"] != departed
                or new["positive"] != (meeting["status"] == "completed")
            ):
                fail("NORM_SCOPE", key)
            for actor in new["audience"]:
                queued = changes.get(f"queue:p3:norm_notice:{new['source']}:1:{actor}") or {}
                if queued.get("time_s") != now + 1 or queued.get("actor") != actor:
                    fail("NORM_DELIVERY_MISSING", key)
        elif key.startswith("meta:norm:"):
            old = state.get(key)
            p = event["payload"]
            forum = state.get("meta:forum:" + p.get("source", ""))
            actor = key.removeprefix("meta:norm:")
            if (
                event["event_type"] != "NormNoticeDelivered"
                or not new
                or not old
                or not forum
                or not forum["source_event"]
                or actor != p.get("recipient")
                or actor not in forum["audience"]
                or old["institution"] != forum["institution"]
                or now != forum["published_s"] + 1
                or p.get("institution") != forum["institution"]
                or p.get("source_event") != forum["source_event"]
                or p.get("rule") != RULE
                or event["idempotency_key"] != f"norm:{forum['source']}:{actor}"
            ):
                fail("NORM_SCOPE", key)
                continue
            delta = int(actor in forum["witnesses"] and forum["positive"]) - int(actor == forum["departed"])
            if (
                new["standing"] != max(-10, min(10, old["standing"] + delta))
                or new["heard"] != old["heard"] + 1
                or new["fulfilled"] != old["fulfilled"] + int(forum["positive"])
                or new["institution"] != old["institution"]
                or p.get("standing_delta") != new["standing"] - old["standing"]
            ):
                fail("NORM_CONSEQUENCE", key)
        elif key == POLICY_KEY:
            fail("NORM_POLICY_CHANGED", key)
