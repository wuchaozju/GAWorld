"""Readonly population adapter and explicit P1 profile/household provenance."""

from __future__ import annotations

import csv
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from .contracts import HBEError, digest, identifier
from .parameters import PARAMETER_VERSION, parameter_record


def attach_contracts(
    state: dict[str, dict], *, source: dict | None = None, snapshots: dict | None = None
) -> None:
    for key in list(state):
        if key.partition(":")[0] in {"profile", "household", "obligation", "provenance", "parameter"}:
            del state[key]
    provenance = source or {
        "provenance_id": "synthetic-v1",
        "kind": "synthetic",
        "source_ref": "GAWorld deterministic adult fixture",
        "license_ref": "CC0 synthetic generated input",
        "calibration_version": None,
        "population_scope": "synthetic adults",
        "limitations": "assumed prior; no real population fit",
    }
    state[f"provenance:{provenance['provenance_id']}"] = provenance
    synthetic = {
        "provenance_id": "synthetic-v1",
        "kind": "synthetic",
        "source_ref": "GAWorld synthetic missing-value prior",
        "license_ref": "CC0 synthetic generated input",
        "calibration_version": None,
        "population_scope": "adults",
        "limitations": "not observed; missing source fields remain marked",
    }
    state.setdefault("provenance:synthetic-v1", synthetic)
    state[f"parameter:{PARAMETER_VERSION}"] = parameter_record()
    for key, agent in list(state.items()):
        if not key.startswith("agent:"):
            continue
        aid, hid = agent["agent_id"], agent["household_id"]
        roles = [agent["occupation"]] + (["caregiver"] if agent["care_obligation"] else [])
        old = (snapshots or {}).get(aid, {})
        source_id = provenance["provenance_id"]
        profile = {
            "agent_id": aid,
            "age_years": agent["age_years"],
            "household_id": hid,
            "occupation_code": agent["occupation"],
            "education_code": old.get("education") or None,
            "personality": {
                k: v
                for k, v in old.items()
                if k.lower()
                in {
                    "big5",
                    "personality",
                    "o",
                    "c",
                    "e",
                    "a",
                    "n",
                    "openness",
                    "conscientiousness",
                    "extraversion",
                    "agreeableness",
                    "neuroticism",
                }
            },
            "roles": roles,
            "home_location_id": agent["home_id"],
            "work_location_id": agent["work_id"] if agent["occupation"] == "worker" else None,
            "legacy_snapshot": old,
            "provenance_refs": {},
            "missing_reasons": {}
            if not old
            else {
                "schedule": "source lacks executable schedule; synthetic prior",
                "home_location_id": "synthetic graph node; original residence preserved in legacy_snapshot",
            },
        }
        for field in (
            "age_years",
            "occupation_code",
            "education_code",
            "personality",
            "roles",
            "home_location_id",
            "work_location_id",
            "legacy_snapshot",
        ):
            profile["provenance_refs"][f"/{field}"] = (
                source_id
                if old and field in {"age_years", "personality", "education_code", "legacy_snapshot"}
                else "synthetic-v1"
            )
        if old:
            observed = {
                "age_years": bool(old.get("age") or old.get("age_years")),
                "education_code": bool(old.get("education")),
                "personality": bool(profile["personality"]),
            }
            for field, present in observed.items():
                if not present:
                    profile["provenance_refs"]["/" + field] = "synthetic-v1"
                    profile["missing_reasons"][field] = (
                        "missing source field; synthetic default or empty value"
                    )
            profile["missing_reasons"]["occupation_code"] = (
                "role mapped from employment/occupation; unrecognized source defaults to home"
            )
        state[f"profile:{aid}"] = profile
        household = state.setdefault(
            f"household:{hid}",
            {
                "household_id": hid,
                "member_ids": [],
                "home_location_id": agent["home_id"],
                "shared_account_id": agent["account_id"],
                "care_obligations": [],
            },
        )
        household["member_ids"].append(aid)
        if agent["care_obligation"]:
            oid = f"care-{aid}"
            state[f"obligation:{oid}"] = {
                "obligation_id": oid,
                "agent_id": aid,
                "role": "caregiver",
                "beneficiary_id": None,
                "window_start_s": 64800,
                "window_end_s": 66600,
                "minimum_duration_s": 1800,
                "priority": 1,
                "delegable": False,
                "penalty_rule_id": None,
                "provenance_refs": {"/": "synthetic-v1"},
            }
            household["care_obligations"].append(oid)


def money_minor(raw: str) -> tuple[int, dict]:
    try:
        amount = Decimal(raw)
        if not amount.is_finite():
            raise InvalidOperation
        rounded = (amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as exc:
        raise HBEError("DATA_INVALID", "invalid decimal money") from exc
    return int(rounded), {
        "source_major": raw,
        "rounded_minor": int(rounded),
        "rounding_delta": str(rounded / 100 - amount),
        "currency": "CNY",
        "rounding": "ROUND_HALF_UP",
    }


def import_population(path: str | Path, *, days: int, seed: int) -> tuple[dict[str, dict], dict]:
    from .boundaries import initial_boundaries
    from .fixture import build_fixture

    path = Path(path)
    original = path.read_bytes()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise HBEError("DATA_INVALID", "empty population CSV")
    ids = [identifier(row.get("id") or row.get("agent_id"), "source agent ID") for row in rows]
    if len(set(ids)) != len(ids):
        raise HBEError("DATA_INVALID", "duplicate source IDs")
    state = build_fixture(len(rows), days, seed, disruption=False)
    template_agents = [state[f"agent:a{n:04}"] for n in range(len(rows))]
    template_edges = {k: v for k, v in state.items() if k.startswith("edge:home0-")}
    for key in list(state):
        if key.startswith(("agent:", "edge:", "queue:", "meta:usage:", "location:home", "account:household")):
            del state[key]
    snapshots, money = {}, []
    grouped_balances: dict[str, int] = {}
    for index, (aid, row) in enumerate(zip(ids, rows, strict=True)):
        group = row.get("household_id") or aid
        identifier(group, "household_id")
        hid, home = f"import-{group}", f"import-home-{group}"
        try:
            age = int(row.get("age") or row.get("age_years") or 40)
        except ValueError as exc:
            raise HBEError("DATA_INVALID", "age must be an integer") from exc
        if age < 18:
            raise HBEError("UNSUPPORTED_FEATURE", "P1 import supports adults only")
        employment = (row.get("employment") or row.get("occupation") or "").strip().lower()
        if age >= 65 or employment in {"retired", "退休", "离退休"}:
            occupation = "retired"
        elif employment in {"worker", "employed", "在职", "就业", "全职", "兼职", "自雇"}:
            occupation = "worker"
        else:
            occupation = "home"
        agent = template_agents[index] | {
            "agent_id": aid,
            "source_agent_id": aid,
            "age_years": age,
            "home_id": home,
            "location_id": home,
            "household_id": hid,
            "account_id": hid,
            "occupation": occupation,
        }
        state[f"agent:{aid}"] = agent
        state.setdefault(f"location:{home}", {"capacity": 0, "type": "home", "occupants": [], "incoming": {}})
        state[f"location:{home}"]["capacity"] += 1
        state[f"location:{home}"]["occupants"].append(aid)
        balance, audit = money_minor(row.get("household_balance") or row.get("balance") or "1000")
        audit["agent_id"] = aid
        audit["missing_reason"] = (
            None if row.get("household_balance") or row.get("balance") else "synthetic initial funds"
        )
        money.append(audit)
        if hid in grouped_balances and grouped_balances[hid] != balance:
            raise HBEError("DATA_INVALID", "conflicting shared household balances")
        grouped_balances[hid] = balance
        state[f"account:{hid}"] = {
            "balance_minor": balance,
            "reserved_minor": 0,
            "credit_limit_minor": max(0, -balance),
        }
        for edge_key, edge in template_edges.items():
            state[edge_key.replace("home0", home)] = {
                k: (home if v == "home0" else v) for k, v in edge.items()
            }
        state[f"queue:decision:{aid}"] = {
            "time_s": 0,
            "microstep": 0,
            "phase": 2,
            "sequence": int(digest([seed, aid, "fairness"])[:12], 16),
            "kind": "decision",
            "agent_id": aid,
        }
        snapshots[aid] = dict(row)
    state.update(initial_boundaries(ids, days))
    source = {
        "provenance_id": "legacy-input",
        "kind": "empirical",
        "source_ref": digest(original.hex()),
        "license_ref": "local private input; no redistribution authorization asserted",
        "calibration_version": None,
        "population_scope": "provided rows; not a representative sample",
        "limitations": "source claims unverified; synthetic schedules and graph",
    }
    attach_contracts(state, source=source, snapshots=snapshots)
    audit = {
        "source_sha256": __import__("hashlib").sha256(original).hexdigest(),
        "money": money,
        "source_unchanged": path.read_bytes() == original,
        "initial_location_assumption": "synthetic home; no arrival event fabricated",
        "existing_debt_rule": "credit limit preserves opening debt, does not create positive available funds",
    }
    return state, audit
