"""Share one hub-generated environment per simulated day or coarse period.

The hub posts only public events, the environment's runtime state and the
small set of inputs needed to sample events at any local schedule time.
There is no per-tick network round trip or reliance on equal tick counts.
"""

from __future__ import annotations

import hashlib
import random
import time
from typing import Any

import requests

from gaworld.logging_setup import get_logger

_LOG = get_logger(__name__)
_ENDPOINT = "/api/cluster/node/environment"
_REQUEST_TIMEOUT = 5.0
_POLL_SECONDS = 0.5


def _titles(values: Any) -> list[str]:
    return [v for v in values if isinstance(v, str)] if isinstance(values, list) else []


def intraday_rules(source: Any) -> dict[str, Any]:
    """Do not send arbitrary model fields or local config sections to peers."""
    if not isinstance(source, dict):
        return {}
    rules: dict[str, Any] = {}
    if "enabled" in source:
        rules["enabled"] = bool(source["enabled"])
    for domain in ("natural", "economic", "political", "technology"):
        chance = f"{domain}_shock_chance"
        if chance in source:
            try:
                rules[chance] = float(source[chance])
            except (TypeError, ValueError):
                pass
        pool = f"{domain}_shocks"
        if pool in source:
            rules[pool] = _titles(source[pool])
    return rules


def tick_rules(env: Any) -> dict[str, Any]:
    """The input of a tick-only EnvironmentSystem, independent of local templates."""
    return {
        "environment": {
            "enabled": env.legacy_enabled,
            "event_chance": env.event_chance,
            "max_events_per_tick": env.max_events_per_tick,
            "natural_events": _titles(env.natural_events),
            "social_events": _titles(env.social_events),
        },
        "external_environment": {
            "enabled": env.external_enabled,
            "max_events_per_tick": env.external_max_events_per_tick,
            "intraday": intraday_rules(env.external_cfg.get("intraday")),
        },
        "anomaly": {
            "enabled": env.anomaly_enabled,
            "severity_threshold": env.anomaly_severity_threshold,
            "intraday_threshold": env.anomaly_intraday_threshold,
        },
    }


class DayChannel:
    def __init__(self, cfg: dict[str, Any], seed: Any) -> None:
        from gaworld.cluster.nodes import HUB

        self.cfg = cfg
        self.publishing = cfg.get("node_id") == HUB
        self.seed = seed if seed is not None else random.SystemRandom().getrandbits(128)

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> DayChannel | None:
        cfg = config.get("cluster") or {}
        if not isinstance(cfg, dict) or not cfg.get("enabled") or not cfg.get("shared_environment"):
            return None
        if (config.get("external_environment_service") or {}).get("enabled"):
            return None
        seed = (config.get("external_environment") or {}).get("seed")
        return cls(cfg, config.get("random_seed") if seed is None else seed)

    def tick_seed(self, day: int) -> str:
        # Never draw from the engine's day-level stream.
        return hashlib.sha256(f"tick:{self.seed}:{day}".encode()).hexdigest()

    def exchange(self, day: int, span: int, snapshot: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Publish or fetch a period. Zero wait still makes a single short request."""
        body = {"run_id": self.cfg.get("run_id"), "day": int(day), "span": span}
        if snapshot is not None:
            body["snapshot"] = snapshot
        seconds = max(0.0, float(self.cfg.get("sync_timeout_seconds", 60) or 0))
        deadline = time.monotonic() + seconds
        remaining = seconds
        failures = 0
        reason = "快照尚未就绪"
        while True:
            try:
                response = requests.post(
                    str(self.cfg["hub_url"]).rstrip("/") + _ENDPOINT,
                    headers={"Authorization": f"Bearer {self.cfg['token']}"},
                    json=body,
                    timeout=min(_REQUEST_TIMEOUT, remaining or _POLL_SECONDS),
                )
                if 400 <= response.status_code < 500:
                    reason = f"HTTP {response.status_code}"
                    break
                response.raise_for_status()
                reply = response.json()
                if not isinstance(reply, dict):
                    raise ValueError("invalid environment response")
                if reply.get("stale"):
                    reason = "运行已切换"
                    break
                if reply.get("ready"):
                    result = snapshot if snapshot is not None else reply.get("snapshot")
                    if isinstance(result, dict):
                        return result
                    raise ValueError("missing environment snapshot")
                reason = "快照尚未就绪"
                failures = 0
            except requests.RequestException as exc:
                reason = type(exc).__name__
                failures += 1
                if failures >= 2:
                    break
            except (KeyError, ValueError) as exc:
                reason = type(exc).__name__
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(_POLL_SECONDS, remaining))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
        action = "发布失败，节点可能使用本地规则" if self.publishing else "获取失败，本期按本地规则运行"
        _LOG.warning("第 %s 天的共享环境%s（%s）", day, action, reason)
        return None
