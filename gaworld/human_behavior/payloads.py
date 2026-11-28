"""Versioned business payload checks applied before persistence and on replay."""

from .contracts import ActionIntent, HBEError, identifier, integer


def validate_payload(event_type: str, payload: dict) -> None:
    fields = {
        "ExternalChange": "change_id target_ids rule_patch effective_interval visibility_rule edge_id open",
        "IntentProposed": "intent observation_hash candidates candidate_set_version trigger_ids visibility_policy_version policy_version rng_key model_call_refs",
        "ActionStarted": "intent action_id intent_id reservations start_location planned_end_s",
        "ActionCompleted": "action_id actual_interval settlements completion_effects end_location",
        "ActionSettled": "action_id actual_interval settlements",
        "ActionInterrupted": "action_id interruption_id elapsed_s remaining_s partial_settlements physical_location resume_token",
        "ActionCancelled": "action_id actual_interval settlements",
        "ActionRejected": "intent_id agent_id reason_codes retry_count",
        "RefundIssued": "action_id refund",
    }
    required = fields.get(event_type)
    if required is None:
        return
    if not set(required.split()) <= payload.keys():
        raise HBEError("CONFIG_INVALID", f"missing {event_type} payload fields")
    for field in (
        "action_id",
        "intent_id",
        "agent_id",
        "change_id",
        "start_location",
        "end_location",
        "physical_location",
        "candidate_set_version",
        "visibility_policy_version",
        "policy_version",
    ):
        if field in payload:
            identifier(payload[field], field)
    for field in ("planned_end_s", "elapsed_s", "remaining_s", "retry_count"):
        if field in payload:
            integer(payload[field], field)
    for field in ("target_ids", "trigger_ids", "reason_codes", "model_call_refs"):
        if field in payload:
            if not isinstance(payload[field], list):
                raise HBEError("CONFIG_INVALID", field)
            for item in payload[field]:
                identifier(item, field)
    for field in ("settlements", "partial_settlements", "completion_effects", "rule_patch", "refund"):
        if field in payload and not isinstance(payload[field], dict):
            raise HBEError("CONFIG_INVALID", field)
    if "actual_interval" in payload:
        span = payload["actual_interval"]
        if not isinstance(span, list) or len(span) != 2:
            raise HBEError("CONFIG_INVALID", "actual interval")
        integer(span[0], "start_s")
        integer(span[1], "end_s", span[0])
    if event_type == "ActionStarted":
        intent = ActionIntent.from_record(payload["intent"])
        if intent.intent_id != payload["action_id"] or intent.intent_id != payload["intent_id"]:
            raise HBEError("CONFIG_INVALID", "start/intent identity differs")
        if not isinstance(payload["reservations"], list):
            raise HBEError("CONFIG_INVALID", "reservations")
        for reservation in payload["reservations"]:
            if not isinstance(reservation, dict):
                raise HBEError("CONFIG_INVALID", "reservation")
            for field in ("reservation_id", "intent_id", "resource_id", "status"):
                identifier(reservation.get(field), field)
            for field in ("quantity", "start_s", "end_s", "expires_at_s", "version"):
                integer(reservation.get(field), field)
            if (
                reservation["intent_id"] != intent.intent_id
                or reservation["quantity"] <= 0
                or reservation["end_s"] <= reservation["start_s"]
            ):
                raise HBEError("CONFIG_INVALID", "reservation bounds or identity")
    if event_type == "IntentProposed":
        ActionIntent.from_record(payload["intent"])
        if not isinstance(payload["candidates"], list):
            raise HBEError("CONFIG_INVALID", "candidates")
        for candidate in payload["candidates"]:
            if not isinstance(candidate, dict):
                raise HBEError("CONFIG_INVALID", "candidate")
            for field in (
                "candidate_id",
                "activity_code",
                "location_id",
                "interrupt_policy",
                "candidate_set_version",
            ):
                identifier(candidate.get(field), field)
            integer(candidate.get("estimated_cost_minor"), "estimated_cost_minor")
            bounds = candidate.get("duration_bounds_s")
            if not isinstance(bounds, list) or len(bounds) != 2:
                raise HBEError("CONFIG_INVALID", "duration bounds")
            integer(bounds[0], "minimum duration", 1)
            integer(bounds[1], "maximum duration", bounds[0])
    if event_type == "ExternalChange":
        interval = payload["effective_interval"]
        if type(payload["open"]) is not bool or not isinstance(interval, list) or len(interval) != 2:
            raise HBEError("CONFIG_INVALID", "external rule/interval")
        integer(interval[0], "effective start")
        if interval[1] is not None:
            integer(interval[1], "effective end", interval[0])
