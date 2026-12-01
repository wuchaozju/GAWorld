"""Opt-in synthetic community meetings, household grants and attributable learning."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from . import institutions
from .contracts import HBEError, digest
from .fixture import rng
from .storage import Store, atomic_json

LEGACY_VERSION = "hbe-community-v1"
VERSION = "hbe-community-v2"
PHASES = {
    "norm_notice": 1,
    "invite": 2,
    "reply": 2,
    "reserve": 3,
    "begin": 3,
    "finish": 0,
    "expire": 1,
    "claim": 1,
    "apply": 1,
}
COMPATIBLE = {"meal", "leisure", "social", "wait"}
TERMINAL = {"completed", "rejected", "expired", "cancelled", "interrupted"}


def enabled(config: dict) -> bool:
    return any(config[name]["enabled"] for name in ("social", "learning", "subsidy"))


def owned_key(key: str) -> bool:
    return key == "meta:p3" or key.startswith(
        (
            *institutions.PREFIXES,
            "queue:p3:",
            "meta:contacts:",
            "meta:grant:",
            "meta:habits:",
            "interaction:",
            "relation:",
            "memory:",
        )
    )


def delivery(op: str, subject: str, when: int, rev: int = 1, actor: str = "") -> dict:
    key = f"queue:p3:{op}:{subject}:{rev}:{actor}"
    return {
        key: {
            "kind": "p3",
            "op": op,
            "subject": subject,
            "revision": rev,
            "actor": actor,
            "time_s": when,
            "phase": PHASES[op],
            "microstep": 0,
            "sequence": int(digest(key)[:12], 16),
        }
    }


def install(state: dict, config: dict, *, parameter_version: str = VERSION) -> None:
    if "meta:p3" in state:  # recorded-response execution starts from the frozen fixture
        return
    if parameter_version not in {LEGACY_VERSION, VERSION}:
        raise HBEError("SCHEMA_UNSUPPORTED", "unknown community mechanism")
    if parameter_version == LEGACY_VERSION and (
        (
            config["social"]["enabled"]
            and (config["social"]["required_participants"], config["social"]["optional_participants"])
            != (2, 0)
        )
        or config["norms"]["enabled"]
        or (
            config["subsidy"]["enabled"]
            and (
                config["subsidy"]["eligibility"] != "care_obligation"
                or config["subsidy"]["delivery"] != "automatic"
                or (config["subsidy"]["opens_s"], config["subsidy"]["expires_s"]) != (18000, 86400)
            )
        )
    ):
        raise HBEError("CONFIG_INVALID", "P3 fixture requests mechanisms absent from v1")
    sim = state["meta:simulation"]
    state["meta:p3"] = {
        "parameter_version": parameter_version,
        "social": config["social"]["enabled"],
        "learning": config["learning"]["enabled"],
        "subsidy": config["subsidy"]["enabled"],
        "invitation_cap": config["social"]["max_invitations_per_agent_day"],
        "daily_limit": 10,
        "honorarium_minor": config["social"]["honorarium_minor"],
        "meeting_duration_s": 300,
    }
    required_count = config["social"]["required_participants"]
    optional_count = config["social"]["optional_participants"]
    group_size = required_count + optional_count
    if config["social"]["enabled"] and group_size > 2:
        state["meta:p3"].update(required_participants=required_count, optional_participants=optional_count)
    households = sorted(value["household_id"] for key, value in state.items() if key.startswith("household:"))
    if config["norms"]["enabled"]:
        institutions.install(state, households)
    for index, hid in enumerate(households):
        household = state[f"household:{hid}"]
        members = household["member_ids"]
        if config["subsidy"]["enabled"]:
            universal = config["subsidy"]["eligibility"] == "all_households"
            eligible = universal or bool(household["care_obligations"])
            state[f"meta:grant:{hid}"] = {
                "household_id": hid,
                "account_id": household["shared_account_id"],
                "eligible": eligible,
                "amount_minor": config["subsidy"]["amount_minor"],
                "opens_s": config["subsidy"]["opens_s"],
                "expires_s": config["subsidy"]["expires_s"],
                "paid_minor": 0,
                "used_minor": 0,
                "allocations": {},
            }
            if universal:
                state[f"meta:grant:{hid}"]["eligibility_rule"] = "all_households"
            application = config["subsidy"]["delivery"] == "application"
            if application:
                state[f"meta:grant:{hid}"].update(
                    delivery="application", representative=members[0], decision=None
                )
            if eligible:
                state.update(delivery("apply" if application else "claim", hid, config["subsidy"]["opens_s"]))
        for actor in members:
            if config["learning"]["enabled"]:
                state[f"meta:habits:{actor}"] = {
                    "agent_id": actor,
                    "closed_day": -1,
                    "scores": {},
                    "pending": {},
                }
            if config["social"]["enabled"]:
                neighbors = list(
                    dict.fromkeys(
                        [
                            *members,
                            state[f"household:{households[(index + 1) % len(households)]}"]["member_ids"][0],
                        ]
                    )
                )
                if group_size > 2:
                    # Construct a bounded, known local neighbourhood once, including full adjoining households.
                    for offset in range(1, min(len(households), group_size)):
                        nearby = state[f"household:{households[(index + offset) % len(households)]}"][
                            "member_ids"
                        ]
                        neighbors = list(dict.fromkeys([*neighbors, *nearby]))
                        if len(neighbors) >= group_size:
                            break
                state[f"meta:contacts:{actor}"] = {
                    "neighbors": [other for other in neighbors if other != actor],
                    "slot": None,
                    "recent_sources": [],
                }
        if config["social"]["enabled"] and config["social"]["max_invitations_per_agent_day"]:
            for day in range(sim["days"]):
                actor = members[day % len(members)]
                state.update(delivery("invite", f"meeting-{hid}-{day}", day * 86400 + 66720, actor=actor))


def available_action(executor: Any, actor: str, meeting: dict) -> str | None:
    agent = executor.store.get(f"agent:{actor}")
    if meeting["medium"] == "in_person":
        location = executor.store.get(f"location:{meeting['location_id']}")
        if (
            agent["location_id"] != meeting["location_id"]
            or actor not in location["occupants"]
            or len(location["occupants"]) + len(location["incoming"]) > location["capacity"]
        ):
            return None
    action_id = agent["active_action_id"]
    if not action_id:
        return None
    action = executor.store.get(f"action:{action_id}")
    if action["status"] != "started" or action["activity"] not in COMPATIBLE:
        return None
    if action["end_s"] < meeting["start_s"] + meeting["duration_s"]:
        return None
    return action_id


def invite(executor: Any, event: dict, settings: dict) -> None:
    store, now = executor.store, executor.clock.sim_time_s
    actor, subject = event["actor"], event["subject"]
    if store.receipt(f"invite:{subject}") or store.receipt(f"skip:{subject}"):
        return
    neighbors = store.get(f"meta:contacts:{actor}")["neighbors"]
    usage_key = f"meta:usage:{actor}"
    usage = store.get(usage_key)
    day = now // 86400
    seed = store.get("meta:simulation")["seed"]
    required_count = settings.get("required_participants", 2)
    optional_count = settings.get("optional_participants", 0)
    if len(neighbors) < required_count - 1 or usage["invitations"] >= settings["invitation_cap"]:
        executor._commit(f"skip:{subject}", "InvitationSkipped", {}, {"agent_id": actor})
        return
    scores = store.get(f"meta:habits:{actor}")["scores"] if settings["learning"] else {}
    weights = [100 + scores.get(f"contact:{other}", 0) for other in neighbors]
    selection = rng(seed, day, actor, "contact")
    people = [actor]
    pool = list(neighbors)
    for _ in range(min(len(pool), required_count + optional_count - 1)):
        peer = selection.choices(pool, weights=weights)[0]
        weights.pop(pool.index(peer))
        pool.remove(peer)
        people.append(peer)
    payer = store.get(f"agent:{actor}")["account_id"]
    shares = {
        person: settings["honorarium_minor"] if store.get(f"agent:{person}")["account_id"] != payer else 0
        for person in people
    }
    group = "required_participants" in settings
    own_home = store.get(f"agent:{actor}")["home_id"]
    medium = (
        "in_person"
        if all(store.get(f"agent:{person}")["home_id"] == own_home for person in people[1:])
        else "remote"
    )
    start = now + 180
    meeting = {
        "interaction_id": subject,
        "initiator": actor,
        "participants": people,
        "fee_minor": sum(shares.values()),
        "held_minor": 0,
        "paid_minor": 0,
        "medium": medium,
        "location_id": own_home if medium == "in_person" else None,
        "start_s": start,
        "duration_s": settings["meeting_duration_s"],
        "expires_s": start - 60 if group else start,
        "proposal_version": 1,
        "status": "awaiting_responses",
        "statements": {},
        "confirmations": {},
        "action_ids": {},
        "actual_s": 0,
        "reason": None,
    }
    if group:
        meeting.update(
            required_participants=people[:required_count],
            optional_participants=people[required_count:],
            resource_shares=shares,
            time_window=[start, start + 120],
            activity_code="community_consultation",
        )
    usage["invitations"] += 1
    changes = {
        f"interaction:{subject}": meeting,
        usage_key: usage,
        **delivery("expire", subject, meeting["expires_s"]),
    }
    for participant in meeting["participants"]:
        changes.update(delivery("reply", subject, now + 1, actor=participant))
    executor._commit(
        f"invite:{subject}", "InteractionProposed", changes, {"interaction_id": subject, "agent_id": actor}
    )


def respond(
    executor: Any,
    subject: str,
    revision: int,
    actor: str,
    answer: str,
    *,
    support: bool = True,
    counter_start_s: int | None = None,
) -> dict:
    """One addressed reply per participant and proposal version, including counteroffers."""
    store, now = executor.store, executor.clock.sim_time_s
    key = f"respond:{subject}:{revision}:{actor}"
    evidence = {
        "interaction_id": subject,
        "proposal_version": revision,
        "respondent": actor,
        "answer": answer,
        "support": support,
    }
    if counter_start_s is not None:
        if answer != "counter" or type(counter_start_s) is not int:
            raise HBEError("INTENT_INVALID", "only a counteroffer may specify a time in seconds")
        evidence["counter_start_s"] = counter_start_s
    prior = store.receipt(key)
    if prior:
        if (
            any(prior["payload"].get(k) != v for k, v in evidence.items())
            or prior["payload"].get("counter_start_s") != counter_start_s
        ):
            raise HBEError("IDEMPOTENCY_CONFLICT", key)
        return prior
    meeting = store.get(f"interaction:{subject}")
    if (
        actor not in meeting["participants"]
        or meeting["status"] != "awaiting_responses"
        or meeting["proposal_version"] != revision
        or now >= meeting["expires_s"]
        or answer not in {"accept", "decline", "counter"}
        or type(support) is not bool
    ):
        raise HBEError("INTENT_INVALID", "reply outside live invitation")
    changes: dict[str, Any] = {f"interaction:{subject}": meeting}
    meeting["statements"][actor] = support
    required = meeting.get("required_participants", meeting["participants"])
    if answer == "decline" and actor in required:
        meeting.update(status="rejected", reason="declined")
    elif answer == "counter":
        if revision >= 2:
            raise HBEError("BUDGET_EXHAUSTED", "one counteroffer per invitation")
        next_start = counter_start_s if counter_start_s is not None else meeting["start_s"] + 60
        earliest, latest = meeting.get("time_window", [meeting["start_s"], meeting["start_s"] + 60])
        if not earliest <= next_start <= latest or next_start == meeting["start_s"]:
            raise HBEError("INTENT_INVALID", "counteroffer outside available time window")
        revision += 1
        meeting.update(
            proposal_version=revision,
            expires_s=meeting["expires_s"] + next_start - meeting["start_s"],
            start_s=next_start,
            confirmations={},
            statements={},
        )
        for participant in meeting["participants"]:
            changes.update(delivery("reply", subject, now + 1, revision, participant))
        changes.update(delivery("expire", subject, meeting["expires_s"], revision))
    elif answer == "accept":
        meeting["confirmations"][actor] = revision
    if (
        meeting["status"] == "awaiting_responses"
        and set(required) <= meeting["confirmations"].keys()
        and set(meeting["statements"]) == set(meeting["participants"])
    ):
        meeting["status"] = "agreed"
        changes.update(delivery("reserve", subject, now, revision))
    return executor._commit(key, "InteractionResponse", changes, evidence)


def shares_for(meeting: dict) -> dict:
    """Legacy invitations promised the entire honorarium to the one invited peer."""
    if "resource_shares" in meeting:
        return meeting["resource_shares"]
    actor, peer = meeting["participants"]
    return {actor: 0, peer: meeting["fee_minor"]}


def release(store: Store, meeting: dict, changes: dict) -> None:
    for actor in meeting["participants"]:
        key = f"meta:contacts:{actor}"
        contact = store.get(key)
        if contact["slot"] == meeting["interaction_id"]:
            changes[key] = contact | {"slot": None}


def unbook_optional(store: Store, meeting: dict, actor: str, changes: dict) -> None:
    """The other bookings and their authorizations survive a pre-start optional withdrawal."""
    del meeting["action_ids"][actor]
    amount = meeting["resource_shares"][actor]
    if amount:
        payer = "account:" + store.get("agent:" + meeting["initiator"])["account_id"]
        account = changes.get(payer) or store.get(payer)
        changes[payer] = account | {"reserved_minor": account["reserved_minor"] - amount}
        meeting["held_minor"] -= amount
    contact_key = "meta:contacts:" + actor
    contact = store.get(contact_key)
    if contact["slot"] == meeting["interaction_id"]:
        changes[contact_key] = contact | {"slot": None}
    changes["interaction:" + meeting["interaction_id"]] = meeting


def end_meeting(
    executor: Any, meeting: dict, changes: dict, status: str, reason: str | None, departing: str | None = None
) -> None:
    now = executor.clock.sim_time_s
    if meeting["status"] == "started":
        meeting["actual_s"] = min(meeting["duration_s"], max(0, now - meeting["start_s"]))
    meeting.update(status=status, reason=reason)
    subject = meeting["interaction_id"]
    changes[f"interaction:{subject}"] = meeting
    release(executor.store, meeting, changes)
    if meeting["held_minor"]:
        amount = meeting["held_minor"]
        payer = "account:" + executor.store.get("agent:" + meeting["initiator"])["account_id"]
        account = changes.get(payer) or executor.store.get(payer)
        account["reserved_minor"] -= amount
        meeting["held_minor"] = 0
        if status == "completed":
            account["balance_minor"] -= amount
            shares = shares_for(meeting)
            for person in meeting["action_ids"]:
                if shares[person]:
                    payee = "account:" + executor.store.get("agent:" + person)["account_id"]
                    recipient = changes.get(payee) or executor.store.get(payee)
                    changes[payee] = recipient | {
                        "balance_minor": recipient["balance_minor"] + shares[person]
                    }
            meeting["paid_minor"] = amount
        changes[payer] = account
    if meeting["actual_s"]:
        present = list(meeting["action_ids"])
        for actor in present:
            peers = [person for person in present if person != actor]
            for peer in peers:
                k = f"relation:{actor}:{peer}"
                prior = (
                    executor.store.get(k)
                    if executor.store.contains(k)
                    else {
                        "actor": actor,
                        "peer": peer,
                        "trust": 50,
                        "closeness": 0,
                        "reciprocity": 0,
                        "conflict": 0,
                    }
                )
                changes[k] = prior | {
                    "trust": max(
                        0, min(100, prior["trust"] + int(status == "completed") - int(peer == departing))
                    ),
                    "conflict": min(100, prior["conflict"] + int(peer == departing)),
                    "closeness": min(100, prior["closeness"] + 1),
                    "reciprocity": min(100, prior["reciprocity"] + int(peer == meeting["initiator"])),
                    "last_s": now,
                    "source": subject,
                }
            contact_key = f"meta:contacts:{actor}"
            changes[contact_key]["recent_sources"] = [subject, *changes[contact_key]["recent_sources"][:3]]
            changes[f"memory:{actor}:{subject}"] = {
                "actor": actor,
                "peer": peers[0],
                **({"peers": peers} if "required_participants" in meeting else {}),
                "source": subject,
                "time_s": now,
                "actual_s": meeting["actual_s"],
                "interpretation": "shared_time",
            }


def coordinate(executor: Any, event: dict) -> None:
    store, now = executor.store, executor.clock.sim_time_s
    op, subject, rev = event["op"], event["subject"], event["revision"]
    settings = store.get("meta:p3")
    if op == "norm_notice":
        institutions.receive(executor, subject, event["actor"])
        return
    if op == "invite":
        invite(executor, event, settings)
        return
    if op == "apply":
        from .p3_grants import decide_application

        decide_application(executor, hid=subject)
        return
    if op == "claim":
        claim(executor, subject)
        return
    meeting = store.get(f"interaction:{subject}")
    expected = {"reply": "awaiting_responses", "reserve": "agreed", "begin": "reserved", "finish": "started"}
    key = f"{op}:{subject}:{rev}:{event['actor']}"
    if (
        rev != meeting["proposal_version"]
        or (op != "expire" and meeting["status"] != expected[op])
        or (op == "expire" and meeting["status"] not in {"awaiting_responses", "agreed"})
    ):
        executor._commit("ignored:" + key, "InteractionDeliveryIgnored", {}, {"interaction_id": subject})
        return
    if (op == "expire" and now < meeting["expires_s"]) or (
        op == "finish" and now != meeting["start_s"] + meeting["duration_s"]
    ):
        raise HBEError("TIME_INVALID", "interaction outside scheduled settlement")
    if op == "reply":
        actor = event["actor"]
        if actor in meeting["statements"]:
            executor._commit("ignored:" + key, "InteractionDeliveryIgnored", {}, {"interaction_id": subject})
            return
        available = available_action(executor, actor, meeting) is not None
        threshold = (
            institutions.support_threshold(institutions.view(store, actor))
            if executor.norms_enabled
            else 0.95
        )
        support = rng(store.get("meta:simulation")["seed"], subject, actor, "attitude").random() < threshold
        answer = "accept" if available and support else "decline"
        if answer == "accept" and "time_window" in meeting and rev == 1 and actor != meeting["initiator"]:
            # A resident with a later preferred start proposes one time within the shared window.
            preferred = rng(store.get("meta:simulation")["seed"], subject, actor, "start_preference").choice(
                [0, 0, 60, 120]
            )
            if preferred:
                respond(
                    executor,
                    subject,
                    rev,
                    actor,
                    "counter",
                    support=support,
                    counter_start_s=meeting["start_s"] + preferred,
                )
                return
        respond(executor, subject, rev, actor, answer, support=support)
        return
    changes: dict[str, Any] = {f"interaction:{subject}": meeting}
    if op in {"reserve", "begin"}:
        consenting = meeting["confirmations"] if op == "reserve" else meeting["action_ids"]
        actions = {aid: available_action(executor, aid, meeting) for aid in consenting}
        slots = {aid: store.get(f"meta:contacts:{aid}") for aid in actions}
        expected_slot = subject if op == "begin" else None
        for aid in meeting.get("optional_participants", []):
            if aid in actions and (
                not actions[aid]
                or slots[aid]["slot"] != expected_slot
                or (op == "begin" and actions[aid] != meeting["action_ids"][aid])
            ):
                if op == "begin":
                    unbook_optional(store, meeting, aid, changes)
                del actions[aid], slots[aid]
        shares = shares_for(meeting)
        fee = sum(shares[aid] for aid in actions)
        payer = "account:" + store.get("agent:" + meeting["initiator"])["account_id"]
        account = store.get(payer)
        free = account["balance_minor"] + account["credit_limit_minor"] - account["reserved_minor"]
        if (
            (op == "reserve" and free < fee)
            or not all(actions.values())
            or any(v["slot"] != expected_slot for v in slots.values())
            or (op == "begin" and (actions != meeting["action_ids"] or now != meeting["start_s"]))
        ):
            end_meeting(executor, meeting, changes, "cancelled", "unavailable")
        elif op == "reserve":
            meeting.update(status="reserved", action_ids=actions, held_minor=fee)
            if fee:
                changes[payer] = account | {"reserved_minor": account["reserved_minor"] + fee}
            changes.update(
                {f"meta:contacts:{aid}": value | {"slot": subject} for aid, value in slots.items()}
            )
            changes.update(delivery("begin", subject, meeting["start_s"], rev))
        else:
            meeting["status"] = "started"
            changes.update(delivery("finish", subject, now + meeting["duration_s"], rev))
    elif op == "finish":
        end_meeting(executor, meeting, changes, "completed", None)
    elif (
        "required_participants" in meeting
        and set(meeting["required_participants"]) <= meeting["confirmations"].keys()
        and meeting["status"] == "awaiting_responses"
        and now < meeting["start_s"]
    ):
        meeting["status"] = "agreed"
        changes.update(delivery("reserve", subject, now, rev))
    else:
        end_meeting(executor, meeting, changes, "expired", "timeout")
    executor._commit(
        key, "InteractionTransition", changes, {"interaction_id": subject, "status": meeting["status"]}
    )


def claim(executor: Any, hid: str) -> dict:
    store, now = executor.store, executor.clock.sim_time_s
    prior = store.receipt(f"grant:{hid}")
    if prior:
        return prior
    key = f"meta:grant:{hid}"
    grant = store.get(key)
    if not grant["eligible"] or not grant["opens_s"] <= now < grant["expires_s"] or grant["paid_minor"]:
        raise HBEError("INTENT_INVALID", "ineligible, duplicate or expired grant")
    if grant.get("delivery") == "application" and (grant.get("decision") or {}).get("choice") != "apply":
        raise HBEError("INTENT_INVALID", "payment requires a submitted application")
    account_key = f"account:{grant['account_id']}"
    treasury, account = store.get("account:external"), store.get(account_key)
    amount = grant["amount_minor"]
    if treasury["balance_minor"] - treasury["reserved_minor"] < amount:
        return executor._commit(f"grant:{hid}", "SubsidyDeclined", {}, {"household_id": hid})
    return executor._commit(
        f"grant:{hid}",
        "SubsidyPaid",
        {
            key: grant | {"paid_minor": amount},
            account_key: account | {"balance_minor": account["balance_minor"] + amount},
            "account:external": treasury | {"balance_minor": treasury["balance_minor"] - amount},
        },
        {"household_id": hid, "amount_minor": amount},
    )


def record(store: Store, changes: dict, actor: str, source: str, label: str, reward: int) -> None:
    key = f"meta:habits:{actor}"
    state = changes.get(key) or store.get(key)
    state["pending"].setdefault(source + "|" + label, {"source": source, "label": label, "reward": reward})
    changes[key] = state


def effects(executor: Any, changes: dict, payload: dict, event_type: str) -> None:
    store, now = executor.store, executor.clock.sim_time_s
    settings = executor.p3
    source = f"e-{store.commit_index() + 1}"
    if event_type in {"ActionInterrupted", "ActionCancelled", "ActionCompleted"} and settings["social"]:
        action = store.get(f"action:{payload['action_id']}")
        slot = store.get(f"meta:contacts:{action['agent_id']}")["slot"]
        if slot:
            meeting = store.get(f"interaction:{slot}")
            if (
                action["action_id"] in meeting["action_ids"].values()
                and now < meeting["start_s"] + meeting["duration_s"]
            ):
                if meeting["status"] == "reserved" and action["agent_id"] in meeting.get(
                    "optional_participants", []
                ):
                    unbook_optional(store, meeting, action["agent_id"], changes)
                else:
                    end_meeting(
                        executor,
                        meeting,
                        changes,
                        "interrupted" if meeting["status"] == "started" else "cancelled",
                        "primary_action_ended",
                        action["agent_id"],
                    )
    if settings["subsidy"] and event_type in {
        "ActionStarted",
        "ActionCompleted",
        "ActionSettled",
        "ActionInterrupted",
        "ActionCancelled",
        "RefundIssued",
    }:
        action_id = payload["action_id"]
        action = changes[f"action:{action_id}"]
        if action["activity"] in {"meal", "shopping"}:
            hid = store.get(f"agent:{action['agent_id']}")["household_id"]
            key = f"meta:grant:{hid}"
            grant = store.get(key)
            allocations = grant["allocations"]
            before = allocations.get(action_id, 0)
            if event_type == "RefundIssued":
                after = min(before, action["cost_paid"] - action["refunded_minor"])
            elif (
                grant["opens_s"] <= now < grant["expires_s"]
                and action["account_key"] == "account:" + grant["account_id"]
            ):
                previous_cost = (
                    0 if event_type == "ActionStarted" else store.get(f"action:{action_id}")["cost_paid"]
                )
                after = before + min(
                    action["cost_paid"] - previous_cost, grant["paid_minor"] - grant["used_minor"]
                )
            else:
                after = before
            if after != before:
                allocations[action_id] = after
                changes[key] = grant | {"used_minor": grant["used_minor"] + after - before}
    for key, meeting in list(changes.items()):
        if key.startswith("interaction:") and meeting["status"] in TERMINAL and meeting["confirmations"]:
            payload["commitment_outcomes"] = {
                "scope": "participants",
                "rule": "honor_confirmed_meeting_v1",
                "interaction_id": meeting["interaction_id"],
                "confirmed": sorted(meeting["confirmations"]),
                "outcome": meeting["status"],
                "actual_s": meeting["actual_s"],
                "observable_reason": meeting["reason"],
            }
    if executor.norms_enabled:
        institutions.publication(executor, changes, event_type, payload)
        if event_type == "InteractionResponse":
            exposure = institutions.view(store, payload["respondent"])
            payload["norm_exposure"] = exposure | {
                "support_threshold": institutions.support_threshold(exposure)
            }
    if not settings["learning"]:
        return
    for key, value in list(changes.items()):
        if key.startswith("interaction:") and value["status"] in TERMINAL:
            if value["actual_s"]:
                people = list(value["action_ids"])
            elif settings["parameter_version"] != LEGACY_VERSION:
                people = list(dict.fromkeys([value["initiator"], *value["statements"]]))
            else:
                people = value["participants"]
            for actor in people:
                for peer in people:
                    if actor != peer and (value["actual_s"] or value["initiator"] in (actor, peer)):
                        record(
                            store, changes, actor, source, "contact:" + peer, 3 if value["actual_s"] else -2
                        )
    if event_type == "ActionCompleted":
        action = store.get(f"action:{payload['action_id']}")
        if action["route_id"]:
            record(store, changes, action["agent_id"], source, "route:" + action["route_id"], 1)
    elif event_type == "ActionRejected":
        actor = payload["agent_id"]
        queue = store.get(f"queue:start:{actor}")
        route = queue["intent"].get("route_id")
        if route:
            record(store, changes, actor, source, "route:" + route, -5)
    elif event_type == "DayBoundary":
        day = payload["closed_day"]
        for key, state in store.snapshot("meta:habits:").items():
            if state["closed_day"] >= day:
                continue
            totals: Counter = Counter()
            for experience in state["pending"].values():
                totals[experience["label"]] += experience["reward"]
            limit = settings["daily_limit"]
            before = dict(state["scores"])
            for label, reward in totals.items():
                state["scores"][label] = max(
                    -90, min(90, before.get(label, 0) + max(-limit, min(limit, reward)))
                )
            payload.setdefault("learning_updates", {})[state["agent_id"]] = {
                "evidence": state["pending"],
                "before": before,
                "after": dict(state["scores"]),
                "day": day,
            }
            changes[key] = state | {"closed_day": day, "pending": {}}
        payload["learning_status"] = "enabled"


def recent_memories(store: Store, actor: str, now: int) -> list[dict]:
    """Only the resident's four most recent first-hand observations are retrievable for a week."""
    sources = store.get(f"meta:contacts:{actor}")["recent_sources"]
    memories = [store.get(f"memory:{actor}:{source}") for source in sources]
    return [m for m in memories if 0 <= now - m["time_s"] < 7 * 86400]


def export(store: Store, directory: Path) -> dict:
    meetings = list(store.snapshot("interaction:").values())
    grants = list(store.snapshot("meta:grant:").values())
    actions = store.snapshot("action:")
    cases = list(store.snapshot("household:").values())
    accounts = store.snapshot("account:")
    spending = sum(
        v["cost_paid"] - v.get("refunded_minor", 0)
        for v in actions.values()
        if v["activity"] in {"meal", "shopping"}
    )
    replies: Counter = Counter()
    updates = 0
    for event in store.events():
        payload = event["payload"]
        if event["event_type"] == "InteractionResponse":
            replies["statements"] += 1
            replies["supporting"] += int(payload["support"])
            replies[payload["answer"]] += 1
        elif event["event_type"] == "DayBoundary":
            updates += sum(bool(entry["evidence"]) for entry in payload.get("learning_updates", {}).values())
    report = {
        "parameter_version": store.get("meta:p3")["parameter_version"],
        "empirical_status": "pending",
        "proposals": len(meetings),
        "statements": replies["statements"],
        "counteroffers": replies["counter"],
        "current_version_statements": sum(len(v["statements"]) for v in meetings),
        "supporting_statements": replies["supporting"],
        "commitments": replies["accept"],
        "current_version_commitments": sum(len(v["confirmations"]) for v in meetings),
        "attendances": sum(len(v["action_ids"]) for v in meetings if v["actual_s"]),
        "shared_seconds": sum(v["actual_s"] for v in meetings),
        "honoraria_paid_minor": sum(v["paid_minor"] for v in meetings),
        "joint_episodes": [
            {
                "interaction_id": m["interaction_id"],
                "participants": [person for person in m["participants"] if person in m["action_ids"]],
                "primary_action_ids": m["action_ids"],
                "medium": m["medium"],
                "location_id": m["location_id"],
                "start_s": m["start_s"],
                "end_s": m["start_s"] + m["actual_s"],
                "status": m["status"],
            }
            for m in meetings
            if m["actual_s"]
        ],
        "by_status": dict(Counter(v["status"] for v in meetings)),
        "by_medium": dict(Counter(v["medium"] for v in meetings if v["actual_s"])),
        "repeat_participants": sum(
            n > 1
            for n in Counter(actor for v in meetings if v["actual_s"] for actor in v["action_ids"]).values()
        ),
        "relations": store.snapshot("relation:"),
        "meetings": meetings,
        "learning_updates": updates,
        "habits": store.snapshot("meta:habits:"),
        "subsidy": {
            "households": len(cases),
            "eligible": sum(v["eligible"] for v in grants),
            "offers": [
                {
                    k: v.get(k)
                    for k in (
                        "household_id",
                        "eligible",
                        "amount_minor",
                        "opens_s",
                        "expires_s",
                        "paid_minor",
                        "used_minor",
                        "decision",
                    )
                }
                | {
                    "delivery": v.get("delivery", "automatic"),
                    "eligibility": v.get("eligibility_rule", "care_obligation"),
                }
                for v in grants
            ],
            "claims": sum(bool(v["paid_minor"]) for v in grants),
            "paid_minor": sum(v["paid_minor"] for v in grants),
            "used_minor": sum(v["used_minor"] for v in grants),
            "household_spending_minor": spending,
            "closing_balances_minor": {
                v["household_id"]: accounts["account:" + v["shared_account_id"]]["balance_minor"]
                for v in cases
            },
        },
    }
    if store.contains(institutions.POLICY_KEY):
        norms = store.snapshot("meta:norm:")
        report["institutions"] = {
            "rule": institutions.RULE,
            "public_meetings_witnessed": sum(
                f["source_event"] is not None for f in store.snapshot("meta:forum:").values()
            ),
            "notices_delivered": sum(n["heard"] for n in norms.values()),
            "members": norms,
        }
    atomic_json(directory / "p3.json", report)
    return report
