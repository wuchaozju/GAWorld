"""Dashboard backend for the External Systems panel.

"External systems" are the parts of the world that exist *outside* the agents
and are not authored by them: the monetary/economic system, the external
environment generator (weather, macro news, policy, technology), and the
outward service connections the simulator dials into. Until now each was
observable only by opening a CSV in ``output/`` and editable only by hand-
patching ``dashboard_config.json``. This module makes both first-class.

Three design points, each of which was a trap worth naming:

**Path constants are read from ``world_paths`` at call time**, following
the precedent set by ``population_api``. The dashboard tests monkeypatch
``world_paths.REPO_ROOT`` onto a temp tree, and an import-time binding here would
capture the real repo path first and write into the user's ``output/``.

**Config edits are shape-coerced against the effective config, not
whitelisted field by field.** The economy subtree alone has ~120 leaves; a
hand-written validator for each would be longer than this file and would rot
the first time a knob is added. Instead an incoming patch is walked against
the current config: unknown keys are dropped and known ones are cast to the
type already there, so the panel can expose every knob without the backend
having to enumerate them.

**Runtime edits are queued, not written into the state artifacts.**
``output/economy/macro_state.json`` is an *output* of a run — the simulator
rebuilds macro state from config at ``on_simulation_start`` and never reads
that file back, so editing it would look like it worked and change nothing.
Real mid-run intervention goes through the queue in ``gaworld.economy.finance``
(``interventions.json``), which the running simulator consumes at each day
boundary.
"""

from __future__ import annotations

import csv
import http.client
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

from gaworld.apps import world_paths
from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.dashboard.external")

#: Top-level config subtrees each panel may read and write. Anything outside
#: this map is rejected: the panel edits external systems, not the whole config.
CONFIG_SECTIONS: dict[str, tuple[str, ...]] = {
    "currency": ("economy",),
    "environment": ("external_environment", "environment", "policy_events", "work_technology"),
    "services": (
        "external_environment_service",
        "environment_server",
        "external_rag",
        "news",
        "distributed",
    ),
    "public": ("public_sector",),
}

#: Every editable subtree, flattened.
EDITABLE_KEYS: tuple[str, ...] = tuple(
    key for keys in CONFIG_SECTIONS.values() for key in keys
) + ("llm",)

#: How many rows of each history artifact the overview carries. The audit and
#: ledger files grow one row per agent per day; a 100-agent 365-day run is
#: 36,500 rows and the browser does not need them to draw a trend line.
_AUDIT_ROWS = 120
_LEDGER_DAYS = 120
_TIMELINE_DAYS = 8


# ---------------------------------------------------------------------------
# Repo / config access (late-bound; see module docstring)
# ---------------------------------------------------------------------------


def _effective_config() -> dict[str, Any]:
    return world_paths.effective_config()


def _repo_path(*parts: str) -> str:
    return os.path.join(world_paths.REPO_ROOT, *parts)


def _economy_cfg(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg if cfg is not None else _effective_config()
    economy = cfg.get("economy", {})
    return economy if isinstance(economy, dict) else {}


def _economy_dir(cfg: dict[str, Any] | None = None) -> str:
    return _repo_path(_economy_cfg(cfg).get("output_dir", "output/economy"))


def _environment_dir(cfg: dict[str, Any] | None = None) -> str:
    cfg = cfg if cfg is not None else _effective_config()
    return _repo_path(str(cfg.get("environment_output_dir", "output/environment")))


def _read_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def _read_csv_tail(path: str, limit: int) -> list[dict[str, str]]:
    try:
        with open(path, "r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
    except (OSError, csv.Error):
        return []
    return rows[-limit:] if limit and len(rows) > limit else rows


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _wire_safe(value: Any) -> Any:
    """Make a payload survive ``JSON.parse``.

    ``json.dumps`` emits a bare ``Infinity`` token for ``float("inf")`` and the
    browser rejects the *entire* response — and the economy config genuinely
    contains one: the open-ended top tax bracket. Sending it as the string
    ``"Infinity"`` keeps it visible and round-trips losslessly, because
    ``float("Infinity")`` on the way back in is the same value.
    """
    if isinstance(value, float):
        if value != value:
            return None
        if value == float("inf"):
            return "Infinity"
        if value == float("-inf"):
            return "-Infinity"
        return value
    if isinstance(value, dict):
        return {key: _wire_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_wire_safe(item) for item in value]
    return value


# ---------------------------------------------------------------------------
# Currency system — observe
# ---------------------------------------------------------------------------


def _gini(values: list[float]) -> float | None:
    """Gini over non-negative wealth. ``None`` when it is not defined."""
    items = sorted(max(0.0, v) for v in values)
    total = sum(items)
    if len(items) < 2 or total <= 0:
        return None
    weighted = sum((index + 1) * value for index, value in enumerate(items))
    n = len(items)
    return round((2.0 * weighted) / (n * total) - (n + 1.0) / n, 4)


def _wealth_summary(economy_dir: str) -> dict[str, Any]:
    rows = _read_csv_tail(os.path.join(economy_dir, "wealth_snapshot.csv"), 0)
    if not rows:
        return {"agents": 0}
    balances = [_num(row.get("balance")) for row in rows]
    debts = [_num(row.get("debt")) for row in rows]
    housing = [_num(row.get("housing_fund")) for row in rows]
    balances_sorted = sorted(balances)
    middle = len(balances_sorted) // 2
    median = (
        balances_sorted[middle]
        if len(balances_sorted) % 2
        else (balances_sorted[middle - 1] + balances_sorted[middle]) / 2.0
    )
    return {
        "agents": len(rows),
        "currency": (rows[0].get("currency") or "CNY"),
        "total_balance": round(sum(balances), 2),
        "total_debt": round(sum(debts), 2),
        "total_housing_fund": round(sum(housing), 2),
        "mean_balance": round(sum(balances) / len(balances), 2),
        "median_balance": round(median, 2),
        "min_balance": round(min(balances), 2),
        "max_balance": round(max(balances), 2),
        "gini": _gini(balances),
        "indebted_agents": sum(1 for value in debts if value > 0),
    }


def _ledger_by_day(economy_dir: str) -> list[dict[str, float]]:
    """Collapse the per-agent daily ledger into one row per day."""
    rows = _read_csv_tail(os.path.join(economy_dir, "daily_ledger.csv"), 0)
    days: dict[int, dict[str, float]] = {}
    for row in rows:
        try:
            day = int(_num(row.get("day")))
        except (TypeError, ValueError):
            continue
        bucket = days.setdefault(
            day, {"day": day, "income": 0.0, "expense": 0.0, "balance": 0.0, "agents": 0}
        )
        bucket["income"] += _num(row.get("income"))
        bucket["expense"] += _num(row.get("expense"))
        bucket["balance"] += _num(row.get("balance"))
        bucket["agents"] += 1
    ordered = [days[key] for key in sorted(days)][-_LEDGER_DAYS:]
    for bucket in ordered:
        bucket["income"] = round(bucket["income"], 2)
        bucket["expense"] = round(bucket["expense"], 2)
        bucket["balance"] = round(bucket["balance"], 2)
        bucket["net"] = round(bucket["income"] - bucket["expense"], 2)
    return ordered


def _conservation(economy_dir: str) -> dict[str, Any]:
    rows = _read_csv_tail(os.path.join(economy_dir, "conservation_audit.csv"), _AUDIT_ROWS)
    parsed = [
        {
            "day": int(_num(row.get("day"))),
            "agents_total": _num(row.get("agents_total")),
            "firms": _num(row.get("firms")),
            "government": _num(row.get("government")),
            "bank": _num(row.get("bank")),
            "system_total": _num(row.get("system_total")),
            "drift": _num(row.get("drift")),
        }
        for row in rows
    ]
    latest = parsed[-1] if parsed else None
    return {
        "rows": parsed,
        "latest": latest,
        "max_abs_drift": round(max((abs(row["drift"]) for row in parsed), default=0.0), 2),
        "ok": all(abs(row["drift"]) < 0.01 for row in parsed) if parsed else None,
    }


def currency_runtime() -> dict[str, Any]:
    """Everything observable about the money system after the latest run."""
    economy_dir = _economy_dir()
    sectors_payload = _read_json(os.path.join(economy_dir, "sectors.json"), {})
    sectors_payload = sectors_payload if isinstance(sectors_payload, dict) else {}
    macro = _read_json(os.path.join(economy_dir, "macro_state.json"), {})
    return {
        "macro": macro if isinstance(macro, dict) else {},
        "sectors": sectors_payload.get("sectors", {}) if isinstance(sectors_payload.get("sectors"), dict) else {},
        "money_stock": {
            "initial_system_total": sectors_payload.get("initial_system_total"),
            "final_system_total": sectors_payload.get("final_system_total"),
            "intervention_injected_total": sectors_payload.get("intervention_injected_total", 0.0),
        },
        "conservation": _conservation(economy_dir),
        "wealth": _wealth_summary(economy_dir),
        "ledger": _ledger_by_day(economy_dir),
        "output_dir": os.path.relpath(economy_dir, world_paths.REPO_ROOT),
        "interventions": interventions(),
    }


# ---------------------------------------------------------------------------
# Environment system — observe
# ---------------------------------------------------------------------------


_TRAFFIC_TICKS = 96


def traffic_runtime() -> dict[str, Any]:
    """Road congestion over the recent ticks, from ``traffic.tick.jsonl``.

    Written only while ``CONFIG["traffic"]["enabled"]`` is on, so an absent
    file means the layer is off — which is a different statement from "the
    roads were clear" and is reported as such.
    """
    records_dir = str(world_paths.records_dir())
    path = os.path.join(records_dir, "traffic.tick.jsonl")
    rows: list[dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(record, dict):
                    rows.append(record)
    except OSError:
        return {"available": False, "ticks": []}

    recent = rows[-_TRAFFIC_TICKS:]
    peaks = [_num(row.get("congestion_max"), 1.0) for row in rows]
    congested = [row for row in rows if int(row.get("edges_congested", 0) or 0) > 0]
    return {
        "available": True,
        "ticks": recent,
        "tick_count": len(rows),
        "congested_ticks": len(congested),
        "peak_congestion": round(max(peaks), 3) if peaks else 1.0,
        "peak_flow_pcu": round(max(_num(r.get("flow_pcu")) for r in rows), 1) if rows else 0.0,
        # The reading that matters most on a small population: if this is 0,
        # the roads never filled up and every trip ran at free flow.
        "ever_congested": bool(congested),
        "records_path": os.path.relpath(path, world_paths.REPO_ROOT),
    }


def environment_runtime() -> dict[str, Any]:
    """Recent days of the generated external-environment timeline."""
    path = os.path.join(_environment_dir(), "timeline.jsonl")
    days: list[dict[str, Any]] = []
    ticks = 0
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(record, dict):
                    continue
                if record.get("scope") == "day":
                    days.append(record)
                else:
                    ticks += 1
    except OSError:
        return {"days": [], "tick_records": 0, "latest_day": None, "available": False}

    recent = days[-_TIMELINE_DAYS:]
    type_counts: dict[str, int] = {}
    severities: list[float] = []
    for record in days:
        for event in record.get("events", []) or []:
            if not isinstance(event, dict):
                continue
            key = str(event.get("type", "other"))
            type_counts[key] = type_counts.get(key, 0) + 1
            severities.append(_num(event.get("severity")))
    return {
        "available": True,
        "days": recent,
        "day_count": len(days),
        "tick_records": ticks,
        "latest_day": days[-1].get("day") if days else None,
        "event_type_counts": type_counts,
        "mean_severity": round(sum(severities) / len(severities), 3) if severities else None,
        "timeline_path": os.path.relpath(path, world_paths.REPO_ROOT),
    }


# ---------------------------------------------------------------------------
# Outward services — observe
# ---------------------------------------------------------------------------


def _probe_timeout(value: Any, default: float) -> float:
    """The panel probes sequentially, independently of simulation timeouts."""
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return min(10.0, max(1.0, seconds)) if math.isfinite(seconds) else default


def _health_targets(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    service = cfg.get("external_environment_service", {})
    service = service if isinstance(service, dict) else {}
    distributed = cfg.get("distributed", {})
    distributed = distributed if isinstance(distributed, dict) else {}
    relay = distributed.get("relay", {})
    relay = relay if isinstance(relay, dict) else {}
    return [
        {
            "id": "external_environment_service",
            "label": "外部环境服务",
            "url": str(service.get("base_url", "")).rstrip("/") + "/health",
            "enabled": bool(service.get("enabled", False)),
            "timeout": _probe_timeout(service.get("timeout"), 6),
        },
        {
            "id": "distributed_relay",
            "label": "分布式中继",
            "url": str(relay.get("base_url", "")).rstrip("/") + "/health",
            "enabled": bool(distributed.get("enabled", False)),
            "timeout": _probe_timeout(relay.get("timeout"), 3),
        },
    ]


def _valid_probe_url(url: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(url)
        return (
            parts.scheme in {"http", "https"}
            and bool(parts.hostname)
            and parts.port != 0
            and not parts.query
            and not parts.fragment
            and not re.search(r"[\x00-\x20\x7f]", url)
        )
    except ValueError:  # Malformed IPv6 literal or invalid port.
        return False


def service_health() -> dict[str, Any]:
    """Probe each configured outward endpoint. Never raises on a dead host."""
    results = []
    for target in _health_targets(_effective_config()):
        record = {key: target[key] for key in ("id", "label", "url", "enabled")}
        results.append(record)
        if not target["enabled"]:
            record.update({"status": "disabled", "detail": "配置里没启用"})
            continue
        if not _valid_probe_url(target["url"]):
            record.update({"status": "invalid", "detail": "地址无效"})
            continue
        started = time.monotonic()
        try:
            with urllib.request.urlopen(target["url"], timeout=target["timeout"]) as response:
                record.update(
                    {
                        "status": "ok" if 200 <= response.status < 300 else "error",
                        "detail": f"HTTP {response.status}",
                    }
                )
        except urllib.error.HTTPError as exc:
            # HTTPError subclasses URLError but proves the service responded.
            exc.close()
            record.update({"status": "error", "detail": f"HTTP {exc.code}"})
        except (OSError, ValueError, http.client.HTTPException) as exc:
            record.update({"status": "down", "detail": str(exc)[:200]})
        record["latency_ms"] = int((time.monotonic() - started) * 1000)
    return {"targets": results, "checked_at": time.strftime("%Y-%m-%d %H:%M:%S")}


def _services_runtime(cfg: dict[str, Any]) -> dict[str, Any]:
    llm = cfg.get("llm", {})
    llm = llm if isinstance(llm, dict) else {}
    providers = llm.get("providers", {})
    news = cfg.get("news", {})
    news = news if isinstance(news, dict) else {}
    cache_path = _repo_path(str(news.get("cache_path", "data/news_cache.json")))
    cache = _read_json(cache_path, {})
    return {
        "llm_providers": sorted(providers.keys()) if isinstance(providers, dict) else [],
        "llm_routing": llm.get("routing", {}),
        "news_cache": {
            "path": os.path.relpath(cache_path, world_paths.REPO_ROOT),
            "entries": len(cache) if isinstance(cache, (dict, list)) else 0,
            "exists": os.path.exists(cache_path),
        },
        "targets": [
            {key: target[key] for key in ("id", "label", "url", "enabled")}
            for target in _health_targets(cfg)
        ],
    }


# ---------------------------------------------------------------------------
# Public sector — observe
# ---------------------------------------------------------------------------


_PUBLIC_DAYS = 120


def _read_records(table: str) -> list[dict[str, Any]]:
    path = os.path.join(str(world_paths.records_dir()), f"{table}.jsonl")
    rows: list[dict[str, Any]] = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(record, dict):
                    rows.append(record)
    except OSError:
        return []
    return rows


def _live_run() -> dict[str, Any]:
    from gaworld.apps import kernel_api
    from gaworld.kernel import remote

    data = remote.read(kernel_api._queue_path())
    running = remote.is_running(data)
    registered = data.get("registered", [])
    return {
        "running": running,
        # Only a run started with the public sector on registers the switch.
        "can_switch": running and SWITCH_INTERVENTION in registered,
        "can_decree": running and DECREE_INTERVENTION in registered,
        "can_broadcast": running and BROADCAST_INTERVENTION in registered,
    }


def _latest_run_rows() -> tuple[str | None, dict[str, list[dict[str, Any]]]]:
    """Scope the overview to one simulation, then take the display windows.

    Every start writes a change before the first settlement. Fall back to
    the other logs for partial archives. The standalone history routes keep
    returning records across runs.
    """
    history: dict[str, list[dict[str, Any]]] = {}
    latest: str | None = None
    for field, table, limit in (
        ("changes", "change", None),
        ("daily", "daily", _PUBLIC_DAYS),
        ("decrees", "decree", None),
        ("broadcasts", "broadcast", None),
        ("fiscal", "fiscal", _PUBLIC_DAYS),
        ("metrics", "metrics", _PUBLIC_DAYS),
        ("commitments", "commitment", _PUBLIC_DAYS),
        ("opinion", "opinion", _PUBLIC_DAYS),
        ("elections", "election", 50),
    ):
        rows = _read_records(f"public_sector.{table}")
        if latest is None:
            latest = next((row["run"] for row in reversed(rows) if row.get("run")), None)
            if latest is not None:
                # Untagged legacy rows cannot be assigned to this run.
                for legacy in history.values():
                    legacy.clear()
        if latest is not None:
            rows = [row for row in rows if row.get("run") == latest]
        history[field] = rows[-limit:] if limit else rows
    return latest, history


def _merged_broadcasts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per announcement, keeping the newest delivery count.

    The table is append-only and an announcement is written once when it is
    sent and again whenever more residents have read it, so the rows for one
    announcement are collapsed to the last one.
    """
    merged: dict[int, dict[str, Any]] = {}
    for row in rows:
        seq = int(row.get("seq") or 0)
        merged[seq] = row
    return [merged[seq] for seq in sorted(merged)]


def _inherited_governments() -> set[str]:
    """A world may override a shared government, but cannot remove its definition."""
    from gaworld.public_sector import policy

    if not world_paths.current_world():
        return set()
    return set(policy.governments(world_paths.dashboard_config())).difference(_default_governments())


def _announced_program(
    gid: str,
    profile: dict[str, Any],
    change: dict[str, Any],
    settlement: dict[str, Any],
    decrees: list[dict[str, Any]],
    minimums: dict[str, float],
) -> dict[str, Any]:
    """Reconstruct the incumbent's programme even after edits to the next run."""
    from gaworld.public_sector import policy

    def stamp(row: dict[str, Any]) -> tuple[float, str]:
        return _num(row.get("day", row.get("_day"))), str(row.get("_time") or "")

    name = str(change.get("name") or profile.get("name") or gid)
    snapshot = change.get("policies")
    since = stamp(change)
    target = settlement.get("target_policies")
    if isinstance(target, dict) and settlement.get("government", gid) == gid and stamp(settlement) >= since:
        snapshot = target
        since = stamp(settlement)
    # The daily target already includes earlier decrees and any national
    # standards in force at settlement. Only newer orders can change it.
    if isinstance(snapshot, dict):
        profile = {"policies": snapshot}
        if not settlement:
            # Before day one, the change itself includes the original floors.
            # Reapplying freshly edited standards would rewrite history.
            minimums = {}
    overlay = {
        str(row["lever"]): row.get("to")
        for row in decrees
        if row.get("government") == gid and row.get("lever") and stamp(row) >= since
    }
    announced = policy.policies_with(profile, overlay, minimums)
    return {
        "announced_name": name,
        "has_policy_snapshot": isinstance(snapshot, dict),
        "announced_policies": announced,
        "announced_summary": policy.policy_lines(announced),
        "announced_brief": policy.brief({**profile, "name": name, "policies": announced}),
    }


def public_runtime(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """The configured governments side by side, and what the last run recorded."""
    from gaworld.public_sector import policy

    cfg = cfg if cfg is not None else _effective_config()
    section = cfg.get("public_sector")
    if not isinstance(section, dict):
        section = {}
    defaults = _default_governments()
    inherited = _inherited_governments()
    latest, history = _latest_run_rows()
    history["broadcasts"] = _merged_broadcasts(history["broadcasts"])
    daily = history["daily"]
    change = history["changes"][-1] if history["changes"] else {}
    settlement = daily[-1] if daily else {}
    decrees = history["decrees"]
    totals: dict[str, float] = {}
    for row in daily:
        for key, value in (row.get("transfers") or {}).items():
            totals[key] = round(totals.get(key, 0.0) + _num(value), 2)

    # The government in office is the one the *running* simulation answers to,
    # which a mid-run change of government can differ from the configured one.
    running_gid = str(
        change.get("government")
        or settlement.get("government")
        or (decrees[-1].get("government") if decrees else None)
        or section.get("government")
        or "baseline"
    )
    # A decree rewrites the running government's policy, not the config file:
    # overlay it so the panel shows what the city is actually living under.
    overlay: dict[str, Any] = {}
    for row in decrees:
        if str(row.get("government") or "") == running_gid:
            overlay[str(row.get("lever") or "")] = row.get("to")

    next_minimums = policy.national_minimums(cfg.get("country") or {})
    minimums = policy.national_minimums(settlement.get("country") or {}) if daily else next_minimums
    profiles = policy.governments(cfg)
    governments = []
    for gid, gov in profiles.items():
        decreed = gid == running_gid and bool(overlay)
        policies = policy.policies_with(gov, overlay if decreed else None, minimums)
        governments.append(
            {
                "id": gid,
                "name": str(gov.get("name") or gid),
                "description": str(gov.get("description") or ""),
                "policies": policies,
                "summary": policy.policy_lines(policies),
                "brief": policy.brief({**gov, "policies": policies}),
                "builtin": gid in defaults,
                "inherited": gid in inherited,
                "running": gid == running_gid,
                "decreed": decreed,
            }
        )
    return {
        "run": latest,
        "minimums": next_minimums,
        "enabled": policy.enabled(cfg),
        "government": running_gid,
        "next_government": str(section.get("government") or "baseline"),
        "schedule": section.get("schedule") or [],
        "governments": governments,
        "levers": policy.levers(),
        "transfer_totals": totals,
        "latest_balance": settlement.get("government_balance"),
        # What the government announced against what the residents bear: the
        # gap is the ministries' execution, and it is the point of the panel.
        **_announced_program(
            running_gid, profiles.get(running_gid, {}), change, settlement, decrees, minimums
        ),
        "effective_policies": dict(settlement.get("effective_policies") or {}),
        **history,
        "live": _live_run(),
        "records_path": os.path.relpath(
            os.path.join(str(world_paths.records_dir()), "public_sector.daily.jsonl"), world_paths.REPO_ROOT
        ),
    }


def public_fiscal(limit: int = 120) -> dict[str, Any]:
    """The government's daily books: revenue, outlay, debt."""
    rows = _read_records("public_sector.fiscal")
    return {"rows": rows[-max(1, int(limit or 120)):], "records_path": _records_path("public_sector.fiscal")}


def public_metrics(limit: int = 120) -> dict[str, Any]:
    """The day's performance numbers: unemployment, gini, median income."""
    rows = _read_records("public_sector.metrics")
    return {"rows": rows[-max(1, int(limit or 120)):], "records_path": _records_path("public_sector.metrics")}


def public_commitments(limit: int = 120) -> dict[str, Any]:
    """The promises in force, and the ones broken."""
    rows = _read_records("public_sector.commitment")
    return {"rows": rows[-max(1, int(limit or 120)):], "records_path": _records_path("public_sector.commitment")}


def public_opinion(limit: int = 120) -> dict[str, Any]:
    """The day's opinion: support, trust, and what the residents complain about."""
    rows = _read_records("public_sector.opinion")
    return {"rows": rows[-max(1, int(limit or 120)):], "records_path": _records_path("public_sector.opinion")}


def public_elections(limit: int = 50) -> dict[str, Any]:
    """Every election held in this world, and who won."""
    rows = _read_records("public_sector.election")
    return {"rows": rows[-max(1, int(limit or 50)):], "records_path": _records_path("public_sector.election")}


def _records_path(table: str) -> str:
    return os.path.relpath(
        os.path.join(str(world_paths.records_dir()), f"{table}.jsonl"), world_paths.REPO_ROOT
    )


def _default_governments() -> dict[str, Any]:
    from gaworld.settings.public_sector import public_sector_settings

    return public_sector_settings()["public_sector"]["governments"]


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------


def _section_config(cfg: dict[str, Any], section: str) -> dict[str, Any]:
    return {key: cfg.get(key) for key in CONFIG_SECTIONS[section] if key in cfg}


def _field_labels(*trees: Any) -> dict[str, dict[str, str]]:
    """``key -> {zh, en}`` for every leaf and branch name in ``trees``.

    The labels come from :mod:`gaworld.settings.config_docs`, which is the same
    table the 配置 panel uses and is already bilingual. This page used to keep
    its own 195-entry copy, 182 of which were byte-identical to that table — a
    second source of truth for the same strings, and one that would silently
    miss any knob added after it was written. Both languages travel together so
    the browser can switch without refetching.
    """
    from gaworld.settings import config_docs

    labels: dict[str, dict[str, str]] = {}

    def visit(node: Any, prefix: str) -> None:
        if not isinstance(node, dict):
            return
        for key, value in node.items():
            name = str(key)
            path = f"{prefix}.{name}" if prefix else name
            # A full-path label wins in the browser too: `schedule` is a model
            # task under llm.routing but a list of elections under public_sector.
            if path != name and path in config_docs.LABELS:
                labels[path] = {"zh": config_docs.label_for(path), "en": config_docs.label_en_for(path)}
            if name not in labels:
                zh = config_docs.label_for(name)
                en = config_docs.label_en_for(name)
                # label_for falls back to the raw key; nothing to send then.
                if zh != name or en:
                    labels[name] = {"zh": zh, "en": en or zh}
            visit(value, path)

    for tree in trees:
        visit(tree, "")
    return labels


def _panel_context() -> dict[str, Any]:
    """Mirror the dashboard's POST guard. The guard still enforces every write."""
    from gaworld.accounts import policy
    from gaworld.accounts.context import USER

    world = world_paths.current_world()
    user = USER.get()
    level = policy.required("POST", "/api/external-systems/config")
    can_edit = user is None or (user.get("email_verified", True) and policy.allows(user, level, world))
    return {"world_id": str((world or {}).get("id") or ""), "can_edit": bool(can_edit)}


def overview() -> dict[str, Any]:
    cfg = _effective_config()
    services_config = _section_config(cfg, "services")
    llm = cfg.get("llm", {})
    if isinstance(llm, dict) and isinstance(llm.get("routing"), dict):
        # Providers carry API keys; only the routing table is editable here.
        services_config["llm"] = {"routing": llm["routing"]}
    currency_config = _section_config(cfg, "currency")
    environment_config = _section_config(cfg, "environment")
    public_config = _section_config(cfg, "public")
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "context": _panel_context(),
        "labels": _field_labels(currency_config, environment_config, services_config, public_config),
        "currency": {
            "config": currency_config,
            "runtime": currency_runtime(),
        },
        "environment": {
            "config": environment_config,
            "runtime": environment_runtime(),
            "traffic": traffic_runtime(),
        },
        "services": {
            "config": services_config,
            "runtime": _services_runtime(cfg),
        },
        "public": {
            "config": public_config,
            "runtime": public_runtime(cfg),
        },
    }


# ---------------------------------------------------------------------------
# Config editing
# ---------------------------------------------------------------------------


def _coerce_like(current: Any, incoming: Any, path: str, dropped: list[str]) -> Any:
    """Cast ``incoming`` to the shape ``current`` already has.

    Unknown dict keys and un-castable scalars are dropped (and reported) rather
    than written through: a typo in the panel should not silently plant a key
    the simulator will never read.
    """
    if isinstance(current, dict):
        if not isinstance(incoming, dict):
            dropped.append(path)
            return None
        result = {}
        for key, value in incoming.items():
            child = f"{path}.{key}" if path else str(key)
            if key not in current:
                dropped.append(child)
                continue
            coerced = _coerce_like(current[key], value, child, dropped)
            if coerced is not None or current[key] is None:
                result[key] = coerced
        return result or None
    if isinstance(current, bool):
        if isinstance(incoming, bool):
            return incoming
        if isinstance(incoming, str) and incoming.lower() in ("true", "false"):
            return incoming.lower() == "true"
        dropped.append(path)
        return None
    if isinstance(current, (int, float)):
        try:
            value = float(incoming)
        except (TypeError, ValueError):
            dropped.append(path)
            return None
        if value != value:  # NaN is never a legitimate config value
            dropped.append(path)
            return None
        # Infinity is: the top tax bracket and the last engel-curve row use it
        # as "no upper bound". `float("Infinity")` accepts the wire form back.
        if value in (float("inf"), float("-inf")):
            return value
        return int(value) if isinstance(current, int) and float(value).is_integer() else value
    if isinstance(current, (list, tuple)):
        if not isinstance(incoming, list):
            dropped.append(path)
            return None
        return _json_safe(incoming, path, dropped)
    if isinstance(current, str):
        if isinstance(incoming, (str, int, float)):
            return str(incoming)
        dropped.append(path)
        return None
    if current is None:
        # A ``None`` default carries no type information; accept any JSON value.
        return _json_safe(incoming, path, dropped)
    dropped.append(path)
    return None


def _json_safe(value: Any, path: str, dropped: list[str]) -> Any:
    """Accept only plain JSON data, so nothing exotic reaches the config file."""
    if isinstance(value, str) and value in ("Infinity", "-Infinity"):
        # The wire form of an unbounded tax bracket / engel-curve row. Left as
        # a string it would silently break the numeric comparison that reads it.
        return float(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_json_safe(item, path, dropped) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item, path, dropped) for key, item in value.items()}
    dropped.append(path)
    return None


def sanitize_config_patch(payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Shape-coerce an incoming patch against the effective config."""
    if not isinstance(payload, dict):
        raise ValueError("config patch must be an object")
    cfg = _effective_config()
    patch: dict[str, Any] = {}
    dropped: list[str] = []
    for key, value in payload.items():
        if key not in EDITABLE_KEYS:
            dropped.append(str(key))
            continue
        if key == "llm":
            # Only the routing table; provider credentials stay out of reach.
            routing = value.get("routing") if isinstance(value, dict) else None
            if isinstance(routing, dict):
                current = cfg.get("llm", {}).get("routing", {})
                coerced = _coerce_like(current, routing, "llm.routing", dropped)
                if coerced:
                    patch["llm"] = {"routing": coerced}
            else:
                dropped.append("llm")
            continue
        if key == "public_sector":
            coerced = _public_patch(cfg, value)
        else:
            coerced = _coerce_like(cfg.get(key), value, str(key), dropped)
        if coerced is not None:
            patch[key] = coerced
    return patch, dropped


def _config_layer() -> dict[str, Any]:
    """Read only this world's overrides, without copying shared defaults into it."""
    from gaworld import worlds

    world = world_paths.current_world()
    return worlds.read_config(world_paths.REPO_ROOT, world["id"]) if world else world_paths.dashboard_config()


def save_config(payload: dict[str, Any]) -> dict[str, Any]:
    """Merge a sanitized patch into the active configuration layer."""
    patch, dropped = sanitize_config_patch(payload)
    if not patch:
        return {"saved": False, "dropped": dropped, "config": _panel_configs()}
    current = _config_layer()
    world_paths.deep_update(current, patch)
    world_paths.atomic_write_json(world_paths.config_path(), current)
    _LOG.info("external-systems config patch applied: %s", sorted(patch))
    return {"saved": True, "dropped": dropped, "applied": sorted(patch), "config": _panel_configs()}


def _public_schedule(rows: Any, known: dict[str, Any]) -> list[dict[str, Any]]:
    """A coarse step can apply several overdue changes in their stored order."""
    if not isinstance(rows, list):
        raise ValueError("换届安排必须是数组")
    by_day = {}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or row.keys() - {"day", "government", "note"}:
            raise ValueError(f"换届安排第 {index} 行请填写日期、政府和可选备注")
        day = _intervention_integer(row.get("day"), f"换届安排第 {index} 行的天数", 1)
        if day in by_day:
            raise ValueError(f"第 {day} 天只能安排一次换届")
        gid = row.get("government")
        if not isinstance(gid, str) or gid not in known:
            raise ValueError(f"换届安排第 {index} 行没有这个政府：{gid}")
        if not isinstance(row.get("note", ""), str):
            raise ValueError(f"换届安排第 {index} 行的备注必须是文字")
        by_day[day] = {**row, "day": day}
    return [by_day[day] for day in sorted(by_day)]


def _public_lever(key: str, value: Any) -> Any:
    """Validate against the catalogue, even after a nullable lever was set."""
    from gaworld.public_sector import policy

    spec = policy.LEVERS.get(key)
    if not spec:
        raise ValueError(f"没有这项政策：{key}")
    if value is None and spec["neutral"] is None:
        return None
    label = spec["label"]
    pair = spec["kind"] == "pair"
    if pair and (not isinstance(value, list) or len(value) != 2):
        raise ValueError(f"{label}需要下限和上限两个数")
    numbers = [_intervention_number(item, label) for item in (value if pair else [value])]
    if any(not spec["min"] <= n <= spec["max"] for n in numbers):
        raise ValueError(f"{label}须在 {spec['min']:g} 至 {spec['max']:g} 之间")
    if pair and numbers[0] > numbers[1]:
        raise ValueError(f"{label}下限不能高于上限")
    return numbers if pair else numbers[0]


def _public_option(key: str, value: Any) -> Any:
    choices = {
        "deficit_policy": ("debt", "austerity", "freeze"),
        "opinion_source": ("llm", "deterministic"),
        "elections_mode": ("off", "scheduled", "event"),
    }
    if key in choices:
        if value not in choices[key]:
            raise ValueError(f"{key} 只能选 {'、'.join(choices[key])}")
        return value
    if key == "execution_delay_days":
        return _intervention_integer(value, "政策生效滞后天数", 0)
    if key not in ("deficit_limit", "admin_cost_rate", "execution_rate"):
        raise ValueError(f"没有这个政府选项：{key}")
    number = _intervention_number(value, key)
    if number < 0:
        raise ValueError(f"{key} 不能为负")
    if key != "deficit_limit" and number > 1:
        raise ValueError(f"{key} 不能超过 1")
    return number


def _public_promises(rows: Any) -> list[dict[str, Any]]:
    """A winning candidate's promises must each have a scalar floor."""
    from gaworld.public_sector import commitments, policy

    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("竞选承诺必须是对象数组")
    commitments.validate(rows)
    result = []
    for row in rows:
        key = row["lever"]
        if not isinstance(key, str) or key not in policy.LEVERS or policy.LEVERS[key]["kind"] == "pair":
            raise ValueError(f"竞选承诺需要一项有单个数值的政策：{key}")
        if row.keys() - {"lever", "floor", "eligible", "note"} or not isinstance(row.get("note", ""), str):
            raise ValueError("竞选承诺只能填写政策、下限、适用人群和文字备注")
        result.append({**row, "floor": _public_lever(key, row["floor"])})
    return result


def _public_patch(cfg: dict[str, Any], incoming: Any) -> dict[str, Any] | None:
    """Reject a partial government edit before any of the request is saved."""
    from gaworld.public_sector import policy

    if not isinstance(incoming, dict):
        raise ValueError("公共部门配置必须是对象")
    known = policy.governments(cfg)
    pending = dict(incoming)
    if "government" in pending:
        gid = pending["government"]
        if not isinstance(gid, str) or gid not in known:
            raise ValueError(f"没有这个政府：{gid}")
    dropped: list[str] = []
    result: dict[str, Any] = {}
    if "schedule" in pending:
        result["schedule"] = _public_schedule(pending.pop("schedule"), known)
    options = pending.pop("options", {})
    if not isinstance(options, dict):
        raise ValueError("政府选项必须是对象")
    if options:
        result["options"] = {key: _public_option(key, value) for key, value in options.items()}
    governments = pending.pop("governments", {})
    if not isinstance(governments, dict):
        raise ValueError("政府清单必须是对象")
    for gid, changes in governments.items():
        if gid not in known or not isinstance(changes, dict):
            raise ValueError(f"政府配置无效：{gid}")
        fields = dict(changes)
        if "name" in fields and (not isinstance(fields["name"], str) or not fields["name"].strip()):
            raise ValueError("政府需要一个名称")
        policies = fields.pop("policies", {})
        if not isinstance(policies, dict):
            raise ValueError(f"{gid} 的政策必须是对象")
        promises = _public_promises(fields.pop("promises")) if "promises" in fields else None
        edit = _coerce_like(known[gid], fields, f"public_sector.governments.{gid}", dropped) or {}
        if promises is not None:
            edit["promises"] = promises
        if policies:
            edit["policies"] = {key: _public_lever(key, value) for key, value in policies.items()}
        if edit:
            result.setdefault("governments", {})[gid] = edit
    result.update(_coerce_like(cfg["public_sector"], pending, "public_sector", dropped) or {})
    if dropped:
        raise ValueError(f"政府配置无效：{'、'.join(dropped)}")
    return result or None


# ---------------------------------------------------------------------------
# Public sector — governments and the live switch
# ---------------------------------------------------------------------------

SWITCH_INTERVENTION = "public_sector.set_government"
DECREE_INTERVENTION = "public_sector.decree"
BROADCAST_INTERVENTION = "public_sector.broadcast"
_GOVERNMENT_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


def create_government(payload: dict[str, Any]) -> dict[str, Any]:
    """Add a government, starting from a copy of an existing one's policies."""
    from gaworld.public_sector import policy

    gid = payload["id"].strip().lower() if isinstance(payload.get("id"), str) else ""
    name = payload["name"].strip()[:40] if isinstance(payload.get("name"), str) else ""
    if not _GOVERNMENT_ID.match(gid):
        raise ValueError("政府的键名用小写字母开头，只含小写字母、数字和下划线（2–40 个字符）")
    if not name:
        raise ValueError("政府需要一个名称")
    cfg = _effective_config()
    known = policy.governments(cfg)
    if gid in known:
        raise ValueError(f"已经有键名为 {gid} 的政府")
    base_id = str(payload.get("base") or "baseline")
    if base_id not in known:
        raise ValueError(f"没有这个政府：{base_id}")
    government = {
        "name": name,
        "description": str(payload.get("description") or known[base_id].get("description") or "")[:300],
        "policies": dict(policy.policies_of(known[base_id])),
    }
    current = _config_layer()
    world_paths.deep_update(current, {"public_sector": {"governments": {gid: government}}})
    world_paths.atomic_write_json(world_paths.config_path(), current)
    _LOG.info("public sector: government %s created from %s", gid, base_id)
    return {"created": gid, "public": public_runtime()}


def delete_government(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove a government added in the panel. Built-in ones stay."""
    gid = str(payload.get("id") or "")
    if gid in _default_governments():
        raise ValueError("内置政府不能删除，可以直接改它的政策")
    if gid in _inherited_governments():
        raise ValueError(f"{gid} 继承自全局配置，当前世界只能修改其政策")
    cfg = _effective_config()
    section = cfg.get("public_sector") if isinstance(cfg.get("public_sector"), dict) else {}
    in_use = [str(section.get("government") or "baseline")]
    in_use += [str(e.get("government")) for e in section.get("schedule") or [] if isinstance(e, dict)]
    if gid in in_use:
        raise ValueError(f"{gid} 正在被选用或排在换届安排里，先换掉再删")
    current = _config_layer()
    stored = ((current.get("public_sector") or {}).get("governments") or {})
    if gid not in stored:
        raise ValueError(f"没有这个政府：{gid}")
    del stored[gid]
    world_paths.atomic_write_json(world_paths.config_path(), current)
    return {"deleted": gid, "public": public_runtime()}


def switch_government(payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Change the government of the running simulation at its next tick."""
    from gaworld.public_sector import policy

    gid = str(payload.get("government") or "")
    if gid not in policy.governments(_effective_config()):
        return {"error": f"没有这个政府：{gid}"}, 400
    kwargs = {"government": gid, "note": str(payload.get("note") or "")[:200]}
    return _enqueue_public(
        SWITCH_INTERVENTION,
        kwargs,
        off="正在运行的仿真没有打开公共部门，无法换届；打开后重新开始一轮",
        no_run="现在没有正在运行的仿真；要改下一次运行的政府，用「设为执政政府」",
    )


def _enqueue_public(name: str, kwargs: dict[str, Any], *, off: str, no_run: str) -> tuple[dict[str, Any], int]:
    """Queue a public-sector action for the running simulation.

    Two failures, told apart: the run has no public sector (the plugin never
    registered the intervention), or there is no run at all. Both are the
    caller's doing — the panel disables the button — so they are reported as
    409 rather than as a server error.
    """
    from gaworld.apps import kernel_api
    from gaworld.kernel import remote

    try:
        item = remote.enqueue(kernel_api._queue_path(), name, kwargs)
    except KeyError:
        return {"error": off}, 409
    except LookupError:
        return {"error": no_run}, 409
    return {"queued": item}, 202


def promulgate_policy(payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Promulgate one policy into the running simulation.

    The value is checked here, before it reaches the queue: a decree that
    named no lever, or one that named a lever with a value of the wrong
    shape, would otherwise be applied by the simulator and only fail there.
    """
    from gaworld.public_sector import policy

    lever = str(payload.get("lever") or "").strip()
    if lever not in policy.LEVERS:
        raise ValueError(f"没有这项政策：{lever or '（空）'}")
    value = policy.normalize_lever_value(lever, payload.get("value"))
    kwargs = {
        "lever": lever,
        "value": value,
        "note": str(payload.get("note") or "")[:200],
        "broadcast": bool(payload.get("broadcast")),
    }
    return _enqueue_public(
        DECREE_INTERVENTION,
        kwargs,
        off="正在运行的仿真没有打开公共部门，无法颁布政策；打开后重新开始一轮",
        no_run="现在没有正在运行的仿真，无法颁布政策",
    )


def broadcast_to_residents(payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Send a government announcement to every resident of the running city."""
    message = str(payload.get("message") or "").strip()
    if not message:
        raise ValueError("公告内容不能为空")
    kwargs = {"message": message[:400], "note": str(payload.get("note") or "")[:200]}
    return _enqueue_public(
        BROADCAST_INTERVENTION,
        kwargs,
        off="正在运行的仿真没有打开公共部门，无法广播；打开后重新开始一轮",
        no_run="现在没有正在运行的仿真，无法广播",
    )


def _panel_configs() -> dict[str, Any]:
    cfg = _effective_config()
    return {section: _section_config(cfg, section) for section in CONFIG_SECTIONS}


# ---------------------------------------------------------------------------
# Runtime interventions
# ---------------------------------------------------------------------------


def _intervention_path() -> str:
    from gaworld.economy import finance

    return os.path.join(_economy_dir(), finance.INTERVENTION_FILE)


def _queue_snapshot(path: str, queue: dict[str, Any]) -> dict[str, Any]:
    return {
        "pending": queue["pending"],
        "applied": queue["applied"][-20:],
        "path": os.path.relpath(path, world_paths.REPO_ROOT),
    }


def interventions() -> dict[str, Any]:
    from gaworld.economy import finance

    path = _intervention_path()
    return _queue_snapshot(path, finance.read_interventions(path))


def _intervention_number(value: Any, path: str) -> float:
    """Reject invalid inputs before any part of the intervention is queued."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{path} 必须是有限数值") from None
    if isinstance(value, bool) or not math.isfinite(number):
        raise ValueError(f"{path} 必须是有限数值")
    return number


def _intervention_integer(value: Any, path: str, minimum: int) -> int:
    try:
        number = int(value)
        integral = not isinstance(value, float) or value.is_integer()
        if integral and not isinstance(value, bool) and number >= minimum and math.isfinite(number):
            return number
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError(f"{path} 必须是大于等于 {minimum} 的整数")


def queue_intervention(payload: dict[str, Any]) -> dict[str, Any]:
    """Queue a macro / sector change for the running simulator to apply.

    Applied at the next simulated day boundary — or at ``day`` if given. When
    no simulation is running the entry simply waits for the next one.
    """
    from gaworld.economy import finance

    macro_raw = payload.get("macro", {})
    sector_raw = payload.get("sector_delta", {})
    if not isinstance(macro_raw, dict) or not isinstance(sector_raw, dict):
        raise ValueError("macro 和 sector_delta 必须是对象")
    for name in sector_raw:
        if name not in finance.SECTOR_NAMES:
            raise ValueError(f"未知的资金池：{name}")

    macro: dict[str, Any] = {}
    for field, cast in finance.MACRO_INTERVENTION_FIELDS.items():
        if field not in macro_raw or macro_raw[field] in ("", None):
            continue
        raw = macro_raw[field]
        if cast is str:
            if not isinstance(raw, str) or not raw.strip():
                raise ValueError(f"macro.{field} 必须是非空字符串")
            macro[field] = raw.strip()
        elif cast is int:
            minimum = 0 if field == "phase_day_counter" else 1
            macro[field] = _intervention_integer(raw, f"macro.{field}", minimum)
        else:
            macro[field] = _intervention_number(raw, f"macro.{field}")
    conditions = macro_raw.get("industry_conditions")
    if conditions is not None:
        if not isinstance(conditions, dict):
            raise ValueError("macro.industry_conditions 必须是对象")
        cleaned = {}
        for industry, value in conditions.items():
            if value in ("", None):
                continue
            cleaned[str(industry)] = _intervention_number(value, f"macro.industry_conditions.{industry}")
        if cleaned:
            macro["industry_conditions"] = cleaned

    sector_delta: dict[str, float] = {}
    for name in finance.SECTOR_NAMES:
        if name not in sector_raw or sector_raw[name] in ("", None):
            continue
        amount = round(_intervention_number(sector_raw[name], f"sector_delta.{name}"), 2)
        if amount:
            sector_delta[name] = amount
    if not math.isfinite(sum(sector_delta.values())):
        raise ValueError("部门余额增减量合计超出数值范围")

    if not macro and not sector_delta:
        raise ValueError("干预内容为空：至少要改一个宏观字段或部门余额")

    day = payload.get("day")
    day = None if day in ("", None) else _intervention_integer(day, "day", 1)

    entry = {
        "id": f"iv-{uuid.uuid4().hex[:8]}",
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "day": day,
        "note": str(payload.get("note", ""))[:200],
        "macro": macro,
        "sector_delta": sector_delta,
    }
    path = _intervention_path()
    queue = finance.append_intervention(path, entry)
    _LOG.info("queued economy intervention %s", entry["id"])
    return {"queued": entry, "interventions": _queue_snapshot(path, queue)}


def cancel_intervention(payload: dict[str, Any]) -> dict[str, Any]:
    """Drop one pending entry by id, or every pending entry when ``all``."""
    from gaworld.economy import finance

    target = None
    if payload.get("all") is not True:
        target = payload.get("id")
        if not isinstance(target, str) or not target.strip():
            raise ValueError("需要 id，或者 all=true")
    path = _intervention_path()
    removed, queue = finance.cancel_pending_interventions(path, target=target)
    return {"removed": removed, "interventions": _queue_snapshot(path, queue)}


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    del query
    if path == "/api/external-systems/overview":
        return _wire_safe(overview()), 200
    if path == "/api/external-systems/health":
        return service_health(), 200
    if path == "/api/external-systems/interventions":
        return _wire_safe(interventions()), 200
    if path == "/api/external-systems/public/fiscal":
        return _wire_safe(public_fiscal()), 200
    if path == "/api/external-systems/public/metrics":
        return _wire_safe(public_metrics()), 200
    if path == "/api/external-systems/public/commitments":
        return _wire_safe(public_commitments()), 200
    if path == "/api/external-systems/public/opinion":
        return _wire_safe(public_opinion()), 200
    if path == "/api/external-systems/public/elections":
        return _wire_safe(public_elections()), 200
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    payload = payload if isinstance(payload, dict) else {}
    try:
        if path == "/api/external-systems/config":
            return _wire_safe(save_config(payload.get("config", payload))), 200
        if path == "/api/external-systems/interventions":
            return _wire_safe(queue_intervention(payload)), 200
        if path == "/api/external-systems/interventions/cancel":
            return _wire_safe(cancel_intervention(payload)), 200
        if path == "/api/external-systems/public/governments":
            return _wire_safe(create_government(payload)), 200
        if path == "/api/external-systems/public/governments/delete":
            return _wire_safe(delete_government(payload)), 200
        if path == "/api/external-systems/public/switch":
            body, status = switch_government(payload)
            return _wire_safe(body), status
        if path == "/api/external-systems/public/decree":
            body, status = promulgate_policy(payload)
            return _wire_safe(body), status
        if path == "/api/external-systems/public/broadcast":
            body, status = broadcast_to_residents(payload)
            return _wire_safe(body), status
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


__all__ = [
    "BROADCAST_INTERVENTION",
    "CONFIG_SECTIONS",
    "DECREE_INTERVENTION",
    "SWITCH_INTERVENTION",
    "broadcast_to_residents",
    "cancel_intervention",
    "create_government",
    "currency_runtime",
    "delete_government",
    "environment_runtime",
    "handle_get",
    "handle_post",
    "interventions",
    "overview",
    "promulgate_policy",
    "public_runtime",
    "queue_intervention",
    "sanitize_config_patch",
    "save_config",
    "service_health",
    "switch_government",
]
