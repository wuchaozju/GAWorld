"""Paired synthetic policy and participation scenarios sharing one frozen source population."""

import json
from collections import Counter
from pathlib import Path

from .contracts import HBEError, digest
from .inputs import build_files, load_fixture
from .p3_grants import uptake
from .runtime import run
from .storage import Store, atomic_json


def household_outcomes(directory: Path, fixture: dict) -> dict:
    with Store(directory / "state.sqlite") as store:
        purchases: Counter = Counter()
        decisions: Counter = Counter()
        for action in store.snapshot("action:").values():
            if action["activity"] in {"shopping", "meal"}:
                account = action["account_key"]
                purchases[account] += action["cost_paid"] - action.get("refunded_minor", 0)
                decisions[account] += 1
        households = {}
        for house in store.snapshot("household:").values():
            hid = house["household_id"]
            key = "account:" + house["shared_account_id"]
            account = store.get(key)
            grant_key = "meta:grant:" + hid
            grant = store.get(grant_key) if store.contains(grant_key) else {}
            households[hid] = {
                "eligible": grant.get("eligible", bool(house["care_obligations"])),
                "delivery": grant.get("delivery", "automatic") if grant else None,
                "application_choice": (grant.get("decision") or {}).get("choice"),
                "application_evidence": grant.get("decision"),
                "paid_minor": grant.get("paid_minor", 0),
                "used_minor": grant.get("used_minor", 0),
                "purchase_count": decisions[key],
                "consumption_minor": purchases[key],
                "opening_balance_minor": fixture[key]["balance_minor"],
                "closing_balance_minor": account["balance_minor"],
                "savings_change_minor": account["balance_minor"] - fixture[key]["balance_minor"],
                "available_budget_minor": account["balance_minor"]
                + account["credit_limit_minor"]
                - account["reserved_minor"],
            }
        return households


def experiment(directory: Path, scenario: str, agents: int, days: int, seed: int) -> dict:
    if scenario not in {
        "household_subsidy",
        "community_participation",
        "subsidy_delivery",
        "community_norms",
    }:
        raise HBEError("CONFIG_INVALID", "unknown P3 experiment")
    directory.mkdir(parents=True, exist_ok=False)
    source = directory / "source"
    build_files(source, agents=agents, days=days, seed=seed)
    fixture, metadata = load_fixture(source)
    treatment_key = {"community_participation": "social", "community_norms": "norms"}.get(scenario, "subsidy")
    treatment_field = "delivery" if scenario == "subsidy_delivery" else "enabled"
    arms = {}
    comparison_configs = []
    for name, enabled in (("control", False), ("treatment", True)):
        value: str | bool = enabled
        config: dict = {"learning": {"enabled": True}, treatment_key: {"enabled": enabled}}
        if scenario == "community_norms":
            config["social"] = {"enabled": True, "required_participants": 3, "optional_participants": 1}
        if scenario == "subsidy_delivery":
            value = "application" if enabled else "automatic"
            config["subsidy"] = {"enabled": True, "delivery": value, "opens_s": 36300}
        folder = directory / name
        manifest = run(folder, agents=agents, days=days, seed=seed, config=config, fixture_dir=source)
        _, inputs = load_fixture(folder)
        resolved = json.loads((folder / "config.resolved.json").read_text())
        if (
            inputs["source_fixture_hash"] != metadata["hash"]
            or resolved[treatment_key].pop(treatment_field) != value
        ):
            raise HBEError("IDENTITY_MISMATCH", "unexpected experiment inputs")
        comparison_configs.append(digest(resolved))
        p3 = json.loads((folder / "p3.json").read_text())
        outcomes = household_outcomes(folder, fixture)
        arms[name] = {
            "treatment_value": value,
            "notices_delivered": p3.get("institutions", {}).get("notices_delivered", 0),
            "grant_uptake": uptake(outcomes),
            "run_id": manifest["run_id"],
            "code_fingerprint": manifest["code_fingerprint"],
            "valid": manifest["status"] == "completed",
            "households": outcomes,
            "participation": {
                k: p3[k]
                for k in (
                    "proposals",
                    "statements",
                    "supporting_statements",
                    "commitments",
                    "counteroffers",
                    "current_version_commitments",
                    "attendances",
                    "repeat_participants",
                    "shared_seconds",
                    "by_medium",
                    "by_status",
                )
            },
            "directed_trust_change": sum(v["trust"] - 50 for v in p3["relations"].values()),
        }
    control, treatment = arms["control"], arms["treatment"]
    if (
        comparison_configs[0] != comparison_configs[1]
        or control["code_fingerprint"] != treatment["code_fingerprint"]
    ):
        raise HBEError("IDENTITY_MISMATCH", "unmatched code or config")
    pairs = {
        hid: {
            key: row[key] - control["households"][hid][key]
            for key in (
                "consumption_minor",
                "purchase_count",
                "paid_minor",
                "used_minor",
                "savings_change_minor",
                "available_budget_minor",
            )
        }
        for hid, row in treatment["households"].items()
    }
    eligible = sum(v["eligible"] for v in treatment["households"].values())
    claimed = sum(v["paid_minor"] > 0 for v in treatment["households"].values())
    paid = sum(v["paid_minor"] for v in treatment["households"].values())
    used = sum(v["used_minor"] for v in treatment["households"].values())
    report = {
        "scenario": scenario,
        "valid": all(arm["valid"] for arm in arms.values()),
        "source_fixture_hash": metadata["hash"],
        "matched_config_hash": comparison_configs[0],
        "treatment_field": treatment_key + "." + treatment_field,
        "seed": seed,
        "agents": agents,
        "days": days,
        "arms": arms,
        "household_paired_differences": pairs,
        "total_differences": {
            key: sum(pair[key] for pair in pairs.values()) for key in next(iter(pairs.values()))
        },
        "claim_rate": claimed / eligible if eligible and treatment_key == "subsidy" else None,
        "use_rate": used / paid if paid else None,
        "empirical_status": "pending",
    }
    atomic_json(directory / "comparison.json", report)
    return report
