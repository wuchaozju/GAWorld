"""P1 input schemas: immutable profiles, households, obligations and provenance."""

from collections.abc import Callable

from .contracts import HBEError, digest, identifier, integer
from .schemas import _boolean, _enum, _fields, _ids


def validate_input(key: str, value: dict) -> None:
    kind, _, name = key.partition(":")
    identity = {
        "profile": "agent_id",
        "household": "household_id",
        "obligation": "obligation_id",
        "provenance": "provenance_id",
        "parameter": "parameter_version",
    }[kind]
    if value.get(identity) != name:
        raise HBEError("CONFIG_INVALID", "input identity differs from entity key")
    if kind == "profile":
        _fields(
            value,
            "agent_id age_years household_id occupation_code education_code personality roles home_location_id work_location_id legacy_snapshot provenance_refs missing_reasons",
            metadata=True,
        )
        integer(value["age_years"], "age_years", 18)
        _enum(value["occupation_code"], {"home", "worker", "retired"}, "occupation_code")
        _ids(value["roles"], "roles")
        for field in ("household_id", "home_location_id"):
            identifier(value[field], field)
        for field in ("work_location_id", "education_code"):
            if value[field] is not None:
                identifier(value[field], field)
        for field in ("personality", "legacy_snapshot", "provenance_refs", "missing_reasons"):
            if not isinstance(value[field], dict):
                raise HBEError("CONFIG_INVALID", field)
        if not value["provenance_refs"]:
            raise HBEError("CONFIG_INVALID", "missing field provenance")
    elif kind == "household":
        _fields(
            value,
            "household_id member_ids home_location_id shared_account_id care_obligations",
            metadata=True,
        )
        _ids(value["member_ids"], "member_ids")
        _ids(value["care_obligations"], "care_obligations")
        if not value["member_ids"]:
            raise HBEError("CONFIG_INVALID", "empty household")
        identifier(value["home_location_id"], "home_location_id")
        identifier(value["shared_account_id"], "shared_account_id")
    elif kind == "obligation":
        _fields(
            value,
            "obligation_id agent_id role beneficiary_id window_start_s window_end_s minimum_duration_s priority delegable penalty_rule_id provenance_refs",
            metadata=True,
        )
        for field in ("agent_id", "role"):
            identifier(value[field], field)
        for field in ("window_start_s", "window_end_s", "minimum_duration_s", "priority"):
            integer(value[field], field)
        if (
            not 0 <= value["window_start_s"] < value["window_end_s"] <= 86400
            or not 0 < value["minimum_duration_s"] <= value["window_end_s"] - value["window_start_s"]
        ):
            raise HBEError("CONFIG_INVALID", "obligation interval")
        _boolean(value["delegable"], "delegable")
        if value["delegable"]:
            raise HBEError("UNSUPPORTED_FEATURE", "P1 obligations are not delegated")
        for field in ("beneficiary_id", "penalty_rule_id"):
            if value[field] is not None:
                identifier(value[field], field)
    elif kind == "provenance":
        _fields(
            value,
            "provenance_id kind source_ref license_ref calibration_version population_scope limitations",
            metadata=True,
        )
        _enum(value["kind"], {"empirical", "estimated", "assumed", "llm_generated", "synthetic"}, "kind")
        for field in ("source_ref", "license_ref", "population_scope", "limitations"):
            identifier(value[field], field)
        if value["calibration_version"] is not None:
            identifier(value["calibration_version"], "calibration_version")
    elif kind == "parameter":
        _fields(
            value,
            "parameter_version mechanism_version values units bounds provenance_refs fit_dataset_ids applicable_population uncertainty checksum",
            metadata=True,
        )
        for field in ("values", "units", "bounds", "provenance_refs"):
            if not isinstance(value[field], dict):
                raise HBEError("CONFIG_INVALID", field)
        _ids(value["fit_dataset_ids"], "fit_dataset_ids")
        if digest(value["values"]) != value["checksum"]:
            raise HBEError("CONFIG_INVALID", "parameter checksum")
        from .parameters import parameter_record

        supported = parameter_record()
        if any(value[field] != supported[field] for field in supported):
            raise HBEError("UNSUPPORTED_FEATURE", "unregistered parameter content or version")
    if "provenance_refs" in value:
        if not isinstance(value["provenance_refs"], dict):
            raise HBEError("CONFIG_INVALID", "provenance_refs")
        for pointer, target in value["provenance_refs"].items():
            identifier(pointer, "field pointer")
            if not pointer.startswith("/"):
                raise HBEError("CONFIG_INVALID", "expected JSON pointer")
            identifier(target, "provenance ref")


def input_references(key: str, value: dict) -> set[str]:
    kind = key.partition(":")[0]
    refs = {f"provenance:{target}" for target in value.get("provenance_refs", {}).values()}
    if kind == "profile":
        refs |= {
            f"agent:{value['agent_id']}",
            f"household:{value['household_id']}",
            f"location:{value['home_location_id']}",
        }
        if value["work_location_id"]:
            refs.add(f"location:{value['work_location_id']}")
    elif kind == "household":
        refs |= {f"profile:{aid}" for aid in value["member_ids"]}
        refs |= {f"location:{value['home_location_id']}", f"account:{value['shared_account_id']}"}
        refs |= {f"obligation:{oid}" for oid in value["care_obligations"]}
    elif kind == "obligation":
        refs.add(f"agent:{value['agent_id']}")
    return refs


def validate_family(key: str, value: dict, get: Callable[[str], dict]) -> None:
    if key.startswith("agent:") and "household_id" in value:
        family = get(f"household:{value['household_id']}")
        if (
            value["agent_id"] not in family["member_ids"]
            or value["home_id"] != family["home_location_id"]
            or value["account_id"] != family["shared_account_id"]
        ):
            raise HBEError("INVARIANT_VIOLATION", "agent/household mismatch")
    elif key.startswith("household:"):
        for aid in value["member_ids"]:
            profile, agent = get(f"profile:{aid}"), get(f"agent:{aid}")
            if (
                profile["household_id"] != value["household_id"]
                or agent["home_id"] != value["home_location_id"]
                or agent["account_id"] != value["shared_account_id"]
            ):
                raise HBEError("INVARIANT_VIOLATION", "household membership/home/account mismatch")
    elif key.startswith("profile:"):
        family = get(f"household:{value['household_id']}")
        if (
            value["agent_id"] not in family["member_ids"]
            or value["home_location_id"] != family["home_location_id"]
        ):
            raise HBEError("INVARIANT_VIOLATION", "profile/household mismatch")
