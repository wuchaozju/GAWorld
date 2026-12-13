"""The hub's in-memory state for each distributed world.

Everything here is about the current run and is rebuilt when the world starts
again: the relay (residents' cross-machine messages), each node's intervention
outbox, the nodes' heartbeats and the tick-sync table. The node list itself is
on disk (:mod:`gaworld.cluster.nodes`).
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import deque
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from gaworld.cluster.nodes import HUB
from gaworld.cluster.relay import DistributedRelayBackend

#: A node whose process has not sent a heartbeat for this long is offline:
#: tick sync stops waiting for it.
LIVE_SECONDS = 30.0
# A connected runner can still be between two heartbeat polls at the first tick.
STARTUP_GRACE_SECONDS = 10.0
FINISH_GRACE_SECONDS = 10.0
MAX_MESSAGES = 5000
_TABLE_RE = re.compile(r"[^A-Za-z0-9._-]+")
#: Tables only the hub writes; a node cannot add rows to them.
HUB_TABLES = ("multiplayer.presence",)
_SLOT = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_CACHED_DAYS = 8


@dataclass
class _Timeline:
    contributors: set[str] = field(default_factory=set)
    times: set[str] = field(default_factory=set)
    ready: bool = False


def _minutes(time_str: Any) -> int:
    try:
        hours, minutes = str(time_str).split(":", 1)
        return int(hours) * 60 + int(minutes[:2])
    except (TypeError, ValueError):
        return 0


class WorldHub:
    def __init__(self, world_id: str):
        self.world_id = world_id
        self.lock = threading.RLock()
        self.run_id = ""
        self.country: dict[str, Any] | None = None
        self.relay_options: dict[str, Any] | None = None
        self.clock: dict[str, Any] = {}
        self.start_day: int | None = None
        self.sync_options: dict[str, Any] = {}
        self.environments: dict[tuple[int, int], dict[str, Any]] = {}
        self.timelines: dict[int, _Timeline] = {}
        #: node id -> resident ids, as split when the current run started
        self.plan: dict[str, list[int]] = {}
        self.relay = DistributedRelayBackend(state_path="", max_messages=MAX_MESSAGES)
        self.directory_version = 0
        self.outbox: dict[str, list[dict[str, Any]]] = {}
        self.sequence = 0
        self.receipts: dict[str, deque[str]] = {}
        self.partial_writes: dict[str, tuple[str, set[str]]] = {}
        self.status: dict[str, dict[str, Any]] = {}
        self.progress: dict[str, tuple[int, int, str]] = {}
        self.starting_until = 0.0
        self.finishing_until = 0.0

    # -- runs ---------------------------------------------------------------

    def start_run(
        self,
        run_id: str,
        plan: dict[str, list[int]] | None = None,
        *,
        country: dict[str, Any] | None = None,
        relay_options: dict[str, Any] | None = None,
        clock: dict[str, Any] | None = None,
        sync_options: dict[str, Any] | None = None,
    ) -> None:
        """A new run of the world: forget the last one's messages, actions and clock."""
        with self.lock:
            self.country = deepcopy(country)
            self.relay_options = deepcopy(relay_options)
            self.clock = deepcopy(clock or {})
            self.start_day = None
            self.sync_options = dict(sync_options or {})
            self.environments.clear()
            self.timelines.clear()
            self.run_id = run_id
            self.plan = {key: list(value) for key, value in (plan or {}).items()}
            self.relay = DistributedRelayBackend(state_path="", max_messages=MAX_MESSAGES)
            self.directory_version = 0
            self.outbox = {}
            self.sequence = 0
            self.receipts.clear()
            self.partial_writes.clear()
            self.progress = {}
            self.starting_until = 0.0
            self.finishing_until = 0.0
            self.status.pop(HUB, None)

    def end_run(self) -> None:
        self.start_run("")

    def finishing_run(self, node_id: str) -> str:
        """After a clean hub exit, allow a peer on the same final tick to flush its state."""
        with self.lock:
            if not self.running_here(node_id) or HUB not in self.progress:
                return ""
            if self.progress.get(node_id) != self.progress[HUB]:
                return ""
            if not self.finishing_until:
                self.finishing_until = time.monotonic() + FINISH_GRACE_SECONDS
            return self.run_id if time.monotonic() < self.finishing_until else ""

    # -- nodes --------------------------------------------------------------

    def forget(self, node_id: str) -> None:
        """Revoke participation immediately, keeping the run's allocation frozen."""
        with self.lock:
            self.status.pop(node_id, None)
            self.progress.pop(node_id, None)
            self.outbox.pop(node_id, None)

    def heartbeat(self, node_id: str, payload: dict[str, Any]) -> None:
        with self.lock:
            self.status[node_id] = {
                "state": str(payload.get("state") or "idle")[:20],
                "run_id": str(payload.get("run_id") or ""),
                "error": str(payload.get("error") or "")[:500],
                "log_tail": str(payload.get("log_tail") or "")[-2000:],
                "shared_timeline": payload.get("shared_timeline") is True,
                "seen": time.time(),
            }

    def online_nodes(self) -> set[str]:
        with self.lock:
            cutoff = time.time() - LIVE_SECONDS
            return {nid for nid, status in self.status.items() if status["seen"] > cutoff}

    def running_here(self, node_id: str) -> bool:
        """The node's process says it is running this run, and said so recently."""
        with self.lock:
            status = self.status.get(node_id)
            return bool(
                self.run_id
                and self.plan.get(node_id)
                and status
                and status["state"] == "running"
                and status["run_id"] == self.run_id
                and time.time() - status["seen"] < LIVE_SECONDS
            )

    def view(self, node_id: str, *, active: bool = True) -> dict[str, Any]:
        """A node's status for the owner's panel."""
        with self.lock:
            status = dict(self.status.get(node_id) or {})
            position = self.progress.get(node_id)
            participating = active and (node_id == HUB or self.running_here(node_id))
            current = self.run_id and status.get("run_id") == self.run_id
            waiting = self._behind(node_id, position[:2], True) if participating and position else []
        seen = status.get("seen")
        online = bool(seen and time.time() - seen < LIVE_SECONDS)
        state = status.get("state", "offline")
        if node_id == HUB:
            online, state = active, "running" if active else "idle"
        elif online and ((active and not current) or (not active and state == "running")):
            state = "idle"
        return {
            "online": online,
            "state": state,
            "participating": participating,
            "finished": bool(current and state == "finished"),
            "waiting_for": waiting,
            "error": status.get("error", "") if not active or current else "",
            "log_tail": status.get("log_tail", ""),
            "seen": seen,
            "sim_day": position[0] if position else None,
            "sim_time": position[2] if position else None,
        }

    # -- interventions -----------------------------------------------------

    def push(self, node_id: str, name: str, kwargs: dict[str, Any]) -> None:
        with self.lock:
            self.sequence += 1
            self.outbox.setdefault(node_id, []).append(
                {"seq": self.sequence, "name": name, "kwargs": dict(kwargs), "at": time.time()}
            )

    def take(self, node_id: str, ack: int | None = None) -> list[dict[str, Any]]:
        """New runners acknowledge the local enqueue on their next poll.

        A lost HTTP response then leaves the actions available. Legacy runners
        have no acknowledgement mechanism and still consume the queue on read.
        """
        with self.lock:
            if ack is None:
                return self.outbox.pop(node_id, [])
            items = [item for item in self.outbox.get(node_id, []) if item["seq"] > ack]
            self.outbox[node_id] = items
            return items[:100]

    # -- tick sync ---------------------------------------------------------

    def _peers(self, node_id: str, hub_alive: bool) -> set[str]:
        others = set()
        for nid, status in self.status.items():
            if nid in (node_id, HUB) or not self.plan.get(nid):
                continue
            starting = (
                time.monotonic() < self.starting_until
                and time.time() - status["seen"] < LIVE_SECONDS
                and nid not in self.progress
                and (status["run_id"] != self.run_id or status["state"] in ("downloading", "retrying"))
            )
            if starting or self.running_here(nid):
                others.add(nid)
        if hub_alive and node_id != HUB:
            others.add(HUB)
        return others

    def _behind(self, node_id: str, mine: tuple[int, int], hub_alive: bool) -> list[str]:
        others = self._peers(node_id, hub_alive)
        return sorted(nid for nid in others if nid not in self.progress or self.progress[nid][:2] < mine)

    def start_clock(self, node_id: str, day: int) -> dict[str, Any]:
        """Anchor the run to the day the hub actually restored, including after a reset."""
        if day < 1:
            raise ValueError("仿真开局日期应为正数")
        with self.lock:
            if node_id == HUB and self.start_day is None:
                self.start_day = day
            if self.start_day is None:
                return {"go": False, "waiting_for": [HUB]}
            return {"go": True, "day": self.start_day}

    def environment(self, node_id: str, day: int, span: int, payload: dict[str, Any]) -> dict[str, Any]:
        """Only the hub simulator generates the world's day or coarse-period events."""
        if day < 1 or span < 1:
            raise ValueError("仿真日期和跨度应为正数")
        with self.lock:
            key = (day, span)
            if "snapshot" in payload:
                if node_id != HUB:
                    raise PermissionError("只有主服务器能发布环境")
                if not isinstance(payload["snapshot"], dict):
                    raise ValueError("环境快照格式不正确")
                self.environments.setdefault(key, payload["snapshot"])
                if len(self.environments) > _CACHED_DAYS:
                    del self.environments[next(iter(self.environments))]
                return {"ready": True}
            if key not in self.environments:
                return {"ready": False}
            return {"ready": True, "snapshot": self.environments[key]}

    def timeline(self, node_id: str, day: int, times: Any, *, finalize: bool = False) -> dict[str, Any]:
        """Freeze the union of active shards' schedules before the first tick."""
        if (
            day < 1
            or not isinstance(times, list)
            or len(times) > 1440
            or any(not isinstance(t, str) or not _SLOT.fullmatch(t) for t in times)
        ):
            raise ValueError("时间轴应为一天内的 HH:MM 时刻列表")
        with self.lock:
            if not self.starting_until:
                self.starting_until = time.monotonic() + STARTUP_GRACE_SECONDS
            frame = self.timelines.setdefault(day, _Timeline())
            if len(self.timelines) > _CACHED_DAYS:
                del self.timelines[next(iter(self.timelines))]
            if not frame.ready:
                if node_id not in frame.contributors:
                    frame.contributors.add(node_id)
                    frame.times.update(times)
                missing = self._peers(node_id, True) - frame.contributors
                # Earlier versions report ticks but cannot contribute a schedule.
                waiting = sorted(n for n in missing if n == HUB or self.status[n]["shared_timeline"])
                if waiting and not finalize:
                    return {"go": False, "waiting_for": waiting}
                frame.ready = True
                if waiting:
                    return {"go": True, "times": sorted(frame.times), "waiting_for": waiting}
            return {"go": True, "times": sorted(frame.times), "late": node_id not in frame.contributors}

    def sync(self, node_id: str, run_id: str, day: Any, time_str: Any, hub_alive: bool) -> dict[str, Any]:
        """Record where *node_id* is; ``go`` once no live participant is behind it.

        Participants are the hub (while its run is alive) and every node whose
        process is running this run. One that has not reported a position yet
        is still starting up and counts as behind; the caller's timeout keeps
        a slow or vanished machine from holding the world.
        """
        try:
            mine = (int(day), _minutes(time_str))
        except (TypeError, ValueError):
            raise ValueError("day / time 不对") from None
        with self.lock:
            if not self.run_id or run_id != self.run_id or not self.plan.get(node_id):
                return {"go": True, "waiting_for": [], "stale": True}
            if not self.starting_until:
                self.starting_until = time.monotonic() + STARTUP_GRACE_SECONDS
            if node_id == HUB:
                self.heartbeat(HUB, {"state": "running", "run_id": run_id})
            self.progress[node_id] = (mine[0], mine[1], str(time_str))
            behind = self._behind(node_id, mine, hub_alive)
        return {"go": not behind, "waiting_for": behind}

    # -- records ------------------------------------------------------------

    def receive_records(
        self, records_dir: str, node_id: str, tables: dict[str, Any], batch_id: str
    ) -> dict[str, Any]:
        """Remember recent receipts for this run. Each runner sends one batch at a time."""
        if not isinstance(tables, dict) or not isinstance(batch_id, str) or len(batch_id) > 64:
            raise ValueError("记录表或批次编号不正确")
        with self.lock:
            receipts = self.receipts.setdefault(node_id, deque(maxlen=128))
            if batch_id and batch_id in receipts:
                return {"written": 0, "duplicate": True}
            if not batch_id:
                return {"written": self.append_records(records_dir, node_id, tables)}
            # A later table can fail to open after earlier files were flushed.
            # Only one batch per runner is in flight at a time.
            previous, done = self.partial_writes.get(node_id, ("", set()))
            if previous != batch_id:
                done = set()
                self.partial_writes[node_id] = batch_id, done
            written = 0
            for name, rows in tables.items():
                if name not in done:
                    written += self.append_records(records_dir, node_id, {name: rows})
                    done.add(name)
            del self.partial_writes[node_id]
            receipts.append(batch_id)
            return {"written": written}

    def append_records(self, records_dir: str, node_id: str, tables: dict[str, Any]) -> int:
        """Append a node's Recorder rows to the world's stream, tagged with the node."""
        written = 0
        os.makedirs(records_dir, exist_ok=True)
        for table, rows in (tables or {}).items():
            name = _TABLE_RE.sub("_", str(table)).strip("._")
            if not name or name.startswith(HUB_TABLES) or not isinstance(rows, list):
                continue
            lines = []
            for row in rows:
                if isinstance(row, dict):
                    lines.append(json.dumps({**row, "_node": node_id}, ensure_ascii=False, default=str))
            if not lines:
                continue
            with self.lock, open(os.path.join(records_dir, f"{name}.jsonl"), "a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
            written += len(lines)
        return written


_HUBS: dict[str, WorldHub] = {}
_HUBS_LOCK = threading.Lock()


def get(world_id: str) -> WorldHub:
    with _HUBS_LOCK:
        hub = _HUBS.get(world_id)
        if hub is None:
            hub = _HUBS[world_id] = WorldHub(world_id)
        return hub


def reset() -> None:
    """Forget every world's hub state. Used by tests."""
    with _HUBS_LOCK:
        _HUBS.clear()


__all__ = ["HUB_TABLES", "LIVE_SECONDS", "WorldHub", "get", "reset"]
