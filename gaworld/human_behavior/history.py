"""Independent streaming audit of executed history, not just final snapshots."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator

from .contracts import HBEError


def audit_history(events: Iterable[dict]) -> list[dict]:
    errors: list[dict] = []
    for _ in audited_events(events, errors):
        pass
    return errors


def audited_events(events: Iterable[dict], errors: list[dict]) -> Iterator[dict]:
    """Pass each independently audited record to a downstream consumer."""
    try:
        yield from _audit(events, errors)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise HBEError("VALIDATION_ERROR", "history validator received malformed execution evidence") from exc


def _audit(events: Iterable[dict], errors: list[dict]) -> Iterator[dict]:
    state: dict[str, dict] = {}
    active: dict[str, dict] = {}
    paid: dict[str, dict] = {}
    old: dict | None
    for event in events:
        changes = {d["entity_id"]: d["value"] for d in event["state_deltas"]}
        now = event["sim_time_s"]

        def fail(code: str, entity: str, event_id: str = event["event_id"], when: int = now) -> None:
            errors.append({"code": code, "entity": entity, "event_id": event_id, "sim_time_s": when})

        if "meta:p3" in state:
            from .p3_audit import inspect

            inspect(event, changes, state, active, fail)
            if "meta:institution:policy" in state:
                from .institutions import audit as audit_institutions

                audit_institutions(event, changes, state, fail)
        if event["commit_index"] > 1:
            money = sum(
                value["balance_minor"] - state.get(key, {}).get("balance_minor", 0)
                for key, value in changes.items()
                if key.startswith("account:") and value is not None
            )
            money -= sum(
                state[key]["balance_minor"]
                for key, value in changes.items()
                if key.startswith("account:") and value is None
            )
            if money:
                fail("TRANSACTION_MONEY_CONSERVATION", "accounts")
            authorized: dict[str, list[int]] = defaultdict(lambda: [0, 0])
            for action_key, action in changes.items():
                if not action_key.startswith("action:") or action is None:
                    continue
                prior = active.get(action_key) or paid.get(action_key)
                if prior is None and action["status"] != "started":
                    continue
                prior = prior or {
                    "cost_paid": 0,
                    "reward_paid": 0,
                    "total_cost": 0,
                    "total_reward": 0,
                    "status": "absent",
                }
                refund = action.get("refunded_minor", 0) - prior.get("refunded_minor", 0)
                if refund and (
                    event["event_type"] != "RefundIssued"
                    or event["payload"].get("refund")
                    != {"action_id": action["action_id"], "amount_minor": refund}
                    or refund < 0
                ):
                    fail("UNAUTHORIZED_REFUND", action_key)
                cost = action["cost_paid"] - prior["cost_paid"] - refund
                reward = action["reward_paid"] - prior["reward_paid"]
                authorized[action["account_key"]][0] += reward - cost
                authorized[action["external_key"]][0] += cost - reward
                for field, paid_field, account_key in (
                    ("total_cost", "cost_paid", "account_key"),
                    ("total_reward", "reward_paid", "external_key"),
                ):
                    old_reserved = prior[field] - prior[paid_field] if prior["status"] == "started" else 0
                    new_reserved = action[field] - action[paid_field] if action["status"] == "started" else 0
                    authorized[action[account_key]][1] += new_reserved - old_reserved
            if "meta:p3" in state:
                for key, meeting in changes.items():
                    if key.startswith("interaction:") and meeting:
                        prior_meeting = state.get(key, {})
                        payer = "account:" + state["agent:" + meeting["initiator"]]["account_id"]
                        paid_delta = meeting["paid_minor"] - prior_meeting.get("paid_minor", 0)
                        authorized[payer][0] -= paid_delta
                        if paid_delta:
                            shares = meeting.get("resource_shares") or {
                                meeting["participants"][1]: meeting["fee_minor"]
                            }
                            for person in meeting["action_ids"]:
                                payee = "account:" + state["agent:" + person]["account_id"]
                                authorized[payee][0] += shares.get(person, 0)
                        authorized[payer][1] += meeting["held_minor"] - prior_meeting.get("held_minor", 0)
            if event["event_type"] == "SubsidyPaid":
                hid = event["payload"].get("household_id")
                grant = state.get(f"meta:grant:{hid}", {})
                household = state.get(f"household:{hid}", {})
                amount = event["payload"].get("amount_minor")
                if (
                    not grant
                    or not household
                    or grant["account_id"] != household["shared_account_id"]
                    or not grant["eligible"]
                    or (
                        grant.get("eligibility_rule") != "all_households"
                        and not household["care_obligations"]
                    )
                    or grant["paid_minor"]
                    or (
                        grant.get("delivery") == "application"
                        and (grant.get("decision") or {}).get("choice") != "apply"
                    )
                    or amount != grant["amount_minor"]
                    or not grant["opens_s"] <= now < grant["expires_s"]
                    or (changes.get(f"meta:grant:{hid}") or {}).get("paid_minor") != amount
                ):
                    fail("UNAUTHORIZED_SUBSIDY", hid)
                else:
                    authorized["account:external"][0] -= amount
                    authorized["account:" + household["shared_account_id"]][0] += amount
            for account_key in set(authorized) | {k for k in changes if k.startswith("account:")}:
                old = state.get(account_key, {"balance_minor": 0, "reserved_minor": 0})
                new = changes.get(account_key, old) or {"balance_minor": 0, "reserved_minor": 0}
                actual = [new[f] - old[f] for f in ("balance_minor", "reserved_minor")]
                if actual != authorized[account_key]:
                    fail("UNAUTHORIZED_ACCOUNT_DELTA", account_key)
        for key, value in changes.items():
            if value is None:
                continue
            if key.startswith("account:") and (
                value["reserved_minor"] < 0
                or value["balance_minor"] + value["credit_limit_minor"] < value["reserved_minor"]
            ):
                fail("HISTORICAL_BUDGET", key)
            if (
                key.startswith("location:")
                and len(value["occupants"]) + len(value["incoming"]) > value["capacity"]
            ):
                fail("HISTORICAL_CAPACITY", key)
            if key.startswith("agent:") and key in state:
                old = state[key]
                if value["location_id"] != old["location_id"]:
                    action_id = value.get("active_action_id") or old.get("active_action_id")
                    action = changes.get(f"action:{action_id}")
                    if not action or action["activity"] != "commute":
                        fail("PHYSICAL_CONTINUITY", key)
                    elif action["status"] == "started":
                        if (
                            value["location_id"] != f"edge:{action['route_id']}"
                            or old["location_id"] != action["origin"]
                        ):
                            fail("PHYSICAL_CONTINUITY", key)
                    elif action["status"] == "completed":
                        if (
                            old["location_id"] != f"edge:{action['route_id']}"
                            or value["location_id"] != action["destination"]
                            or now != action["end_s"]
                        ):
                            fail("PHYSICAL_CONTINUITY", key)
                    else:
                        fail("PHYSICAL_CONTINUITY", key)
            if key.startswith("action:"):
                old = active.get(key) or paid.get(key)
                if old is None and value["status"] == "started":
                    agent = state[f"agent:{value['agent_id']}"]
                    if (
                        value["account_key"] != f"account:{agent['account_id']}"
                        or value["external_key"] != f"account:{state['meta:rules']['external_account_id']}"
                    ):
                        fail("ACCOUNT_OWNERSHIP", key)
                    if agent["active_action_id"] is not None:
                        fail("OVERLAPPING_ACTION", key)
                    if value["start_s"] != now or value["origin"] != agent["location_id"]:
                        fail("ACTION_ORIGIN_TIME", key)
                    if value["activity"] == "commute":
                        edge = state[f"edge:{value['route_id']}"]
                        if (
                            not edge["open"]
                            or edge["from_id"] != value["origin"]
                            or edge["to_id"] != value["destination"]
                            or edge["duration_s"] != value["end_s"] - now
                        ):
                            fail("TRAVEL_RULE", key)
                        definition = {"cost_minor": edge["fare_minor"]}
                        destination = changes[f"location:{value['destination']}"]
                        if destination["incoming"].get(value["action_id"]) != value["agent_id"]:
                            fail("RESERVATION_OWNER", key)
                    else:
                        definition = state["meta:rules"]["activities"][value["activity"]]
                        if value["origin"] != value["destination"]:
                            fail("ACTION_LOCATION", key)
                        location = state[f"location:{value['origin']}"]
                        if location["type"] not in definition["locations"]:
                            fail("ACTIVITY_LOCATION", key)
                        if (
                            value["activity"] != "wait"
                            and location["type"] != "home"
                            and not any(
                                a <= now % 86400 and now % 86400 + value["end_s"] - now <= b
                                for a, b in location.get("opening_windows", [[0, 86400]])
                            )
                        ):
                            fail("OPENING_WINDOW", key)
                    duration = value["end_s"] - value["start_s"]
                    if (
                        value["total_cost"]
                        != definition.get("cost_minor", 0)
                        + definition.get("cost_per_hour_minor", 0) * duration // 3600
                        or value["total_reward"]
                        != definition.get("reward_minor", 0)
                        + definition.get("wage_per_hour_minor", 0) * duration // 3600
                    ):
                        fail("PRICE_OR_REWARD", key)
                    destination = state[f"location:{value['destination']}"]
                    if (
                        destination["type"] == "home"
                        and agent.get("home_id", value["destination"]) != value["destination"]
                    ):
                        fail("HOME_PERMISSION", key)
                    if value["activity"] == "work_or_study" and agent.get("occupation", "worker") != "worker":
                        fail("ROLE_PERMISSION", key)
                elif old is not None:
                    for field in (
                        "agent_id",
                        "activity",
                        "start_s",
                        "end_s",
                        "origin",
                        "destination",
                        "route_id",
                        "total_cost",
                        "total_reward",
                        "start_cost",
                        "cost_per_hour_minor",
                        "wage_per_hour_minor",
                        "completion_reward",
                        "account_key",
                        "external_key",
                    ):
                        if value[field] != old[field]:
                            fail("ACTION_TERMS_CHANGED", key)
                    if old["status"] != "started" and value["status"] != old["status"]:
                        fail("TERMINAL_ACTION_REOPENED", key)
                    if value["settled_until_s"] < old["settled_until_s"]:
                        fail("DUPLICATE_INTEGRATION", key)
                    elapsed = value["settled_until_s"] - value["start_s"]
                    cost = value["start_cost"] + elapsed * value["cost_per_hour_minor"] // 3600
                    reward = elapsed * value["wage_per_hour_minor"] // 3600 + (
                        value["completion_reward"] if value["status"] == "completed" else 0
                    )
                    if (value["cost_paid"], value["reward_paid"]) != (cost, reward):
                        fail("SETTLEMENT_AMOUNT", key)
            if key.startswith("episode:"):
                delta = next(d for d in event["state_deltas"] if d["entity_id"] == key)
                action = changes.get(f"action:{value['action_id']}") or active.get(
                    f"action:{value['action_id']}"
                )
                if delta["before_hash"] is not None:
                    fail("IMMUTABLE_EPISODE_CHANGED", key)
                if (
                    action is None
                    or value["activity"] != action["activity"]
                    or value["agent_id"] != action["agent_id"]
                    or not action["start_s"] <= value["start_s"] < value["end_s"] <= action["end_s"]
                ):
                    fail("EPISODE_ACTION", key)
        for key, value in changes.items():
            if key.startswith("action:"):
                if value is not None and value["cost_paid"] > 0:
                    paid[key] = value
                if value is not None and value["status"] == "started":
                    active[key] = value
                else:
                    active.pop(key, None)
            elif (
                key.partition(":")[0] in {"agent", "account", "location", "edge", "household"}
                or key in {"meta:rules", "meta:p3"}
                or key.startswith(
                    (
                        "meta:institution:",
                        "meta:norm:",
                        "meta:forum:",
                        "meta:grant:",
                        "meta:habits:",
                        "meta:contacts:",
                        "interaction:",
                    )
                )
                or ("meta:p3" in state and key.startswith(("queue:start:", "memory:", "relation:")))
            ):
                if value is None:
                    state.pop(key, None)
                else:
                    state[key] = value
        yield event
