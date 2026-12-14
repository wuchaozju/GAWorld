"""Tick sync between the simulators sharing one distributed world.

Each simulator of the world -- the hub's and every node's -- reports its
position at the start of every tick and waits until no live participant is
behind it. It waits at most ``cluster.sync_timeout_seconds`` (default 60;
0 = never wait), then goes on alone and records ``cluster.sync_timeout``: a
slow or vanished machine never stops the world, the same way an absent player
does not. Cross-machine influence travels as messages read at the next
perception anyway, so the sync is loose on purpose.

Inactive unless the run was started as part of a distributed world
(``cluster.enabled`` with ``hub_url`` / ``token`` / ``run_id``, written by the
dashboard or the node process).
"""

from __future__ import annotations

import time
from typing import Any

import requests

from gaworld.cluster.nodes import HUB
from gaworld.kernel import Plugin
from gaworld.logging_setup import get_logger

_LOG = get_logger(__name__)
DEFAULT_TIMEOUT = 60.0
POLL_SECONDS = 0.5
REQUEST_TIMEOUT = 5.0


class ClusterSyncPlugin(Plugin):
    id = "cluster"

    def setup(self, ctx: Any) -> None:
        self.ctx = ctx
        ctx.bus.on("run.resume_ids", self.resume_ids)
        ctx.bus.on("run.start_day", self.align_day, critical=True)
        ctx.bus.on("day.timeline", self.shared_timeline)
        ctx.bus.on("on_time_tick", self.wait_for_nodes)
        ctx.bus.on("on_day_end", self.close_period, priority=-100)

    def _cfg(self, ctx: Any) -> dict[str, Any]:
        cfg = ctx.config.get("cluster") or {}
        return cfg if isinstance(cfg, dict) else {}

    def _post(self, cfg: dict[str, Any], day: Any, time_str: Any, timeout: float) -> dict[str, Any]:
        return self._request(cfg, "sync", {"day": day, "time": time_str}, timeout)

    def _request(
        self, cfg: dict[str, Any], endpoint: str, body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        response = requests.post(
            str(cfg["hub_url"]).rstrip("/") + "/api/cluster/node/" + endpoint,
            json={"run_id": cfg.get("run_id", ""), **body},
            headers={"Authorization": f"Bearer {cfg['token']}"},
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("无效的同步响应")
        return data

    def resume_ids(self, local: list[int], hook_ctx: dict[str, Any]) -> list[int]:
        # A reassignment may have moved every previous hub resident to a peer.
        # Count this run's whole roster when reading the hub's own day cursors.
        cfg = self._cfg(self.ctx)
        if cfg.get("enabled") and cfg.get("node_id") == HUB:
            return cfg.get("resume_agent_ids") or local
        return local

    def align_day(self, day: int, hook_ctx: dict[str, Any]) -> int:
        """A new worker's empty state directory would otherwise restart the calendar at day 1."""
        cfg = self._cfg(self.ctx)
        if not cfg.get("enabled") or not cfg.get("shared_timeline") or not self.ctx.config.get("stateful"):
            return day
        result = self._wait({**hook_ctx, "day": day, "time_str": "start"}, endpoint="clock")
        if not result.get("go") or "day" not in result:
            raise RuntimeError("无法从主服务器确认仿真起始日期，请检查节点连接")
        anchor = int(result["day"])
        if day > anchor:
            raise RuntimeError(f"节点将从第 {day} 天续跑，超过主服务器的第 {anchor} 天。请核对本机存档")
        if day < anchor:
            _LOG.warning(
                "按主服务器时钟从第 %s 天开始，本机原定第 %s 天。缺失的居民历史不会自动补齐", anchor, day
            )
            self.ctx.recorder.record("cluster.day_aligned", {"local_day": day, "day": anchor})
        return anchor

    def shared_timeline(self, times: list[str], hook_ctx: dict[str, Any]) -> list[str]:
        """Contribute local schedules before any plugin or resident uses the day's slots."""
        cfg = self._cfg(hook_ctx.get("sim") or self.ctx)
        if not cfg.get("shared_timeline") or not cfg.get("sync_timeout_seconds", DEFAULT_TIMEOUT):
            return times
        result = self._wait({**hook_ctx, "time_str": "timeline"}, endpoint="timeline", times=times)
        if result.get("late"):
            self.ctx.recorder.record("cluster.timeline_late", {"day": hook_ctx["day"]})
        return result.get("times", times)

    def close_period(self, hook_ctx: dict[str, Any]) -> None:
        # The last tick starts before diary generation. Let peers finish their
        # settlement before the hub exits, including periods without any ticks.
        if self._cfg(self.ctx).get("shared_timeline"):
            self._wait({**hook_ctx, "time_str": "24:00"})

    def wait_for_nodes(self, hook_ctx: dict[str, Any]) -> None:
        self._wait(hook_ctx)

    def _wait(
        self, hook_ctx: dict[str, Any], *, endpoint: str = "sync", times: list[str] | None = None
    ) -> dict[str, Any]:
        ctx = hook_ctx.get("sim") or self.ctx
        cfg = self._cfg(ctx)
        if not cfg.get("enabled") or not cfg.get("hub_url") or not cfg.get("token"):
            return {}
        seconds = float(cfg.get("sync_timeout_seconds", DEFAULT_TIMEOUT) or 0)
        if endpoint == "clock" and seconds <= 0:
            # Disabling tick waits must not start a fresh worker on day 1.
            seconds = REQUEST_TIMEOUT
        day, time_str = hook_ctx.get("day"), hook_ctx.get("time_str")
        from gaworld.kernel import remote

        deadline = time.monotonic() + max(0.0, seconds)
        remaining = seconds
        waiting: list[str] = []
        # Reserve the final part of the wait to freeze a partial timeline.
        # A late peer then sees exactly the same slots as the first one to leave.
        margin = min(0.5, seconds / 4) if endpoint == "timeline" else 0.0
        while True:
            try:
                timeout = min(REQUEST_TIMEOUT, remaining) if remaining > 0 else REQUEST_TIMEOUT
                if endpoint == "sync":
                    answer = self._post(cfg, day, time_str, timeout)
                else:
                    body = {"day": day} if times is None else {"day": day, "times": times}
                    if endpoint == "timeline" and remaining <= margin:
                        body["finalize"] = True
                    answer = self._request(cfg, endpoint, body, timeout)
            except (requests.RequestException, ValueError) as exc:
                # The hub being unreachable is no reason to stop this machine.
                ctx.recorder.record(
                    "cluster.sync_error", {"day": day, "time": time_str, "error": str(exc)[:300]}
                )
                return {}
            if endpoint == "timeline" and answer.get("go") and answer.get("waiting_for"):
                ctx.recorder.record(
                    "cluster.sync_timeout",
                    {
                        "day": day,
                        "time": time_str,
                        "waited_seconds": seconds,
                        "waiting_for": answer["waiting_for"],
                    },
                )
            if answer.get("go") or seconds <= 0:
                return answer
            waiting = list(answer.get("waiting_for") or [])
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(POLL_SECONDS, max(0, remaining - margin)))
            # Players' actions keep arriving while we wait; take them now.
            remote.drain(ctx)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
        ctx.recorder.record(
            "cluster.sync_timeout",
            {"day": day, "time": time_str, "waited_seconds": seconds, "waiting_for": waiting},
        )
        return {}


__all__ = ["ClusterSyncPlugin"]
