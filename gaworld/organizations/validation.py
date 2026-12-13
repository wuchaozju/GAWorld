"""Read-only organization startup checks, before runtime assembly or spawn."""

from __future__ import annotations

import csv
import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def validate_config(config: Mapping[str, Any]) -> None:
    """Reject unsupported combinations; a disabled feature remains inert."""
    block = config.get("organizations") or {}
    if not isinstance(block, Mapping):
        raise ValueError("organizations must be a configuration object")
    if type(block.get("enabled", False)) is not bool:
        raise ValueError("organizations.enabled must be boolean")
    if not block.get("enabled", False):
        return
    governance = block.get("governance", {})
    if not isinstance(governance, Mapping) or type(governance.get("enabled", False)) is not bool:
        raise ValueError("organizations.governance must be an object with boolean enabled")
    if governance.get("enabled", False):
        from gaworld.organizations.governance import validate_policy

        validate_policy({k: v for k, v in governance.items() if k != "enabled"})
    for section, bounds in (
        ("participation", (("petition_percent", 1, 100), ("petition_days", 1, 365))),
        ("founding", (("minimum_members", 2, 100000), ("recruitment_days", 1, 365))),
        (
            "business",
            (
                ("capacity", 1, 10**6),
                ("unit_cost_cents", 1, 10**9),
                ("price_cents", 1, 10**9),
                ("equipment_cents", 1, 10**9),
                ("bankruptcy_days", 1, 3650),
            ),
        ),
        ("norms", (("window_days", 2, 365), ("threshold_percent", 51, 100))),
        ("factions", ()),
        ("elections", (("term_days", 3, 3650), ("voting_days", 1, 365))),
        ("diffusion", (("visible_days", 1, 365),)),
        ("opinions", (("minimum", 3, 100000),)),
        ("agenda", (("slots", 1, 1000), ("days", 1, 365))),
        ("collective", (("workers", 1, 100000), ("cost_cents", 1, 10**9), ("duration", 1, 365))),
        ("mobility", ()),
        ("labor", (("days", 1, 365),)),
        (
            "delivery",
            (
                ("budget_cents", 1, 10**9),
                ("grant_cents", 1, 10**9),
                ("capacity", 1, 100000),
                ("days", 2, 365),
            ),
        ),
        ("migration", ()),
        ("budget", (("budget_cents", 1, 10**9),)),
        ("spillover", (("seed", 0, 10**9), ("amount_cents", 1, 10**9))),
        ("agreements", (("decision_days", 1, 365),)),
    ):
        options = block.get(section, {})
        if not isinstance(options, Mapping) or type(options.get("enabled", False)) is not bool:
            raise ValueError(f"organizations.{section} requires a boolean enabled")
        if not options.get("enabled"):
            continue
        if section == "agenda" and options.get("ranking", "fifo") not in ("fifo", "recent", "support"):
            raise ValueError("invalid organizations.agenda.ranking")
        if section == "diffusion" and type(options.get("observe", True)) is not bool:
            raise ValueError("organizations.diffusion.observe must be boolean")
        if section == "norms" and any(
            type(options.get(k, True)) is not bool for k in ("observe", "feedback")
        ):
            raise ValueError("organizations.norms observe and feedback must be booleans")
        if section == "opinions" and type(options.get("feedback", False)) is not bool:
            raise ValueError("organizations.opinions.feedback must be boolean")
        if section == "mobility" and type(options.get("bequests", False)) is not bool:
            raise ValueError("organizations.mobility.bequests must be boolean")
        if section == "migration":
            from gaworld.organizations.schemas import identifier

            cities = options.get("cities", ["east", "west"])
            if (
                not isinstance(cities, list)
                or len(cities) < 2
                or len({identifier(c) for c in cities}) != len(cities)
            ):
                raise ValueError("migration requires distinct city identifiers")
        if section not in {
            "spillover",
            "migration",
            "delivery",
            "labor",
            "mobility",
            "business",
            "norms",
            "opinions",
            "collective",
        } and not governance.get("enabled"):
            raise ValueError(f"organizations.{section} requires governance.enabled")
        for key, minimum, maximum in bounds:
            if key in options and (type(options[key]) is not int or not minimum <= options[key] <= maximum):
                raise ValueError(
                    f"organizations.{section}.{key} must be an integer from {minimum} to {maximum}"
                )
        if section == "elections" and options.get("term_days", 30) < options.get("voting_days", 3) + 2:
            raise ValueError("organizations.elections must allow nomination before voting")
    economy = config.get("economy") or {}
    if not isinstance(economy, Mapping) or not economy.get("enabled", True):
        raise ValueError("organizations requires economy.enabled=true")
    long_run = config.get("long_run") or {}
    unit = str(long_run.get("unit", "day")).strip().lower() if isinstance(long_run, Mapping) else "day"
    if unit != "day":
        raise ValueError(f"organizations does not support long_run.unit={unit}; use day")
    for key in ("distributed", "cluster"):
        mode = config.get(key) or {}
        if isinstance(mode, Mapping) and mode.get("enabled", False):
            raise ValueError(
                "organizations does not support distributed worlds. "
                "持久组织仅支持单机运行，请在配置 → 持久组织中关闭分布式中继，并使用未分配节点的世界。"
            )
    seeds = block.get("seeds", [])
    if not isinstance(seeds, list) or any(not isinstance(seed, Mapping) for seed in seeds):
        raise ValueError("organizations.seeds must be a list of organization definitions")
    for seed in seeds:
        from gaworld.organizations.schemas import validate_command

        validate_command({**seed, "type": "create"})
    if config.get("stateful", False):
        _validate_persisted(config)


def _validate_persisted(config: Mapping[str, Any]) -> None:
    from gaworld.organizations.schemas import identity_fingerprint
    from gaworld.organizations.store import SCHEMA_VERSION

    memory = Path(config.get("memory_dir", "output/memory"))
    database = memory / "organizations.sqlite"
    if not database.exists():
        return
    try:
        with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
            meta = {key: json.loads(value) for key, value in db.execute("SELECT key,value FROM meta")}
        if meta.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("unsupported organization schema version")
        if meta.get("recovery_required") or meta.get("open_day") is not None:
            raise ValueError("organizations recovery_required: incomplete prior settlement")
        source = config.get("csv_path")
        if source and meta.get("population_source") not in (None, str(Path(source).resolve())):
            raise ValueError("organization population source changed")
        state_file = memory / "sim_state.json"
        state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
        ids = config.get("agent_ids") or []
        per_agent = state.get("agent_last_day", {})
        if ids and per_agent:
            start_day = max((per_agent.get(str(number), 0) for number in ids), default=0) + 1
        else:
            start_day = int(state.get("last_day", 0)) + 1
        if start_day <= meta.get("last_processed_day", 0):
            raise ValueError("resident clock precedes completed organization day")
        identities = meta.get("identities", {})
        if source and identities and Path(source).exists():
            with Path(source).open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    number = row.get("id", row.get("agent_id", ""))
                    if ids and str(number) not in {str(i) for i in ids}:
                        continue
                    if str(number) in identities:
                        row["id"] = int(number)
                        if identities[str(number)] != identity_fingerprint(row):
                            raise ValueError(f"organization resident identity mismatch for {number}")
    except (OSError, sqlite3.Error, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError(f"organizations recovery_required: unreadable state: {exc}") from exc
