"""Storage and replay field contracts for opted-in P3 entities."""

from .contracts import HBEError, identifier, integer
from .p3 import LEGACY_VERSION, PHASES, TERMINAL, VERSION
from .schemas import _boolean, _enum, _fields, _ids


def validate(key: str, v: dict) -> None:
    if key == "meta:p3":
        _fields(
            v,
            "parameter_version social learning subsidy invitation_cap daily_limit meeting_duration_s honorarium_minor",
            "required_participants optional_participants",
            metadata=True,
        )
        _enum(v["parameter_version"], {VERSION, LEGACY_VERSION}, "P3 version")
        if v["parameter_version"] == LEGACY_VERSION and v.keys() & {
            "required_participants",
            "optional_participants",
        }:
            raise HBEError("CONFIG_INVALID", "group mechanism requires P3 v2")
        for k in ("social", "learning", "subsidy"):
            _boolean(v[k], k)
        if ("required_participants" in v or "optional_participants" in v) and integer(
            v.get("required_participants"), "required participants", 2
        ) + integer(v.get("optional_participants"), "optional participants") > 8:
            raise HBEError("CONFIG_INVALID", "invitation cohort")
        integer(v["honorarium_minor"], "honorarium")
        integer(v["invitation_cap"], "invitation cap")
        if v["daily_limit"] != 10 or v["meeting_duration_s"] != 300:
            raise HBEError("CONFIG_INVALID", "unregistered P3 parameters")
    elif key.startswith("meta:contacts:"):
        _fields(v, "neighbors slot recent_sources", metadata=True)
        _ids(v["neighbors"], "known contacts")
        _ids(v["recent_sources"], "recent memories")
        if len(v["recent_sources"]) > 4:
            raise HBEError("CONFIG_INVALID", "social retrieval limit")
        if key.removeprefix("meta:contacts:") in v["neighbors"]:
            raise HBEError("CONFIG_INVALID", "self contact")
        if v["slot"] is not None:
            identifier(v["slot"], "slot")
    elif key.startswith("meta:grant:"):
        _fields(
            v,
            "household_id account_id eligible amount_minor opens_s expires_s paid_minor used_minor allocations",
            "delivery representative decision eligibility_rule",
            metadata=True,
        )
        if "eligibility_rule" in v and (v["eligibility_rule"] != "all_households" or not v["eligible"]):
            raise HBEError("CONFIG_INVALID", "universal grant eligibility")
        if any(k in v for k in ("delivery", "representative", "decision")):
            if not {"delivery", "representative", "decision"} <= v.keys() or v["delivery"] != "application":
                raise HBEError("CONFIG_INVALID", "grant application terms")
            identifier(v["representative"], "household representative")
            if v["decision"] is not None:
                from .p3_grants import APPLICATION_EFFORT, RULE

                d = v["decision"]
                _fields(d, "rule actor time_s action_id activity offered_minor opportunity_cost_minor choice")
                integer(d["time_s"], "application timestamp")
                if (
                    not v["eligible"]
                    or d["rule"] != RULE
                    or d["actor"] != v["representative"]
                    or d["activity"] not in APPLICATION_EFFORT
                    or d["offered_minor"] != v["amount_minor"]
                    or d["choice"] not in {"apply", "decline"}
                    or not v["opens_s"] <= d["time_s"] < v["expires_s"]
                    or d["opportunity_cost_minor"] != APPLICATION_EFFORT[d["activity"]]
                ):
                    raise HBEError("CONFIG_INVALID", "invalid household application decision")
                if d["action_id"] is not None:
                    identifier(d["action_id"], "observed action")
            if v["paid_minor"] and (v["decision"] or {}).get("choice") != "apply":
                raise HBEError("CONFIG_INVALID", "subsidy paid without application")
        _boolean(v["eligible"], "eligible")
        for k in ("amount_minor", "opens_s", "expires_s", "paid_minor", "used_minor"):
            integer(v[k], k)
        if (
            not isinstance(v["allocations"], dict)
            or sum(integer(n, "allocation") for n in v["allocations"].values()) != v["used_minor"]
        ):
            raise HBEError("CONFIG_INVALID", "grant allocation ledger")
        if (
            key != "meta:grant:" + v["household_id"]
            or v["opens_s"] >= v["expires_s"]
            or v["paid_minor"] not in (0, v["amount_minor"])
            or v["used_minor"] > v["paid_minor"]
        ):
            raise HBEError("CONFIG_INVALID", "grant terms")
    elif key.startswith("meta:habits:"):
        _fields(v, "agent_id pending scores closed_day", metadata=True)
        integer(v["closed_day"], "closed day", -1)
        if (
            key != "meta:habits:" + v["agent_id"]
            or not isinstance(v["pending"], dict)
            or not isinstance(v["scores"], dict)
        ):
            raise HBEError("CONFIG_INVALID", "habit state")
        for score in v["scores"].values():
            if integer(score, "learned weight", -90) > 90:
                raise HBEError("CONFIG_INVALID", "learned weight")
        for k, experience in v["pending"].items():
            _fields(experience, "source label reward")
            if k != experience["source"] + "|" + experience["label"] or experience["reward"] not in (
                -5,
                -2,
                1,
                3,
            ):
                raise HBEError("CONFIG_INVALID", "experience")
    elif key.startswith("interaction:"):
        _fields(
            v,
            "interaction_id initiator participants fee_minor held_minor paid_minor medium location_id start_s duration_s expires_s proposal_version status statements confirmations action_ids actual_s reason",
            "required_participants optional_participants resource_shares time_window activity_code",
            metadata=True,
        )
        _ids(v["participants"], "participants")
        _enum(v["medium"], {"in_person", "remote"}, "medium")
        _enum(v["status"], TERMINAL | {"awaiting_responses", "agreed", "reserved", "started"}, "status")
        for k in ("start_s", "duration_s", "expires_s", "proposal_version", "actual_s"):
            integer(v[k], k, 1 if k in {"duration_s", "proposal_version"} else 0)
        for name in ("fee_minor", "held_minor", "paid_minor"):
            integer(v[name], name)
        people = set(v["participants"])
        required = people
        group_fields = {
            "required_participants",
            "optional_participants",
            "resource_shares",
            "activity_code",
            "time_window",
        }
        fee = v["fee_minor"]
        if group_fields & v.keys():
            if not group_fields <= v.keys():
                raise HBEError("CONFIG_INVALID", "incomplete group proposal")
            _ids(v["required_participants"], "required participants")
            _ids(v["optional_participants"], "optional participants")
            required = set(v["required_participants"])
            shares, window = v["resource_shares"], v["time_window"]
            if (
                not 2 <= len(required) <= len(people) <= 8
                or v["participants"] != v["required_participants"] + v["optional_participants"]
                or not isinstance(shares, dict)
                or set(shares) != people
                or shares.get(v["initiator"]) != 0
                or sum(integer(amount, "promised share") for amount in shares.values()) != fee
                or v["activity_code"] != "community_consultation"
                or not isinstance(window, list)
                or len(window) != 2
                or not integer(window[0], "earliest start")
                <= v["start_s"]
                <= integer(window[1], "latest start")
            ):
                raise HBEError("CONFIG_INVALID", "group proposal terms")
        elif len(people) != 2:
            raise HBEError("CONFIG_INVALID", "bilateral invitation")
        if not isinstance(v["action_ids"], dict) or not v["action_ids"].keys() <= people:
            raise HBEError("CONFIG_INVALID", "invalid booked actors")
        if "resource_shares" in v:
            fee = sum(v["resource_shares"][a] for a in v["action_ids"])
        if (
            v["held_minor"] != (fee if v["status"] in {"reserved", "started"} else 0)
            or v["paid_minor"] != (fee if v["status"] == "completed" else 0)
            or not v["participants"]
            or v["initiator"] != v["participants"][0]
        ):
            raise HBEError("CONFIG_INVALID", "meeting payment authorization")
        if (
            key != "interaction:" + v["interaction_id"]
            or v["initiator"] not in people
            or (v["medium"] == "remote") != (v["location_id"] is None)
            or v["actual_s"] > v["duration_s"]
            or v["expires_s"] > v["start_s"]
        ):
            raise HBEError("CONFIG_INVALID", "meeting terms")
        for k in ("confirmations", "statements", "action_ids"):
            if not isinstance(v[k], dict) or not set(v[k]) <= people:
                raise HBEError("CONFIG_INVALID", "unknown participant")
        for value in v["statements"].values():
            _boolean(value, "support")
        if any(type(r) is not int or r != v["proposal_version"] for r in v["confirmations"].values()):
            raise HBEError("CONFIG_INVALID", "stale confirmation")
        if (
            v["status"] in {"agreed", "reserved", "started", "completed", "interrupted"}
            and not required <= v["confirmations"].keys()
        ):
            raise HBEError("CONFIG_INVALID", "missing consent")
        if (
            v["status"] in {"reserved", "started", "completed", "interrupted"}
            and not required <= v["action_ids"].keys() <= v["confirmations"].keys()
        ):
            raise HBEError("CONFIG_INVALID", "missing attendance resources")
        if v["actual_s"] and v["status"] not in {"interrupted", "completed"}:
            raise HBEError("CONFIG_INVALID", "unearned joint episode")
    elif key.startswith("relation:"):
        _fields(v, "actor peer trust closeness reciprocity conflict last_s source", metadata=True)
        integer(v["last_s"], "last interaction time")
        if (
            any(integer(v[k], k) > 100 for k in ("trust", "closeness", "reciprocity", "conflict"))
            or key != f"relation:{v['actor']}:{v['peer']}"
        ):
            raise HBEError("CONFIG_INVALID", "relation")
    elif key.startswith("memory:"):
        _fields(v, "actor peer source time_s actual_s interpretation", "peers", metadata=True)
        if "peers" in v:
            _ids(v["peers"], "witnessed peers")
            if not v["peers"] or v["peer"] != v["peers"][0] or v["actor"] in v["peers"]:
                raise HBEError("CONFIG_INVALID", "invalid witnessed peer group")
        integer(v["time_s"], "time")
        integer(v["actual_s"], "duration", 1)
        if key != f"memory:{v['actor']}:{v['source']}" or v["interpretation"] != "shared_time":
            raise HBEError("CONFIG_INVALID", "social memory")
    else:
        raise HBEError("SCHEMA_UNSUPPORTED", key)


def queue(v: dict) -> None:
    _enum(v["op"], set(PHASES), "P3 operation")
    identifier(v["subject"], "subject")
    integer(v["revision"], "proposal version", 1)
    if v["op"] in {"invite", "reply", "norm_notice"}:
        identifier(v["actor"], "participant")
    elif v["actor"] != "":
        raise HBEError("CONFIG_INVALID", "unexpected actor")
