"""Runtime override loading for the legacy CONFIG dict."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def deep_update(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return base
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_update(base[key], value)
        else:
            base[key] = value
    return base


def load_env_override() -> dict[str, Any]:
    raw = os.environ.get("GAWORLD_CONFIG_OVERRIDES", "").strip()
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def load_json_override(path: str) -> dict[str, Any]:
    if not path:
        return {}
    target = str(path).strip()
    if not target:
        return {}
    if not os.path.isabs(target):
        target = str(PROJECT_ROOT / target)
    if not os.path.exists(target):
        return {}
    try:
        with open(target, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def load_environment_config(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    target = str(path).strip()
    if not target:
        return {}
    if not os.path.isabs(target):
        target = str(PROJECT_ROOT / target)
    if not os.path.exists(target):
        return {}
    try:
        with open(target, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}

    allowed: dict[str, Any] = {}
    if isinstance(payload.get("environment"), dict):
        allowed["environment"] = payload["environment"]
    if isinstance(payload.get("external_environment"), dict):
        allowed["external_environment"] = payload["external_environment"]
    if isinstance(payload.get("external_environment_service"), dict):
        allowed["external_environment_service"] = payload["external_environment_service"]
    if isinstance(payload.get("environment_server"), dict):
        allowed["environment_server"] = payload["environment_server"]
    return allowed


def coerce_positive_int_list(values: Any) -> list[int]:
    """A config list of ids as positive, de-duplicated ints, in order.

    Config values arrive as whatever the dashboard, a JSON override or a test
    wrote — ``"3"``, ``[1, "2", 2, 0, None]``, a bare ``5``. Anything that is
    not a positive integer is dropped rather than raising, because a typo in one
    id should cost that id, not the run.
    """
    if values is None:
        return []
    if not isinstance(values, (list, tuple, set)):
        values = [values]
    seen: set[int] = set()
    out: list[int] = []
    for raw in values:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value <= 0 or value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out


def switch_agent_city(layer: dict, city: str) -> None:
    """Keep the active city's table in routing.agents for CLI compatibility."""
    previous = layer.get("city") or ""
    llm = layer.get("llm") or {}
    if city == previous or not llm:
        return
    saved = llm.get("city_agents") or {}
    routing = llm.get("routing", {})
    if pins := routing.pop("agents", None):
        saved[previous] = pins
    if pins := saved.pop(city, None):
        llm.setdefault("routing", {})["agents"] = pins
    if saved:
        llm["city_agents"] = saved
    else:
        llm.pop("city_agents", None)


def scoped_dashboard_config(layer: dict, overrides: dict, *, world: bool = False) -> dict:
    """A different population must not inherit this city's model assignments."""
    llm = layer.get("llm") or {}
    if not llm:
        return layer
    routing = dict(llm.get("routing") or {})
    saved = llm.get("city_agents") or {}
    if world or ("csv_path" in overrides and overrides["csv_path"] != layer.get("csv_path")):
        routing.pop("agents", None)
    elif "city" in overrides and overrides["city"] != layer.get("city", ""):
        routing["agents"] = saved.get(overrides["city"], {})
    active = {key: value for key, value in llm.items() if key != "city_agents"}
    return {**layer, "llm": {**active, "routing": routing}}


def apply_agent_concurrency(config: dict, *layers: dict) -> None:
    """Opt into bounded parallelism for mixed rosters unless the operator chose a limit."""
    llm = config.get("llm") or {}
    routing = llm.get("routing") or {}
    agents = routing.get("agents")
    if not isinstance(agents, dict) or not agents:
        return
    if any("concurrency" in layer for layer in layers):
        return
    ids = coerce_positive_int_list(config.get("agent_ids"))
    if len(ids) < 2 or not any(str(aid) in agents for aid in ids):
        return
    from gaworld.settings.llm import resident_model_key

    for task in ("daily_routine", "fast_forward_day", "fast_forward_period"):
        first = resident_model_key(llm, task, ids[0])
        if any(resident_model_key(llm, task, aid) != first for aid in ids[1:]):
            config.setdefault("concurrency", {}).update(enabled=True, day_routine_workers=4)
            return


def apply_runtime_overrides(config: dict[str, Any]) -> dict[str, Any]:
    overrides = load_env_override()
    if os.environ.get("GAWORLD_RESEARCH_FROZEN_CONFIG") == "1":
        # The batch runner supplies the complete private effective config.
        # Never merge current dashboard/city defaults into frozen repetitions.
        return overrides
    # dashboard_config.json is the panel's live scratch file, not a committed
    # setting. GAWORLD_IGNORE_LOCAL_CONFIG lets the test suite opt out of it so
    # a city or horizon someone picked in the dashboard cannot silently become
    # the configuration under test. See tests/conftest.py.
    dashboard = {}
    if os.environ.get("GAWORLD_IGNORE_LOCAL_CONFIG", "").strip() in ("", "0"):
        dashboard = scoped_dashboard_config(load_json_override("dashboard_config.json"), overrides)
        deep_update(config, dashboard)
    deep_update(config, overrides)
    deep_update(config, load_environment_config(config.get("environment_config_path")))
    # A selected city bundle (config["city"]) supplies its own map, environment
    # and background. It is applied *after* the global environment-config file,
    # which is a default rather than a per-city intent — otherwise a city in a
    # continental climate would inherit the global file's subtropical events.
    # GAWORLD_CONFIG_OVERRIDES still runs last and has the final word.
    from gaworld.city.config import apply_city

    apply_city(config)
    deep_update(config, overrides)
    apply_agent_concurrency(config, dashboard, overrides)
    return config
