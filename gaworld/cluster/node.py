"""The node process: runs this machine's share of a distributed world.

``python -m gaworld.cluster join <hub> --token <world>.<node>.<secret>`` keeps
one loop going until Ctrl+C or until the token is revoked:

- every two seconds a heartbeat tells the hub how this machine is doing and
  learns whether the world is running, which run, and which residents are ours;
- a new run → download the world package, start the simulator for our
  residents (with this machine's own model settings and key); the hub
  stopping → stop it;
- every second, the interventions waiting for us (players' actions) go into
  the local queue, and new rows of the local record stream go to the hub.

Every request goes from here to the hub, so this works behind NAT; when the hub
cannot be reached the simulator keeps running and records are sent later.
"""

from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

from gaworld.city.config import agent_file_overrides, run_root_overrides
from gaworld.cluster import bundle, records
from gaworld.kernel.filelock import file_lock

REPO_ROOT = Path(__file__).resolve().parents[2]
NODES_DIR = "output/nodes"
LOOP_SECONDS = 1.0
HEARTBEAT_EVERY = 2
MAX_RETRY_SECONDS = 30
REQUEST_TIMEOUT = 10.0
#: Records sent per request, at most (the hub refuses bodies over 1 MB).
MAX_UPLOAD_BYTES = records.MAX_BODY


class Revoked(Exception):
    """The hub no longer accepts this node's token."""


def _deep_update(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    from gaworld.settings.overrides import deep_update

    deep_update(base, patch)
    return base


def run_overrides(info: dict[str, Any], package: dict[str, Any], hub_url: str, token: str, base: str) -> dict:
    """The config this node's simulator runs with (``GAWORLD_CONFIG_OVERRIDES``)."""
    world_id, node_id = info["world"]["id"], info["node"]["id"]
    ours = [int(aid) for aid in info["agent_ids"]]
    patch = json.loads(json.dumps(package["settings"]))
    # The city comes from the package, never from this machine's data/cities.
    patch["city"] = package["city_dir"] or ""
    patch["place_library"] = package.get("place_library") or {"city_path": "", "country_path": ""}
    _deep_update(patch, run_root_overrides(f"{base}/run"))
    # The world's agent-keyed inputs came in the package, next to its residents.
    _deep_update(patch, agent_file_overrides(os.path.dirname(package["seed_csv"])))
    patch["csv_path"], patch["md_path"] = package["seed_csv"], package["seed_md"]
    patch["agent_ids"] = ours
    options = bundle.relay_options(patch)
    patch["distributed"] = {
        **options,
        "enabled": True,
        "cluster": world_id,
        "run_id": info["run_id"],
        "node_id": node_id,
        "local_agent_ids": ours,
        "relay": {**options.get("relay", {}), "base_url": f"{hub_url}/api/cluster/relay", "token": token},
    }
    patch["cluster"] = {
        "enabled": True,
        "hub_url": hub_url,
        "token": token,
        "run_id": info["run_id"],
        "node_id": node_id,
        "sync_timeout_seconds": info.get("sync_timeout_seconds", 60),
        "shared_environment": bool(info.get("shared_environment")),
        "shared_timeline": bool(info.get("shared_timeline")),
    }
    return patch


class NodeRunner:
    def __init__(
        self,
        hub_url: str,
        token: str,
        repo_root: str | os.PathLike[str] = REPO_ROOT,
        log: Callable[[str], Any] | None = None,
    ) -> None:
        self.hub_url = hub_url.rstrip("/")
        self.token = token.strip()
        self.repo_root = str(repo_root)
        # Flushed: a node's output is often redirected to a file or a service log.
        self.log = log or functools.partial(print, flush=True)
        self.http = requests.Session()
        self.http.headers["Authorization"] = f"Bearer {self.token}"
        self.world_id, self.node_id, secret = self.token.split(".", 2)
        if (
            not secret
            or not re.fullmatch(r"w[0-9a-f]{8}", self.world_id)
            or not re.fullmatch(r"n[0-9]+", self.node_id)
        ):
            raise ValueError("节点令牌格式不正确")
        self.root = f"{NODES_DIR}/{self.world_id}"
        self.base = f"{self.root}/{self.node_id}"
        self.process: subprocess.Popen | None = None
        self.run_id = ""
        self.state = "idle"
        self.error = ""
        self.pending: list[dict[str, Any]] = []
        self.ack = 0
        self.offsets: dict[str, int] = {}
        self.record_run_id = ""
        self._batch: records.Batch | None = None
        self._resume_at = ""
        self.ticks = 0
        self._heartbeat_at = 0.0
        self._retry_delay = 0
        self._retry_at = 0.0

    # -- paths ---------------------------------------------------------------

    def _run_base(self, generation: str) -> str:
        if generation:
            if not re.fullmatch(r"[0-9a-f]{16}", generation):
                raise ValueError("无效的世界重置编号")
            return f"{self.root}/generations/{generation}/{self.node_id}"
        # Older deployments used one checkout per node. Keep its existing
        # state for the first node and isolate additional nodes on this host.
        owner = Path(self.repo_root, self.root, "node_id")
        with file_lock(str(owner) + ".lock"):
            if not owner.exists():
                owner.write_text(self.node_id, encoding="ascii")
            if owner.read_text(encoding="ascii").strip() == self.node_id:
                return self.root
        return f"{self.root}/{self.node_id}"

    def _abs(self, *parts: str) -> str:
        return os.path.join(self.repo_root, self.base, *parts)

    @property
    def records_dir(self) -> str:
        return self._abs("run", "records")

    @property
    def queue_path(self) -> str:
        return self._abs("run", "kernel", "interventions.json")

    @property
    def log_path(self) -> str:
        return self._abs("run.log")

    # -- talking to the hub --------------------------------------------------

    def _request(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        response = self.http.request(method, self.hub_url + path, timeout=REQUEST_TIMEOUT, **kwargs)
        if response.status_code == 401:
            raise Revoked(response.text)
        response.raise_for_status()
        return response

    def _log_tail(self) -> str:
        try:
            with open(self.log_path, "rb") as handle:
                handle.seek(0, os.SEEK_END)
                handle.seek(max(0, handle.tell() - 1500))
                return handle.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def heartbeat(self) -> dict[str, Any]:
        payload = {
            "state": self.state,
            "run_id": self.run_id,
            "error": self.error,
            "log_tail": self._log_tail(),
            "shared_timeline": True,
        }
        return self._request("POST", "/api/cluster/node/heartbeat", json=payload).json()

    # -- the simulator -------------------------------------------------------

    def _running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def launch(self, env: dict[str, str]) -> subprocess.Popen:
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as log_file:
            log_file.write(f"\n[node] run at {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            log_file.flush()
            return subprocess.Popen(
                [sys.executable, os.path.join(self.repo_root, "generative_city_sim.py"), "run"],
                cwd=self.repo_root,
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
            )

    def start(self, info: dict[str, Any]) -> None:
        self.stop()
        self.state, self.error = "downloading", ""
        data = self._request("GET", "/api/cluster/node/bundle", params={"run_id": info["run_id"]}).content
        self.base = self._run_base(info.get("generation", ""))
        self.record_run_id, self._batch, self._resume_at = "", None, ""
        target = self._abs("bundle")
        shutil.rmtree(target, ignore_errors=True)  # nothing of an earlier package lingers
        package = bundle.extract(data, target)
        overrides = run_overrides(info, package, self.hub_url, self.token, self.base)
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["GAWORLD_CONFIG_OVERRIDES"] = json.dumps(overrides, ensure_ascii=False)
        # Rows an earlier run left behind were sent then (or belong to it): start at the end.
        self.offsets = {name: os.path.getsize(path) for name, path in self._record_files()}
        self.pending = []
        self.ack = 0
        self.process = self.launch(env)
        self.run_id = info["run_id"]
        self.record_run_id = self.run_id
        self.state = "running"
        self.log(f"▶ 第 {self.run_id} 次运行：本机负责居民 {info['agent_ids']}（日志 {self.log_path}）")

    def stop(self) -> None:
        if self._running():
            assert self.process is not None
            self.process.terminate()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.log("■ 已停止本机的仿真")
        self.process = None
        self.pending.clear()
        if self.state in ("running", "retrying"):
            self.state, self.run_id, self.error = "idle", "", ""

    # -- forwarding ----------------------------------------------------------

    def forward_interventions(self) -> int:
        from gaworld.kernel import remote

        if not self.pending:
            params = {"run_id": self.run_id, "ack": self.ack}
            data = self._request("GET", "/api/cluster/node/interventions", params=params).json()
            self.pending.extend(data.get("items", []))
        applied = 0
        while self.pending:
            item = self.pending[0]
            try:
                remote.enqueue(self.queue_path, item["name"], item.get("kwargs") or {})
            except KeyError:
                self.log(f"⚠ 本机仿真不认识干预 {item['name']!r}，已丢弃")
            except LookupError:
                break  # the simulator has not published its queue yet; try again next second
            self.ack = item.get("seq", self.ack)
            self.pending.pop(0)
            applied += 1
        return applied

    def _record_files(self) -> list[tuple[str, str]]:
        try:
            names = sorted(os.listdir(self.records_dir))
        except OSError:
            return []
        return [
            (name[: -len(".jsonl")], os.path.join(self.records_dir, name))
            for name in names
            if name.endswith(".jsonl")
        ]

    def upload_records(self) -> int:
        if not self.record_run_id:
            return 0
        if self._batch is None:
            self._batch = records.prepare(
                self._record_files(),
                self.offsets,
                self.record_run_id,
                self._resume_at,
                self.log,
                MAX_UPLOAD_BYTES,
            )
        batch = self._batch
        if batch.body:
            try:
                response = self._request(
                    "POST",
                    "/api/cluster/node/records",
                    data=batch.body,
                    headers={"Content-Type": "application/json"},
                )
                receipt = response.json()
                if not isinstance(receipt, dict) or not isinstance(receipt.get("written"), int):
                    raise ValueError("未收到记录上传确认")
            except requests.HTTPError as exc:
                if exc.response is None or exc.response.status_code != 409:
                    raise
                self.log(f"⚠ 枢纽已切换运行，{self.record_run_id} 的未上传记录保留在本机")
                self.record_run_id, self._batch = "", None
                return 0
        self.offsets.update(batch.offsets)
        self._resume_at, self._batch = batch.resume_at, None
        return batch.count

    # -- the loop --------------------------------------------------------------

    @staticmethod
    def _desired_run(info: dict[str, Any]) -> str:
        if not isinstance(info, dict) or not isinstance(info.get("running"), bool):
            raise ValueError("心跳响应格式不正确")
        return str(info.get("run_id") or "") if info.get("running") and info.get("agent_ids") else ""

    def _follow_hub(self) -> None:
        info = self.heartbeat()
        target = self._desired_run(info)
        if not target:
            if not self.run_id or self.run_id != info.get("finishing_run_id"):
                self.stop()
            return
        if target != self.run_id:
            self._retry_delay = 0
        elif self.state != "retrying" or time.monotonic() < self._retry_at:
            return  # Never relaunch a simulator that already ran for this run id.
        try:
            self.start(info)
        except (OSError, ValueError, EOFError, zipfile.BadZipFile, zlib.error) as exc:
            self.run_id = target
            if isinstance(exc, requests.RequestException):
                status = exc.response.status_code if exc.response is not None else None
                retry = status is None or status >= 500 or status in (408, 409, 429)
            else:
                retry = isinstance(exc, (EOFError, zipfile.BadZipFile, zlib.error, json.JSONDecodeError))
            reason = str(exc) or type(exc).__name__
            if retry:
                self._retry_delay = min(MAX_RETRY_SECONDS, self._retry_delay * 2 or HEARTBEAT_EVERY)
                self._retry_at = time.monotonic() + self._retry_delay
                self.state, self.error = "retrying", f"启动失败，{self._retry_delay} 秒后重试：{reason}"
            else:
                self.state, self.error = "error", f"启动失败：{reason}"
            self.log(f"⚠ {self.error}")
            return
        # The child is already live. A lost acknowledgement must not mark it failed.
        if self._desired_run(self.heartbeat()) != target:
            self.stop()  # The hub stopped or switched runs during the download.

    def _exchange(self, label: str, operation: Callable[[], Any]) -> None:
        try:
            operation()
        except (OSError, ValueError) as exc:  # Includes requests.RequestException, never Revoked.
            self.log(f"⚠ {label}失败：{exc}")

    def step(self) -> None:
        """One second of the node's life."""
        if self.process is not None and not self._running():
            code = self.process.returncode
            self.process = None
            self.pending.clear()
            self.state = "finished" if code == 0 else "error"
            self.error = "" if code == 0 else f"仿真进程退出，返回码 {code}；看日志 {self.log_path}"
            self.log(f"■ 本机仿真结束（返回码 {code}）")
        # A slow transfer may already have consumed several loop intervals.
        now = time.monotonic()
        if self.ticks % HEARTBEAT_EVERY == 0 or now >= self._heartbeat_at:
            self._heartbeat_at = now + HEARTBEAT_EVERY * LOOP_SECONDS
            self._exchange("同步运行状态", self._follow_hub)
        if self._running():
            self._exchange("接收干预", self.forward_interventions)
        self._exchange("回传记录", self.upload_records)
        self.ticks += 1

    def run(self) -> int:
        self.log(f"GAWorld 节点：连接 {self.hub_url}（世界 {self.world_id}），Ctrl+C 退出")
        try:
            while True:
                started = time.monotonic()
                try:
                    self.step()
                except Revoked:
                    self.log("✗ 枢纽拒绝了这个令牌（节点已被移除，或世界已删除）")
                    return 2
                time.sleep(max(0.0, LOOP_SECONDS - (time.monotonic() - started)))
        except KeyboardInterrupt:
            return 0
        finally:
            self.stop()
            self.http.close()


__all__ = ["NodeRunner", "Revoked", "run_overrides"]
