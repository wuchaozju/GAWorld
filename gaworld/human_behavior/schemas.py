"""Strict contracts for the implemented execution slice, not future subsystems."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from .contracts import ACTIVITIES, ActionIntent, HBEError, digest, identifier, integer

SCHEMA_CONTRACT = "hbe-execution-contracts-v1"
LOCATIONS = {"home", "work", "shop", "public"}
STATUSES = {"started", "completed", "interrupted", "cancelled"}


def _fail(detail: str) -> None:
    raise HBEError("CONFIG_INVALID", detail)


def _fields(value: Any, required: str, optional: str = "", *, metadata: bool = False) -> None:
    required_keys = set(required.split())
    allowed = required_keys | set(optional.split())
    if metadata:
        allowed |= {"schema_version", "version"}
    if not isinstance(value, dict) or not required_keys <= value.keys() or value.keys() - allowed:
        _fail(f"fields must include {sorted(required_keys)} and stay within {sorted(allowed)}")


def _enum(value: Any, choices: Iterable[str], name: str) -> None:
    if not isinstance(value, str) or value not in choices:
        _fail(f"{name}: unsupported value")


def _boolean(value: Any, name: str) -> None:
    if type(value) is not bool:
        _fail(f"{name}: expected boolean")


def _ids(value: Any, name: str) -> None:
    if not isinstance(value, list):
        _fail(f"{name}: expected ID list")
    for item in value:
        identifier(item, name)
    if len(set(value)) != len(value):
        _fail(f"{name}: duplicate ID")


def _hash(value: Any, name: str) -> None:
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        _fail(f"{name}: expected SHA256 hex")


def _coordinates(value: dict) -> None:
    for field in ("time_s", "microstep", "phase", "sequence"):
        integer(value.get(field), field)
    if value["phase"] > 4:
        _fail("phase: expected 0..4")


def _queue(value: dict) -> None:
    required = {
        "p3": "op subject revision actor",
        "needs_check": "agent_id",
        "resume": "intent recovery_id",
        "day_settle": "agent_id",
        "day_boundary": "day_index",
        "day_projection": "day_index",
        "complete": "action_id",
        "external": "edge_id open",
        "decision": "agent_id",
        "start": "intent observation_hash urgency waiting_since_s fairness_version",
    }
    _enum(value.get("kind"), required, "queue kind")
    kind = value["kind"]
    _fields(
        value,
        "kind time_s microstep phase sequence " + required[kind],
        "causation_event_id retry_count",
        metadata=True,
    )
    if "causation_event_id" in value:
        identifier(value["causation_event_id"], "causation_event_id")
    if "retry_count" in value:
        integer(value["retry_count"], "retry_count")
    _coordinates(value)
    if kind == "p3":
        from .p3_schema import PHASES, queue

        queue(value)
        if value["phase"] != PHASES[value["op"]]:
            _fail("P3 event phase")
        return
    if (
        value["phase"]
        != {
            "needs_check": 1,
            "complete": 0,
            "external": 1,
            "decision": 2,
            "start": 3,
            "resume": 2,
            "day_settle": 0,
            "day_boundary": 0,
            "day_projection": 4,
        }[kind]
    ):
        _fail("queue kind and phase disagree")
    if "day_index" in value:
        integer(value["day_index"], "day_index")
    for name in ("action_id", "edge_id", "agent_id"):
        if name in value:
            identifier(value[name], name)
    if kind == "external":
        _boolean(value["open"], "open")
    if kind == "resume":
        ActionIntent.from_record(value["intent"])
        identifier(value["recovery_id"], "recovery_id")
    if kind == "start":
        intent = ActionIntent.from_record(value["intent"])
        integer(value["urgency"], "urgency")
        integer(value["waiting_since_s"], "waiting_since_s")
        if value["urgency"] != intent.urgency or value["waiting_since_s"] > value["time_s"]:
            _fail("start priority/waiting origin is inconsistent")
        _hash(value["observation_hash"], "observation_hash")
        _enum(value["fairness_version"], {"hbe-fairness-v1"}, "fairness_version")


def _agent(key: str, value: dict) -> None:
    _fields(
        value,
        "agent_id location_id account_id active_action_id",
        "source_agent_id home_id work_id household_id occupation age_years wake_s care_obligation provenance waiting_since_s work_weekdays",
        metadata=True,
    )
    if value["agent_id"] != key.removeprefix("agent:"):
        _fail("agent ID differs from entity key")
    for field in ("agent_id", "location_id", "account_id", "home_id", "work_id", "household_id"):
        if field in value:
            identifier(value[field], field)
    if value["active_action_id"] is not None:
        identifier(value["active_action_id"], "active_action_id")
    for field in ("source_agent_id", "age_years", "wake_s", "waiting_since_s"):
        if field in value and not (field == "waiting_since_s" and value[field] is None):
            if field == "source_agent_id" and isinstance(value[field], str):
                identifier(value[field], field)
            else:
                integer(value[field], field)
    if "work_weekdays" in value:
        if not isinstance(value["work_weekdays"], list) or len(value["work_weekdays"]) != len(
            set(value["work_weekdays"])
        ):
            _fail("work_weekdays must be unique weekdays")
        for day in value["work_weekdays"]:
            integer(day, "weekday")
            if day > 6:
                _fail("weekday outside 0..6")
    if "wake_s" in value and value["wake_s"] >= 86400:
        _fail("wake_s outside local day")
    if "care_obligation" in value:
        _boolean(value["care_obligation"], "care_obligation")
    if "occupation" in value:
        _enum(value["occupation"], {"home", "worker", "retired"}, "occupation")
    if "provenance" in value:
        provenance = value["provenance"]
        _fields(provenance, "kind source_ref")
        _enum(
            provenance["kind"],
            {"synthetic", "empirical", "estimated", "assumed", "llm_generated"},
            "provenance kind",
        )
        identifier(provenance["source_ref"], "source_ref")


def _location(value: dict) -> None:
    _fields(value, "capacity type occupants incoming", "opening_windows", metadata=True)
    integer(value["capacity"], "capacity")
    _enum(value["type"], LOCATIONS, "location type")
    _ids(value["occupants"], "occupants")
    if not isinstance(value["incoming"], dict):
        _fail("incoming: expected action-to-agent object")
    for action_id, agent_id in value["incoming"].items():
        identifier(action_id, "incoming action")
        identifier(agent_id, "incoming agent")
    _ids(list(value["incoming"].values()), "incoming agents")
    if set(value["occupants"]) & set(value["incoming"].values()):
        _fail("agent cannot be present and incoming simultaneously")
    if len(value["occupants"]) + len(value["incoming"]) > value["capacity"]:
        raise HBEError("INVARIANT_VIOLATION", "location exceeds capacity")
    if "opening_windows" in value:
        windows = value["opening_windows"]
        if not isinstance(windows, list):
            _fail("opening_windows: expected list")
        previous_end = 0
        for window in windows:
            if not isinstance(window, list) or len(window) != 2:
                _fail("opening window must be [start,end]")
            start, end = window
            integer(start, "window start")
            integer(end, "window end")
            if not previous_end <= start < end <= 86400:
                _fail("opening windows must be ordered, disjoint, positive intervals within a day")
            previous_end = end


def _action(key: str, value: dict) -> None:
    _fields(
        value,
        "action_id agent_id activity start_s end_s origin destination route_id status settled_until_s cost_paid reward_paid total_cost total_reward start_cost cost_per_hour_minor wage_per_hour_minor completion_reward account_key external_key",
        "remaining_s terminal_key resume_of resumed_by refunded_minor deferred_for",
        metadata=True,
    )
    if value["action_id"] != key.removeprefix("action:"):
        _fail("action ID differs from entity key")
    for field in ("action_id", "agent_id", "origin", "destination", "account_key", "external_key"):
        identifier(value[field], field)
    for field in ("account_key", "external_key"):
        if not value[field].startswith("account:") or not value[field][8:]:
            _fail(f"{field}: expected account key")
    if value["account_key"] == value["external_key"]:
        _fail("action account and counterparty must differ")
    _enum(value["activity"], ACTIVITIES, "activity")
    _enum(value["status"], STATUSES, "status")
    for field in (
        "start_s",
        "end_s",
        "settled_until_s",
        "cost_paid",
        "reward_paid",
        "total_cost",
        "total_reward",
        "start_cost",
        "cost_per_hour_minor",
        "wage_per_hour_minor",
        "completion_reward",
    ):
        integer(value[field], field)
    if (
        not value["start_s"] <= value["settled_until_s"] <= value["end_s"]
        or value["start_s"] == value["end_s"]
    ):
        _fail("invalid action interval/settlement cursor")
    if "refunded_minor" in value:
        integer(value["refunded_minor"], "refunded_minor")
        if value["refunded_minor"] > value["cost_paid"]:
            _fail("refund exceeds paid cost")
    if value["cost_paid"] > value["total_cost"] or value["reward_paid"] > value["total_reward"]:
        _fail("settlement exceeds reservation")
    if "deferred_for" in value:
        identifier(value["deferred_for"], "deferred_for")
        if value["activity"] != "wait":
            _fail("deferred work must belong to a wait")
    for field in ("resume_of", "resumed_by"):
        if field in value:
            identifier(value[field], field)
            if value[field] == value["action_id"]:
                _fail("self continuation")
    if value["activity"] == "commute":
        identifier(value["route_id"], "route_id")
    elif value["route_id"] is not None:
        _fail("non-travel action cannot carry a route")
    if value["status"] != "started":
        identifier(value.get("terminal_key"), "terminal_key")
        integer(value.get("remaining_s"), "remaining_s")
        if value["remaining_s"] != value["end_s"] - value["settled_until_s"]:
            _fail("remaining duration differs from settled interval")
        if value["status"] == "completed" and value["remaining_s"] != 0:
            _fail("completed action has remaining duration")
    elif "terminal_key" in value or "remaining_s" in value:
        _fail("started action cannot carry terminal metadata")


def _meta(key: str, value: dict) -> None:
    if key == "meta:model":
        _fields(value, "identity requests circuit_day failures probe_day", metadata=True)
        _fields(value["identity"], "provider model digest server_version status")
        _enum(value["identity"]["provider"], {"none", "ollama", "existing"}, "provider")
        _enum(value["identity"]["status"], {"ready", "blocked", "disabled"}, "model status")
        for field in ("model", "digest", "server_version"):
            if value["identity"][field] is not None:
                identifier(value["identity"][field], field)
        for field in ("requests", "failures"):
            integer(value[field], field)
        for field in ("circuit_day", "probe_day"):
            integer(value[field], field, -1)
    elif key.startswith("meta:model_timeout:"):
        _fields(value, "attempt", metadata=True)
        _hash(key.removeprefix("meta:model_timeout:"), "cache_key")
        integer(value["attempt"], "attempt")
        if value["attempt"] > 1:
            _fail("timeout attempt outside decision budget")
    elif key.startswith("meta:model_request:"):
        _fields(value, "cache_key agent_id day_index attempt status choice error", metadata=True)
        _hash(value["cache_key"], "cache_key")
        identifier(value["agent_id"], "agent_id")
        integer(value["day_index"], "day_index")
        integer(value["attempt"], "attempt")
        if value["attempt"] > 1 or key != f"meta:model_request:{value['cache_key']}:{value['attempt']}":
            _fail("request identity")
        _enum(value["status"], {"reserved", "completed", "indeterminate"}, "request status")
        if value["error"] is not None:
            identifier(value["error"], "request error")
        if value["choice"] is not None:
            from .model import REASONS

            _fields(value["choice"], "candidate_id duration_s reason_code")
            identifier(value["choice"]["candidate_id"], "candidate_id")
            integer(value["choice"]["duration_s"], "duration_s", 1)
            _enum(value["choice"]["reason_code"], REASONS, "reason_code")
            if value["status"] != "completed" or value["error"] is not None:
                _fail("successful choice status")
    elif key.startswith("meta:stress_exposure:"):
        _fields(value, "late_day conflict_day", metadata=True)
        for field in ("late_day", "conflict_day"):
            integer(value[field], field, -1)
    elif key.startswith("meta:router:"):
        _fields(value, "seen_event_ids last_llm_s", metadata=True)
        _ids(value["seen_event_ids"], "seen_event_ids")
        integer(value["last_llm_s"], "last_llm_s", -86400)
    elif key.startswith("meta:usage:"):
        _fields(value, "day_index decisions model_requests invitations", metadata=True)
        for field in ("day_index", "decisions", "model_requests", "invitations"):
            integer(value[field], field)
    elif key == "meta:needs":
        from .dynamics import PARAMETERS, VERSION

        _fields(
            value, "parameter_version parameters threshold_enter threshold_exit check_method", metadata=True
        )
        if (
            value["parameter_version"] != VERSION
            or value["parameters"] != PARAMETERS
            or value["check_method"] != "analytic_threshold"
        ):
            _fail("unknown dynamics parameters")
        if not 0 <= value["threshold_exit"] < value["threshold_enter"] <= 1:
            _fail("needs hysteresis thresholds")
    elif key == "meta:visible_events":
        _fields(value, "event_ids", metadata=True)
        _ids(value["event_ids"], "event_ids")
    elif key == "meta:projection":
        _fields(value, "last_closed_day source_commit_index", metadata=True)
        integer(value["last_closed_day"], "last_closed_day", -1)
        integer(value["source_commit_index"], "source_commit_index")
    elif key == "meta:time":
        _fields(value, "sim_time_s", metadata=True)
        integer(value["sim_time_s"], "sim_time_s")
    elif key == "meta:scheduler":
        _fields(
            value,
            "time_s microstep phase sequence queue_id scheduler_version",
            "causation_event_id",
            metadata=True,
        )
        _coordinates(value)
        identifier(value["queue_id"], "queue_id")
        _enum(value["scheduler_version"], {"hbe-scheduler-v1"}, "scheduler_version")
    elif key == "meta:simulation":
        _fields(value, "agents days seed horizon_s fixture_version disruption", metadata=True)
        for field in ("agents", "days", "horizon_s"):
            integer(value[field], field, 1)
        integer(value["seed"], "seed", None)
        _boolean(value["disruption"], "disruption")
        _enum(value["fixture_version"], {"hbe-synthetic-v1"}, "fixture_version")
    elif key == "meta:quality_gate":
        from .quality_gate import validate_gate

        _fields(value, "definition hash", metadata=True)
        if digest(validate_gate(value["definition"])) != value["hash"]:
            _fail("quality gate hash differs from definition")
    elif key == "meta:rules":
        _fields(value, "external_account_id activities", metadata=True)
        identifier(value["external_account_id"], "external_account_id")
        if not isinstance(value["activities"], dict):
            _fail("activities: expected object")
        for activity, definition in value["activities"].items():
            _enum(activity, ACTIVITIES, "activity")
            _fields(
                definition, "locations", "cost_minor cost_per_hour_minor wage_per_hour_minor reward_minor"
            )
            _ids(definition["locations"], "activity locations")
            for location in definition["locations"]:
                _enum(location, LOCATIONS, "activity location type")
            for field in definition.keys() - {"locations"}:
                integer(definition[field], field)
    else:
        raise HBEError("SCHEMA_UNSUPPORTED", key)


def validate_shape(key: str, value: dict) -> None:
    kind = key.partition(":")[0]
    if kind in {"profile", "household", "obligation", "parameter", "provenance"}:
        from .input_schema import validate_input

        validate_input(key, value)
    elif kind == "physiology":
        from .dynamics import validate_state

        validate_state(value)
        if key != f"physiology:{value['agent_id']}":
            _fail("physiology identity mismatch")
    elif kind == "account":
        _fields(value, "balance_minor reserved_minor credit_limit_minor", metadata=True)
        integer(value["balance_minor"], "balance_minor", None)
        integer(value["reserved_minor"], "reserved_minor")
        integer(value["credit_limit_minor"], "credit_limit_minor")
        if value["balance_minor"] + value["credit_limit_minor"] < value["reserved_minor"]:
            raise HBEError("INVARIANT_VIOLATION", f"insufficient funds: {key}")
    elif kind == "agent":
        _agent(key, value)
    elif kind == "location":
        _location(value)
    elif kind == "edge":
        _fields(value, "from_id to_id duration_s fare_minor open", metadata=True)
        identifier(value["from_id"], "from_id")
        identifier(value["to_id"], "to_id")
        integer(value["duration_s"], "duration_s", 1)
        integer(value["fare_minor"], "fare_minor")
        _boolean(value["open"], "open")
    elif kind == "queue":
        _queue(value)
    elif kind == "action":
        _action(key, value)
    elif kind == "decision":
        _fields(value, "intent sim_time_s observation_hash", metadata=True)
        intent = ActionIntent.from_record(value["intent"])
        if key != f"decision:{intent.intent_id}":
            _fail("decision ID differs from intent")
        integer(value["sim_time_s"], "sim_time_s")
        _hash(value["observation_hash"], "observation_hash")
    elif kind == "episode":
        _fields(
            value,
            "episode_id agent_id action_id activity start_s end_s primary status location route_id",
            metadata=True,
        )
        if value["episode_id"] != key.removeprefix("episode:"):
            _fail("episode ID differs from entity key")
        for field in ("episode_id", "agent_id", "action_id", "location"):
            identifier(value[field], field)
        _enum(value["activity"], ACTIVITIES, "activity")
        _enum(value["status"], {"ongoing", "completed", "interrupted", "cancelled"}, "episode status")
        _boolean(value["primary"], "primary")
        integer(value["start_s"], "start_s")
        integer(value["end_s"], "end_s")
        if value["end_s"] <= value["start_s"]:
            _fail("episode must have positive actual duration")
        if value["route_id"] is not None:
            identifier(value["route_id"], "route_id")
    elif (
        kind in {"interaction", "memory", "relation"}
        or key == "meta:p3"
        or key.startswith(("meta:contacts:", "meta:habits:", "meta:grant:"))
    ):
        from .p3_schema import validate

        validate(key, value)
    elif key.startswith(("meta:institution:", "meta:forum:", "meta:norm:")):
        from .institutions import validate as validate_institution

        validate_institution(key, value)
    elif kind == "meta":
        _meta(key, value)
    else:
        raise HBEError("SCHEMA_UNSUPPORTED", f"{kind}: not implemented")


def references(key: str, value: dict) -> set[str]:
    """Live and historical entity references; queue/cursor IDs are not entities."""
    kind = key.partition(":")[0]
    refs: set[str] = set()
    if kind in {"profile", "household", "obligation", "parameter", "provenance"}:
        from .input_schema import input_references

        return input_references(key, value)
    if key.startswith("meta:norm:"):
        return {"meta:institution:policy", "agent:" + value["actor"]}
    if key.startswith("meta:forum:"):
        return {"meta:institution:policy", "meta:norm:" + value["sponsor"]} | {
            "meta:norm:" + a for a in value["audience"]
        }
    if key == "meta:institution:policy":
        return {"meta:p3"}
    if kind == "interaction":
        return (
            {f"agent:{a}" for a in value["participants"]}
            | {f"action:{a}" for a in value["action_ids"].values()}
            | ({f"location:{value['location_id']}"} if value["location_id"] else set())
        )
    if kind in {"memory", "relation"}:
        return {f"agent:{value['actor']}", f"agent:{value['peer']}", f"interaction:{value['source']}"} | {
            f"agent:{a}" for a in value.get("peers", [])
        }
    if key.startswith("meta:grant:"):
        refs = {f"household:{value['household_id']}", f"account:{value['account_id']}"}
        if value.get("delivery") == "application":
            refs.add("agent:" + value["representative"])
            action = (value.get("decision") or {}).get("action_id")
            if action:
                refs.add("action:" + action)
        return refs
    if key.startswith("meta:contacts:"):
        return {f"agent:{a}" for a in [key[14:], *value["neighbors"]]} | (
            {f"interaction:{value['slot']}"} if value["slot"] else set()
        )
    if key.startswith("meta:habits:"):
        return {f"agent:{value['agent_id']}"}
    if kind == "physiology":
        return {f"agent:{value['agent_id']}"}
    if key.startswith("meta:model_request:"):
        return {"meta:model", f"agent:{value['agent_id']}"}
    if key.startswith(("meta:router:", "meta:stress_exposure:")):
        return {f"agent:{key.rsplit(':', 1)[1]}"}
    if kind == "action":
        refs |= {f"action:{value[f]}" for f in ("resume_of", "resumed_by") if f in value}
    if kind == "agent":
        location = value["location_id"]
        refs |= {
            location if location.startswith("edge:") else f"location:{location}",
            f"account:{value['account_id']}",
        }
        if "household_id" in value:
            refs.add(f"household:{value['household_id']}")
        for field in ("home_id", "work_id"):
            if field in value:
                refs.add(f"location:{value[field]}")
        if value["active_action_id"] is not None:
            refs.add(f"action:{value['active_action_id']}")
    elif kind == "location":
        refs |= {f"agent:{a}" for a in value["occupants"]}
        refs |= {f"agent:{a}" for a in value["incoming"].values()}
        refs |= {f"action:{a}" for a in value["incoming"]}
    elif kind == "edge":
        refs |= {f"location:{value['from_id']}", f"location:{value['to_id']}"}
    elif kind in {"action", "episode"}:
        refs |= {f"agent:{value['agent_id']}"}
        if kind == "action":
            refs |= {
                value["account_key"],
                value["external_key"],
                f"location:{value['origin']}",
                f"location:{value['destination']}",
            }
        else:
            refs |= {f"action:{value['action_id']}", f"location:{value['location']}"}
        if value["route_id"] is not None:
            refs.add(f"edge:{value['route_id']}")
    elif kind == "decision" or (kind == "queue" and value["kind"] == "start"):
        intent = value["intent"]
        refs |= {f"agent:{intent['agent_id']}", f"location:{intent['location_id']}"}
        if intent.get("route_id") is not None:
            refs.add(f"edge:{intent['route_id']}")
        # Decision versions are historical evidence; pending intents require live targets.
        if kind == "queue":
            refs |= set(intent.get("expected_versions", {}))
    elif kind == "queue":
        for field, target in (("agent_id", "agent"), ("action_id", "action"), ("edge_id", "edge")):
            if field in value:
                refs.add(f"{target}:{value[field]}")
    elif key == "meta:rules":
        refs.add(f"account:{value['external_account_id']}")
    return refs


def validate_references(
    changes: Mapping[str, dict | None],
    exists: Callable[[str], bool],
    all_items: Callable[[], Iterable[tuple[str, dict]]],
    get: Callable[[str], dict] | None = None,
) -> None:
    for key, value in changes.items():
        if value is not None:
            for target in references(key, value):
                if not exists(target):
                    raise HBEError("REFERENCE_MISSING", f"{key} -> {target}")
    # Queue consumption is frequent and queue IDs are never entity references.
    deleted = {key for key, value in changes.items() if value is None and not key.startswith("queue:")}
    if deleted:
        for key, value in all_items():
            dangling = references(key, value) & deleted
            if dangling:
                raise HBEError("REFERENCE_MISSING", f"{key} -> {sorted(dangling)}")
    if get is not None:
        from .input_schema import validate_family

        for key, value in changes.items():
            if value is not None:
                if key.startswith(
                    (
                        "meta:contacts:",
                        "meta:grant:",
                        "meta:habits:",
                        "interaction:",
                        "relation:",
                        "memory:",
                        "queue:p3:",
                    )
                ):
                    if key.startswith("meta:grant:") or value.get("op") in {"claim", "apply"}:
                        module = "subsidy"
                    elif key.startswith("meta:habits:"):
                        module = "learning"
                    else:
                        module = "social"
                    if not exists("meta:p3") or not get("meta:p3")[module]:
                        _fail("P3 module disabled")
                if (
                    key.startswith(("meta:institution:", "meta:norm:", "meta:forum:"))
                    or (key.startswith("interaction:") and "required_participants" in value)
                    or (key.startswith("queue:p3:") and value["op"] in {"norm_notice", "apply"})
                    or (
                        key.startswith("meta:grant:")
                        and (
                            "eligibility_rule" in value
                            or "delivery" in value
                            or (value["opens_s"], value["expires_s"]) != (18000, 86400)
                        )
                    )
                ):
                    from .p3 import VERSION

                    if not exists("meta:p3") or get("meta:p3")["parameter_version"] != VERSION:
                        _fail("mechanism requires P3 v2")
                if key.startswith("meta:usage:") and value["invitations"]:
                    settings = get("meta:p3") if exists("meta:p3") else {}
                    if not settings.get("social") or value["invitations"] > settings["invitation_cap"]:
                        _fail("invitation budget exceeded or disabled")
                validate_family(key, value, get)
        # Family edits are rare; validate reverse references after all atomic changes.
        if any(key.startswith(("household:", "profile:")) for key in changes):
            for key, value in all_items():
                if key.startswith(("agent:", "profile:", "household:")):
                    validate_family(key, value, get)
