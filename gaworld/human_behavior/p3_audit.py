"""Check social, household and learning evidence against the preceding committed state."""

from collections import Counter
from collections.abc import Callable

from .p3 import COMPATIBLE, LEGACY_VERSION, TERMINAL


def contact_evidence(changes: dict, state: dict) -> dict:
    expected = {}
    for key, meeting in changes.items():
        if not key.startswith("interaction:") or not meeting or meeting["status"] not in TERMINAL:
            continue
        if meeting["actual_s"]:
            # Use the booked roster at the start of this settlement, not the invitation list.
            people = set(state.get(key, {}).get("action_ids", {}))
        elif state["meta:p3"]["parameter_version"] == LEGACY_VERSION:
            people = set(meeting["participants"])
        else:
            people = {meeting["initiator"], *meeting["statements"]}
        for person in people:
            for peer in people - {person}:
                if meeting["actual_s"] or meeting["initiator"] in (person, peer):
                    expected[person, "contact:" + peer] = 3 if meeting["actual_s"] else -2
    return expected


def check_withdrawal(
    event: dict, previous: dict, meeting: dict, changes: dict, state: dict, active: dict
) -> bool:
    old_actions, new_actions = previous["action_ids"], meeting["action_ids"]
    removed = old_actions.keys() - new_actions.keys()
    if (
        not removed
        or not removed <= set(meeting.get("optional_participants", []))
        or new_actions != {a: i for a, i in old_actions.items() if a not in removed}
    ):
        return False
    for actor in removed:
        contact = "meta:contacts:" + actor
        if changes.get(contact, state[contact])["slot"] == meeting["interaction_id"]:
            return False
        act_id = old_actions[actor]
        if event["event_type"] in {"ActionInterrupted", "ActionCompleted", "ActionCancelled"}:
            if event["payload"].get("action_id") != act_id or changes.get("action:" + act_id, {}).get(
                "status"
            ) not in {"interrupted", "completed", "cancelled"}:
                return False
        elif event["event_type"] == "InteractionTransition" and event["sim_time_s"] == meeting["start_s"]:
            primary = active.get("action:" + act_id, {})
            if (
                state["agent:" + actor]["active_action_id"] == act_id
                and state[contact]["slot"] == meeting["interaction_id"]
                and primary.get("activity") in COMPATIBLE
                and primary["end_s"] >= meeting["start_s"] + meeting["duration_s"]
                and (
                    meeting["medium"] == "remote"
                    or actor in state["location:" + meeting["location_id"]]["occupants"]
                )
            ):
                return False
        else:
            return False
    return True


def inspect(event: dict, changes: dict, state: dict, active: dict, fail: Callable) -> None:
    if state["meta:p3"]["subsidy"] or event["event_type"] in {"SubsidyPaid", "SubsidyApplicationDecided"}:
        from .p3_grants import audit_grants

        audit_grants(event, changes, state, active, fail)
    now, kind, payload = event["sim_time_s"], event["event_type"], event["payload"]
    expected_awards = contact_evidence(changes, state) if state["meta:p3"]["learning"] else {}
    actual_awards = {}
    for key, new in changes.items():
        if key == "meta:p3":
            fail("P3_PARAMETERS_CHANGED", key)
        old = state.get(key)
        if key.startswith("interaction:"):
            if new is None:
                fail("INTERACTION_REMOVED", key)
                continue
            status = new["status"]
            previous = old["status"] if old else None
            allowed = {
                None: {"awaiting_responses"},
                "awaiting_responses": {"awaiting_responses", "agreed", "rejected", "expired"},
                "agreed": {"reserved", "cancelled", "expired"},
                "reserved": {"started", "cancelled"},
                "started": {"completed", "interrupted"},
            }
            withdrawal = bool(
                old
                and previous == "reserved"
                and status in {"reserved", "started", "cancelled"}
                and check_withdrawal(event, old, new, changes, state, active)
            )
            if status not in allowed.get(previous, set()) and not withdrawal:
                fail("INTERACTION_TRANSITION", key)
            if old and any(
                old[k] != new[k]
                for k in ("initiator", "participants", "medium", "location_id", "duration_s", "fee_minor")
            ):
                fail("INTERACTION_TERMS", key)
            residents = new["participants"]
            first = residents[0]
            shares = {
                person: state["meta:p3"]["honorarium_minor"]
                if state["agent:" + first]["account_id"] != state["agent:" + person]["account_id"]
                else 0
                for person in residents
            }
            if sum(shares.values()) != new["fee_minor"] or new.get("resource_shares", shares) != shares:
                fail("INTERACTION_PRICE", key)
            if "required_participants" in new:
                settings = state["meta:p3"]
                group_keys = (
                    "required_participants",
                    "optional_participants",
                    "resource_shares",
                    "time_window",
                    "activity_code",
                )
                if (
                    len(new["required_participants"]) != settings.get("required_participants", 2)
                    or len(new["optional_participants"]) > settings.get("optional_participants", 0)
                    or (old and any(old.get(field) != new[field] for field in group_keys))
                    or (
                        not old
                        and any(a not in state["meta:contacts:" + first]["neighbors"] for a in residents[1:])
                    )
                ):
                    fail("INTERACTION_TERMS", key)
            if kind == "InteractionResponse" and old:
                actor, answer = payload["respondent"], payload["answer"]
                expected = dict(old["confirmations"])
                if answer == "accept":
                    expected[actor] = old["proposal_version"]
                if answer == "counter":
                    expected.clear()
                required = set(old.get("required_participants", old["participants"]))
                expected_statements = (
                    {} if answer == "counter" else old["statements"] | {actor: payload["support"]}
                )
                if answer == "decline" and actor in required:
                    expected_status = "rejected"
                elif required <= expected.keys() and set(expected_statements) == set(residents):
                    expected_status = "agreed"
                else:
                    expected_status = "awaiting_responses"
                if status != expected_status or answer not in {"accept", "decline", "counter"}:
                    fail("INTERACTION_RESPONSE_OUTCOME", key)
                shift = (
                    payload.get("counter_start_s", old["start_s"] + 60) - old["start_s"]
                    if answer == "counter"
                    else 0
                )
                if (
                    actor not in new["participants"]
                    or actor in old["statements"]
                    or new["statements"] != expected_statements
                    or new["start_s"] != old["start_s"] + shift
                    or new["expires_s"] != old["expires_s"] + shift
                    or payload["proposal_version"] != old["proposal_version"]
                    or new["proposal_version"] != old["proposal_version"] + int(answer == "counter")
                    or new["confirmations"] != expected
                    or now >= old["expires_s"]
                ):
                    fail("INTERACTION_CONSENT", key)
            elif new["confirmations"] != (old["confirmations"] if old else {}):
                fail("INTERACTION_CONSENT", key)
            if (
                kind != "InteractionResponse"
                and old
                and any(new[k] != old[k] for k in ("proposal_version", "start_s", "expires_s", "statements"))
            ):
                fail("INTERACTION_TERMS", key)
            if (
                status == "agreed"
                and kind != "InteractionResponse"
                and (
                    not old
                    or now != new["expires_s"]
                    or "required_participants" not in new
                    or not set(new["required_participants"]) <= new["confirmations"].keys()
                )
            ):
                fail("INTERACTION_DEADLINE", key)
            if status == "expired" and now < new["expires_s"]:
                fail("INTERACTION_DEADLINE", key)
            if status in {"reserved", "started"}:
                for actor in new["action_ids"]:
                    action = active.get("action:" + new["action_ids"][actor], {})
                    contact_key = "meta:contacts:" + actor
                    slot = state[contact_key]["slot"]
                    if (
                        slot != (None if previous == "agreed" else new["interaction_id"])
                        or changes.get(contact_key, state[contact_key])["slot"] != new["interaction_id"]
                        or action.get("agent_id") != actor
                        or action.get("activity") not in COMPATIBLE
                        or action["end_s"] < new["start_s"] + new["duration_s"]
                        or state["agent:" + actor]["active_action_id"] != action.get("action_id")
                        or (
                            new["medium"] == "in_person"
                            and actor not in state["location:" + new["location_id"]]["occupants"]
                        )
                    ):
                        fail("INTERACTION_ATTENDANCE_RESOURCE", key)
                if status == "started" and now != new["start_s"]:
                    fail("INTERACTION_TIME", key)
            if (
                old
                and previous in {"reserved", "started"}
                and old["action_ids"] != new["action_ids"]
                and not withdrawal
            ):
                fail("INTERACTION_SUBSTITUTED_ACTION", key)
            if status in {"completed", "interrupted"}:
                actual = now - new["start_s"]
                if actual > 0:
                    people = old["action_ids"].keys() if old else set()
                    for person in people:
                        required_keys = {f"relation:{person}:{peer}" for peer in people - {person}}
                        required_keys.add(f"memory:{person}:{new['interaction_id']}")
                        for witness_key in required_keys:
                            if not changes.get(witness_key):
                                fail("MISSING_SOCIAL_EVIDENCE", witness_key)
                if new["actual_s"] != actual or (status == "completed" and actual != new["duration_s"]):
                    fail("INTERACTION_DURATION", key)
            if status in {"completed", "interrupted", "cancelled", "expired", "rejected"}:
                for actor in new["participants"]:
                    contact_key = "meta:contacts:" + actor
                    if changes.get(contact_key, state[contact_key])["slot"] == new["interaction_id"]:
                        fail("INTERACTION_SLOT_LEAK", key)
        elif key.startswith(("relation:", "memory:")):
            meeting = changes.get("interaction:" + new["source"]) if new else None
            if (
                not meeting
                or not meeting["actual_s"]
                or new["actor"] == new["peer"]
                or not {new["actor"], new["peer"]} <= meeting["action_ids"].keys()
            ):
                fail("UNOBSERVED_INTERACTION", key)
            elif key.startswith("memory:") and (
                old
                or new["actual_s"] != meeting["actual_s"]
                or new["time_s"] != now
                or set(new.get("peers", [new["peer"]])) != meeting["action_ids"].keys() - {new["actor"]}
            ):
                fail("SOCIAL_MEMORY_EVIDENCE", key)
            elif key.startswith("relation:"):
                departing_action = active.get("action:" + payload.get("action_id", ""), {})
                departed = (
                    meeting["status"] == "interrupted" and departing_action.get("agent_id") == new["peer"]
                )
                prior = old or {"trust": 50, "closeness": 0, "reciprocity": 0, "conflict": 0}
                values = {
                    "trust": max(
                        0, min(100, prior["trust"] + int(meeting["status"] == "completed") - int(departed))
                    ),
                    "closeness": min(100, prior["closeness"] + 1),
                    "reciprocity": min(100, prior["reciprocity"] + int(new["peer"] == meeting["initiator"])),
                    "conflict": min(100, prior["conflict"] + int(departed)),
                    "last_s": now,
                }
                if any(new[field] != value for field, value in values.items()):
                    fail("RELATION_DELTA", key)
        elif key.startswith("meta:habits:") and old:
            if new is None:
                fail("LEARNING_STATE_REMOVED", key)
                continue
            if kind == "DayBoundary":
                totals: Counter = Counter()
                for item in old["pending"].values():
                    totals[item["label"]] += item["reward"]
                scores = dict(old["scores"])
                limit = state["meta:p3"]["daily_limit"]
                for label, reward in totals.items():
                    scores[label] = max(-90, min(90, scores.get(label, 0) + max(-limit, min(limit, reward))))
                entry = payload.get("learning_updates", {}).get(old["agent_id"], {})
                if (
                    entry.get("evidence") != old["pending"]
                    or entry.get("after") != scores
                    or entry.get("before") != old["scores"]
                    or new["scores"] != scores
                    or new["pending"]
                    or new["closed_day"] != old["closed_day"] + 1
                ):
                    fail("UNATTRIBUTED_LEARNING", key)
            else:
                if (
                    old["scores"] != new["scores"]
                    or old["closed_day"] != new["closed_day"]
                    or any(new["pending"].get(k) != v for k, v in old["pending"].items())
                ):
                    fail("UNATTRIBUTED_LEARNING", key)
                for index in new["pending"].keys() - old["pending"].keys():
                    item = new["pending"][index]
                    actor = old["agent_id"]
                    if item["label"].startswith("route:"):
                        if kind == "ActionCompleted":
                            action = active.get("action:" + payload.get("action_id", ""), {})
                            valid = (
                                action.get("agent_id") == actor
                                and item["label"] == "route:" + str(action.get("route_id"))
                                and item["reward"] == 1
                            )
                        else:
                            queued = state.get("queue:start:" + actor, {})
                            valid = (
                                kind == "ActionRejected"
                                and payload.get("agent_id") == actor
                                and item["label"] == "route:" + str(queued.get("intent", {}).get("route_id"))
                                and item["reward"] == -5
                            )
                    else:
                        pair = actor, item["label"]
                        actual_awards[pair] = item["reward"]
                        valid = expected_awards.get(pair) == item["reward"]
                    if item["source"] != event["event_id"] or not valid:
                        fail("UNOBSERVED_LEARNING", key)

    for pair in expected_awards.keys() - actual_awards.keys():
        fail("MISSING_CONTACT_LEARNING", "meta:habits:" + pair[0])
