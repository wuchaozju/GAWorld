"""Fork an experiment into worlds and run them as isolated subprocesses.

Each world is a full simulation with its own memory, logs and state tree, so
it has to be a separate process: the simulator keeps module-level config and
a vector DB handle, and two worlds in one interpreter would share both. The
existing ``compare-event`` command already worked this way for two worlds;
what changes here is that N worlds are scheduled through a small pool instead
of all being launched at once — eight concurrent LLM-driven simulations will
starve a laptop and rate-limit a provider, and a run that thrashes is worse
than a run that queues.

Progress is read back out of each world's ``run.log``. The simulator writes
the per-agent state history only at the very end of a run, so the log's day
banner is the only live signal available; parsing it is what lets the console
show eight worlds advancing instead of a spinner.
"""

from __future__ import annotations

import contextvars
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gaworld.accounts import ownership
from gaworld.core.comparability import CURRENT_EPOCH
from gaworld.education.reporting import compare_worlds as compare_education
from gaworld.logging_setup import get_logger
from gaworld.parallel.analysis import (
    DEFAULT_SPLIT_THRESHOLD,
    build_report,
    read_state_series,
    summarize_report,
)
from gaworld.parallel.causal import estimate_effects, summarize_effects
from gaworld.parallel.civic_window import compare_civic_windows, write_counter_summary
from gaworld.parallel.spec import ExperimentSpec, world_overrides
from gaworld.parallel.technology import compare_work

_LOG = get_logger("gaworld.parallel.runner")

#: The intra-day banner (``===== Day 3 (…)``), the coarse month/year banner
#: (``===== Month 3 · Day 90 (…)``, whose day number is the step's *last*
#: sim day) and the fast-forward line (``[FastForward Day 3] …``). Anchored
#: on purpose: a bare ``Day (\d+)`` also matches agent goal text like
#: "目标 Day 14", which reported a one-day run as being on day 14.
_DAY_RE = re.compile(
    r"^=+ Day (\d+)|^=+ (?:Month|Year) \d+ · Day (\d+)|^\[FastForward Day (\d+)",
    re.MULTILINE,
)

#: How much of a run log to read when sampling progress.
_LOG_TAIL_BYTES = 8192

DEFAULT_OUTPUT_ROOT = os.path.join("output", "parallel_worlds")

#: Every world process any runner in this process has running, so a host that
#: caps concurrent simulations (the dashboard) can count them with its own.
_LIVE: set[subprocess.Popen] = set()
#: Guards ``_LIVE`` only and is never held while taking another lock, so the
#: host's gate may count it while holding its own run lock.
_LIVE_LOCK = threading.Lock()
#: Held from the admission check to the spawn, so two worlds can't take one
#: slot. Order: this lock, then the host's (inside the check), then _LIVE_LOCK.
_ADMIT_LOCK = threading.Lock()
#: ``() -> bool``: may one more simulation start now? None = always. Set by the
#: host through :func:`set_admission`; checked before each world process.
_ADMISSION: dict[str, Callable[[], bool] | None] = {"check": None}
ADMIT_POLL_SECONDS = 1.0


def live_simulations() -> int:
    with _LIVE_LOCK:
        _LIVE.difference_update([proc for proc in _LIVE if proc.poll() is not None])
        return len(_LIVE)


def set_admission(check: Callable[[], bool] | None) -> None:
    _ADMISSION["check"] = check


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


def _seed_source_dir(repo_root: str, ref: str) -> str:
    """Resolve a ``WorldSpec.seed_from_checkpoint`` ref to a seedable run dir.

    The ref may name the run's output dir itself or a checkpoint directory
    inside it (``<run>/checkpoints/<day>``); the run dir is what
    ``worldrun.seed_from_dir`` reads (history + checkpoints). Unresolvable
    refs fail loudly — a silent fresh start would corrupt the counterfactual.
    """
    from gaworld.worldrun.history import history_path

    path = ref if os.path.isabs(ref) else os.path.join(repo_root, ref)
    path = os.path.normpath(path)
    if os.path.isdir(os.path.join(path, "checkpoints")) or os.path.exists(
        history_path(path)
    ):
        return path
    parent = os.path.dirname(path)
    if os.path.basename(parent) == "checkpoints" and os.path.isdir(path):
        return os.path.dirname(parent)
    raise FileNotFoundError(
        f"seed_from_checkpoint {ref!r} 不指向可用的运行目录或 checkpoint"
    )


def prepare_experiment(
    spec: ExperimentSpec,
    repo_root: str,
    *,
    output_root: str = DEFAULT_OUTPUT_ROOT,
    base_config: dict[str, Any] | None = None,
    experiment_id: str | None = None,
    group: str | None = None,
    owner: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create the on-disk tree for an experiment and write its manifest.

    Paths in the manifest are relative to ``repo_root`` because the worlds run
    with the repo as their working directory and the manifest is meant to stay
    readable after the tree is moved or shared.

    ``group`` ties together the experiments that run one design under
    several seeds, so the analysis can pool them as replicates.
    """
    stamp = time.strftime("%Y%m%d_%H%M%S")
    exp_id = experiment_id or f"{stamp}_{spec.slug}"
    root_rel = os.path.join(output_root, exp_id)
    root_abs = os.path.join(repo_root, root_rel)
    os.makedirs(root_abs, exist_ok=spec.execution_mode not in ("civic_window", "wage_relief"))

    if spec.execution_mode in ("civic_window", "wage_relief"):
        from gaworld.parallel.civic_worker import freeze_roster
        from gaworld.worlds import paths

        source = (base_config or {}).get("csv_path") or paths.state_csv_path()
        freeze_roster(Path(repo_root) / source, spec.agent_ids, Path(root_abs) / "applicants.json")

    worlds: dict[str, Any] = {}
    from gaworld.worldrun.run import seed_from_dir

    for world in spec.worlds:
        world_rel = os.path.join(root_rel, "worlds", world.id)
        world_abs = os.path.join(repo_root, world_rel)
        os.makedirs(world_abs, exist_ok=True)
        worlds[world.id] = {
            "dir": world_rel,
            "overrides": world_overrides(spec, world, world_rel, base_config=base_config),
            "run_log": os.path.join(world_rel, "run.log"),
            "reset_log": os.path.join(world_rel, "reset.log"),
            "state_csv": os.path.join(world_rel, "state", "agent_state_history.csv"),
            "trace": os.path.join(world_rel, "visualization", "simulation_trace.json"),
        }
        if world.seed_from_checkpoint:
            # §23: materialize this world from the checkpoint ref via the
            # worldrun seeding subsystem (fresh dir, history carry-over,
            # checkpoint copy, source never mutated). The runner skips the
            # destructive reset for a world whose dir was pre-seeded.
            source = _seed_source_dir(repo_root, world.seed_from_checkpoint)
            seed_from_dir(source, world_abs)
            worlds[world.id]["seeded_from"] = world.seed_from_checkpoint

    manifest = {
        "id": exp_id,
        "root": root_rel,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "spec": spec.to_dict(),
        "worlds": worlds,
        "status": "prepared",
        **(ownership.stamp() if owner is None else {"owner_id": owner.get("owner_id"), "owner": owner.get("owner", "")}),
    }
    from gaworld.research.workspaces import stamp

    manifest.update({key: value for key, value in stamp().items() if owner is None or key not in {"owner_id", "owner"}})
    if group:
        manifest["group"] = group
    write_manifest(repo_root, manifest)
    return manifest


def manifest_path(repo_root: str, root_rel: str) -> str:
    """Delegates to ``gaworld.worldrun.manifest`` (single implementation)."""
    from gaworld.worldrun.manifest import manifest_path as _wr_path

    return _wr_path(repo_root, root_rel)


def write_manifest(repo_root: str, manifest: dict[str, Any]) -> None:
    """Atomically write the run manifest (root / worlds keys and any
    additive v2 fields) via ``gaworld.worldrun.manifest`` — the ONE
    manifest writer, so partial writes are never discoverable and secrets
    are stripped before anything reaches disk."""
    from gaworld.worldrun.manifest import write_manifest as _wr_write

    _wr_write(repo_root, manifest)


def load_manifest(repo_root: str, root_rel: str) -> dict[str, Any] | None:
    """Delegates to ``gaworld.worldrun.manifest`` (single implementation)."""
    from gaworld.worldrun.manifest import load_manifest as _wr_load

    return _wr_load(repo_root, root_rel)


# ---------------------------------------------------------------------------
# Log sampling
# ---------------------------------------------------------------------------


def latest_day(log_path: str) -> int | None:
    """Highest day number mentioned near the end of a run log."""
    if not log_path or not os.path.exists(log_path):
        return None
    try:
        size = os.path.getsize(log_path)
        with open(log_path, "rb") as handle:
            if size > _LOG_TAIL_BYTES:
                handle.seek(size - _LOG_TAIL_BYTES)
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    days = [
        int(value)
        for match in _DAY_RE.findall(tail)
        for value in match
        if value
    ]
    return max(days) if days else None


def log_tail(log_path: str, max_chars: int = 4000) -> str:
    if not log_path or not os.path.exists(log_path):
        return ""
    try:
        size = os.path.getsize(log_path)
        with open(log_path, "rb") as handle:
            if size > max_chars:
                handle.seek(size - max_chars)
            return handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def failure_hint(log_path: str, max_lines: int = 12) -> str:
    """The part of a failed world's log worth putting in front of a user."""
    text = log_tail(log_path, max_chars=16000)
    if not text:
        return "日志为空或不存在"
    lines = [line for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        if line.startswith("Traceback (most recent call last):"):
            return "\n".join(lines[index:][-max_lines:])
    markers = ("Error", "error", "Exception", "failed", "refused")
    for line in reversed(lines):
        if any(marker in line for marker in markers):
            return line
    return "\n".join(lines[-max_lines:])


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


class ExperimentRunner:
    """Runs every world in a manifest, at most ``max_parallel`` at a time."""

    def __init__(
        self,
        manifest: dict[str, Any],
        repo_root: str,
        *,
        max_parallel: int = 2,
        python_bin: str | None = None,
        script_path: str | None = None,
        reset: bool = True,
    ) -> None:
        self.manifest = manifest
        self.repo_root = repo_root
        self.max_parallel = max(1, int(max_parallel))
        self.python_bin = python_bin or sys.executable
        self.script_path = script_path or os.path.join(repo_root, "generative_city_sim.py")
        self.reset = reset
        self.provider_blocked = False
        self.research_provider_config: dict[str, Any] | None = None
        from gaworld.accounts.usage import child_env

        self._usage_env = child_env({})
        self._lock = threading.Lock()
        self._procs: dict[str, subprocess.Popen] = {}
        self._stop = threading.Event()
        #: Set = running. Cleared by :meth:`pause`, which also suspends the
        #: world processes themselves; the event only gates *new* worlds.
        self._go = threading.Event()
        self._go.set()
        self._states: dict[str, dict[str, Any]] = {
            world_id: {
                "id": world_id,
                "label": self._label(world_id),
                "status": "pending",
                "day": 0,
                "returncode": None,
                "started_at": None,
                "finished_at": None,
                "error": None,
            }
            for world_id in manifest.get("worlds", {})
        }

    # -- helpers ---------------------------------------------------------

    def _label(self, world_id: str) -> str:
        for world in self.manifest.get("spec", {}).get("worlds", []):
            if world.get("id") == world_id:
                return world.get("label", world_id)
        return world_id

    def _set(self, world_id: str, **fields: Any) -> None:
        with self._lock:
            self._states[world_id].update(fields)

    def _abs(self, rel: str) -> str:
        return os.path.join(self.repo_root, rel)

    def _env(self, world_id: str) -> dict[str, str]:
        from gaworld.accounts.usage import child_env

        env = child_env(os.environ.copy())
        env.update(self._usage_env)
        env["PYTHONUNBUFFERED"] = "1"
        import copy

        overrides = copy.deepcopy(self.manifest["worlds"][world_id]["overrides"])
        frozen = getattr(self, "research_frozen_config", None)
        if frozen is not None:
            from gaworld.settings.overrides import deep_update

            full = copy.deepcopy(frozen)
            deep_update(full, overrides)
            overrides = full
            env["GAWORLD_RESEARCH_FROZEN_CONFIG"] = "1"
        selected = (self.manifest.get("research") or {}).get("actual_provider")
        if selected and self.research_provider_config:
            overrides.setdefault("llm", {}).setdefault("providers", {})[selected] = (
                self.research_provider_config
            )
        env["GAWORLD_CONFIG_OVERRIDES"] = json.dumps(overrides, ensure_ascii=False)
        # A parallel-worlds run must not inherit the operator's dashboard
        # settings file on top of its own overrides for the paths it isolates;
        # the env override already wins, but marking the run keeps logs honest.
        env["GAWORLD_PARALLEL_WORLD"] = world_id
        research = self.manifest.get("research") or {}
        if research.get("ledger"):
            env["GAWORLD_RESEARCH_RUN_STATE"] = str(research["ledger"])
            env["GAWORLD_RESEARCH_DAILY_BRIEF"] = (
                "1" if research.get("execution_mode") == "daily_brief" else "0"
            )
            env["GAWORLD_LOG_FILE"] = self._abs(
                os.path.join(self.manifest["worlds"][world_id]["dir"], "logs", "run.log")
            )
            env["GAWORLD_LOG_MODE"] = "verbose"
        return env

    def _provider_guard(self) -> bool:
        path = (self.manifest.get("research") or {}).get("ledger")
        if not path:
            return True
        from gaworld.llm.run_state import RunLedger

        state = RunLedger(str(path)).snapshot()
        if not state["aborted"]:
            return True
        self.provider_blocked = True
        self.stop()
        with self._lock:
            for world in self._states.values():
                if world["status"] != "done":
                    world.update(status="error", error=state["reason"])
        return False

    @property
    def sim_days(self) -> int:
        days = self.manifest.get("spec", {}).get("sim_days")
        try:
            return max(1, int(days))
        except (TypeError, ValueError):
            return 1

    # -- world lifecycle -------------------------------------------------

    def _run_world(self, world_id: str) -> None:
        if not self._provider_guard():
            return
        entry = self.manifest["worlds"][world_id]
        env = self._env(world_id)
        self._set(world_id, status="running", started_at=time.time())

        if self.reset and not entry.get("seeded_from") and self.manifest["spec"].get("execution_mode") not in ("civic_window", "wage_relief"):
            # A seeded world's dir was materialized from its checkpoint at
            # prepare time; resetting it would wipe the seed.
            reset_log = self._abs(entry["reset_log"])
            os.makedirs(os.path.dirname(reset_log), exist_ok=True)
            with open(reset_log, "w", encoding="utf-8") as handle:
                code = subprocess.run(
                    [self.python_bin, self.script_path, "reset"],
                    cwd=self.repo_root,
                    env=env,
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    text=True,
                ).returncode
            if code != 0:
                self._set(
                    world_id,
                    status="error",
                    returncode=code,
                    error=f"reset 失败：{failure_hint(reset_log)}",
                    finished_at=time.time(),
                )
                return

        self._wait_until_go()
        if self._stop.is_set():
            self._set(world_id, status="stopped", finished_at=time.time())
            return

        run_log = self._abs(entry["run_log"])
        os.makedirs(os.path.dirname(run_log), exist_ok=True)
        handle = open(run_log, "w", encoding="utf-8")
        proc = None
        try:
            proc = self._spawn_when_admitted(world_id, env, handle)
            if proc is None:  # stopped while waiting for a slot
                self._set(world_id, status="stopped", finished_at=time.time())
                return
            code = proc.wait()
        finally:
            handle.close()
            with self._lock:
                self._procs.pop(world_id, None)
            with _LIVE_LOCK:
                _LIVE.discard(proc)

        if self._stop.is_set() and code != 0:
            self._set(world_id, status="stopped", returncode=code, finished_at=time.time())
            return
        if code != 0:
            self._set(
                world_id,
                status="error",
                returncode=code,
                error=failure_hint(run_log),
                finished_at=time.time(),
            )
            return
        self._set(
            world_id,
            status="done",
            returncode=0,
            day=self.sim_days,
            finished_at=time.time(),
        )

    # -- public API ------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            states = [dict(state) for state in self._states.values()]
        total = self.sim_days * max(1, len(states))
        advanced = 0
        for state in states:
            if state["status"] == "done":
                advanced += self.sim_days
            else:
                advanced += min(self.sim_days, state.get("day") or 0)
        return {
            "worlds": states,
            "progress": min(1.0, advanced / total) if total else 0.0,
            "running": any(state["status"] == "running" for state in states),
            "paused": self.paused,
            "sim_days": self.sim_days,
        }

    def _sample_logs(self) -> None:
        for world_id, entry in self.manifest.get("worlds", {}).items():
            with self._lock:
                if self._states[world_id]["status"] != "running":
                    continue
            day = latest_day(self._abs(entry["run_log"]))
            if day is not None:
                self._set(world_id, day=day)

    @property
    def paused(self) -> bool:
        return not self._go.is_set()

    def _signal_procs(self, sig: int) -> None:
        with self._lock:
            procs = list(self._procs.values())
        for proc in procs:
            if proc.poll() is not None:
                continue
            try:
                os.kill(proc.pid, sig)
            except OSError:  # it exited between the poll and the signal
                _LOG.debug("could not signal world process %s", proc.pid, exc_info=True)

    def pause(self) -> bool:
        """Hold the run: suspend the live worlds and queue the rest.

        A world is a subprocess running a full simulation, so pausing it means
        SIGSTOP — there is no cooperative checkpoint to ask it to stop at. On
        a platform without SIGSTOP the running worlds finish and only the
        queued ones wait, which this reports by returning ``False``.
        """
        self._go.clear()
        sig = getattr(signal, "SIGSTOP", None)
        if sig is None:
            return False
        self._signal_procs(sig)
        return True

    def resume(self) -> None:
        sig = getattr(signal, "SIGCONT", None)
        if sig is not None:
            self._signal_procs(sig)
        self._go.set()

    def _spawn_when_admitted(
        self, world_id: str, env: dict[str, str], handle: Any
    ) -> subprocess.Popen | None:
        """Start the world's simulator once the host has room for one more
        simulation; None if the run is stopped while it waits.

        Delegates process creation to ``gaworld.worldrun.run.launch_subprocess``
        (the ONE launch primitive) and unwraps its handle: the runner keeps
        owning orchestration (admission, pause/resume, stop), so it tracks the
        raw ``Popen`` exactly as before. ``new_process_group=False`` preserves
        the historical process-group semantics (the child stays signalable by
        this runner's ``pause``/``resume``), and ``stdout`` tees the child's
        output into the world's ``run.log``.
        """
        from gaworld.worldrun.run import launch_subprocess as worldrun_launch_subprocess

        command = [self.python_bin, self.script_path, "run"]
        spec = self.manifest["spec"]
        if spec.get("execution_mode") == "civic_window":
            entry = self.manifest["worlds"][world_id]
            config = entry["overrides"]["civic_window"]
            command = [
                self.python_bin, "-m", "gaworld.parallel.civic_worker",
                self._abs(os.path.join(self.manifest["root"], "applicants.json")),
                self._abs(entry["dir"]), str(spec["seed"]), str(config.get("opening_hour", 9)), str(self.sim_days),
            ]
            if config.get("evening_rebooking"):
                command.append("--evening-rebooking")
            if config.get("daily_rebooking_limit") is not None:
                command.extend(["--daily-rebooking-limit", str(config["daily_rebooking_limit"])])
            if "opening_hours" in config:
                command.extend(["--opening-hours", json.dumps(config["opening_hours"])])
        if spec.get("execution_mode") == "wage_relief":
            entry = self.manifest["worlds"][world_id]
            command = [
                self.python_bin, "-m", "gaworld.legal.wage_relief",
                self._abs(os.path.join(self.manifest["root"], "applicants.json")),
                self._abs(entry["dir"]), str(spec["seed"]), str(self.sim_days),
            ]
            if entry["overrides"]["wage_relief"]["direct_link"]:
                command.append("--direct")
            if entry["overrides"]["wage_relief"].get("accepted_first"):
                command.append("--accepted-first")
        waiting = False
        try:
            while not self._stop.is_set():
                if not self._provider_guard():
                    return None
                self._wait_until_go()
                if self._stop.is_set():
                    return None
                with _ADMIT_LOCK:
                    check = _ADMISSION["check"]
                    if check is None or check():
                        # Launch through the ONE worldrun primitive; Dev's
                        # child env (usage stamping, research provider config,
                        # frozen-config/override vars) is already baked into
                        # ``env`` by _env(), so it flows through the delegation
                        # additively. Registration in self._procs happens in
                        # the caller under the same lock as before.
                        wr_handle = worldrun_launch_subprocess(
                            command,
                            world_id=world_id,
                            cwd=self.repo_root,
                            env=env,
                            output_dir=self._abs(self.manifest["worlds"][world_id]["dir"]),
                            stdout=handle,
                            stderr=subprocess.STDOUT,
                            new_process_group=False,
                        )
                        proc = wr_handle.proc
                        # Dev's registration semantics: register under the
                        # same lock used to enumerate processes for
                        # pause/stop, so neither request can miss a world
                        # between spawning and registration. The launch
                        # itself stays delegated to worldrun.
                        with self._lock:
                            self._procs[world_id] = proc
                        with _LIVE_LOCK:
                            _LIVE.add(proc)
                        return proc
                if not waiting:
                    waiting = True
                    self._set(world_id, waiting_for_slot=True, queued_at=time.time())
                self._stop.wait(ADMIT_POLL_SECONDS)
            return None
        finally:
            if waiting:
                with self._lock:
                    queued_at = self._states[world_id].get("queued_at")
                self._set(world_id, queued_seconds=max(0, time.time() - queued_at) if queued_at else 0)
                self._set(world_id, waiting_for_slot=False)

    def _wait_until_go(self) -> None:
        """Block while paused. Stopping wins over pausing, so a paused run can
        always be stopped."""
        while not self._stop.is_set() and not self._go.wait(0.5):
            pass

    def stop(self) -> None:
        self._stop.set()
        # A suspended process ignores SIGTERM until it is continued, so lift
        # the pause before asking anything to exit.
        self.resume()
        with self._lock:
            procs = list(self._procs.items())
        for world_id, proc in procs:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
            self._set(world_id, status="stopped")
        with self._lock:
            for state in self._states.values():
                if state["status"] == "pending":
                    state["status"] = "stopped"

    def run(self, on_progress: Callable[[float, str], None] | None = None) -> dict[str, Any]:
        """Run every world, then build and persist the comparison report."""
        pending = list(self.manifest.get("worlds", {}))
        cursor = threading.Lock()
        queue = iter(pending)

        def worker() -> None:
            while not self._stop.is_set():
                self._wait_until_go()
                if self._stop.is_set():
                    return
                with cursor:
                    world_id = next(queue, None)
                if world_id is None:
                    return
                try:
                    self._run_world(world_id)
                except Exception as exc:
                    _LOG.exception("world %s crashed", world_id)
                    self._set(world_id, status="error", error=str(exc), finished_at=time.time())

        threads = [
            threading.Thread(target=contextvars.copy_context().run, args=(worker,),
                             name=f"world-{index}", daemon=True)
            for index in range(min(self.max_parallel, max(1, len(pending))))
        ]
        for thread in threads:
            thread.start()

        while any(thread.is_alive() for thread in threads):
            self._provider_guard()
            self._sample_logs()
            if on_progress:
                snap = self.snapshot()
                done = sum(1 for w in snap["worlds"] if w["status"] in {"done", "error", "stopped"})
                message = f"已完成 {done}/{len(snap['worlds'])} 个世界"
                on_progress(
                    snap["progress"] * 0.95,
                    f"已暂停 · {message}" if snap["paused"] else message,
                )
            time.sleep(1.0)
        for thread in threads:
            thread.join(timeout=5)

        if on_progress:
            on_progress(0.96, "正在比较各世界的走向…")
        return self.finish()

    def finish(self) -> dict[str, Any]:
        """Read every world's state artifacts and write the report."""
        report = analyze_experiment(self.repo_root, self.manifest)
        with self._lock:
            states = [dict(state) for state in self._states.values()]
        status_by_id = {state["id"]: state for state in states}
        for world in report.get("worlds", []):
            state = status_by_id.get(world["id"], {})
            world["status"] = state.get("status", "unknown")
            world["error"] = state.get("error")

        self.manifest["status"] = (
            "stopped"
            if any(state["status"] == "stopped" for state in states)
            else "error"
            if any(state["status"] == "error" for state in states)
            else "done"
        )
        self.manifest["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        # The code that produced these worlds; seeds of one design are only
        # pooled when they share it (gaworld/core/comparability.py).
        self.manifest["comparability_epoch"] = CURRENT_EPOCH
        report["comparability_epoch"] = CURRENT_EPOCH
        self.manifest["world_status"] = {state["id"]: state["status"] for state in states}
        self.manifest["world_timings"] = states
        self.manifest["execution_mode"] = self.manifest.get("spec", {}).get("execution_mode") or (
            "lean_tick" if self.manifest.get("spec", {}).get("fast") else "tick"
        )
        report["execution_mode"] = self.manifest["execution_mode"]
        report["actual_provider"] = (self.manifest.get("research") or {}).get("actual_provider")
        report["actual_model"] = (self.manifest.get("research") or {}).get("actual_model")
        if self.provider_blocked:
            self.manifest["status"] = "error"
        write_manifest(self.repo_root, self.manifest)
        write_report(self.repo_root, self.manifest, report)
        return report


# ---------------------------------------------------------------------------
# Analysis / persistence
# ---------------------------------------------------------------------------


def analyze_experiment(
    repo_root: str,
    manifest: dict[str, Any],
    path_resolver: Callable[[dict[str, Any], str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the divergence report and the counterfactual estimates for a
    manifest from artifacts on disk.

    ``path_resolver`` (optional) receives each world entry and the canonical
    repo root (``world_paths.REPO_ROOT``) and returns the entry with resolved
    ``state_csv`` / ``dir`` paths. The default keeps the historical
    repo-root-relative join EXACTLY (regression locked); callers holding
    absolute run dirs (e.g. branch comparison) can resolve paths themselves
    without copying runs into the repo.
    """
    resolved: dict[str, dict[str, Any]] = {}
    series: dict[str, Any] = {}
    for world_id, entry in manifest.get("worlds", {}).items():
        if path_resolver is not None:
            from gaworld.worlds import paths as world_paths  # late-bound, see module use

            resolved[world_id] = path_resolver(entry, world_paths.REPO_ROOT)
            csv_path = resolved[world_id]["state_csv"]
        else:
            resolved[world_id] = entry
            csv_path = os.path.join(repo_root, entry["state_csv"])
        series[world_id] = read_state_series(csv_path, panel=True)
    report = build_report(manifest, series)
    # A placebo world measures how far histories drift with nothing real
    # happening; the fixed default threshold is only a guess at that number.
    placebo_peak = max(
        (world["divergence_peak"] for world in report["worlds"]
         if world.get("role") == "placebo" and world.get("has_data") and not world["is_baseline"]),
        default=0.0,
    )
    if placebo_peak > DEFAULT_SPLIT_THRESHOLD:
        report = build_report(manifest, series, split_threshold=placebo_peak)
    report["split_threshold_source"] = "placebo" if placebo_peak > DEFAULT_SPLIT_THRESHOLD else "default"
    report["causal"] = estimate_effects(
        manifest.get("spec", {}),
        {world_id: data["panel"] for world_id, data in series.items() if data.get("panel")},
        baseline_id=report["baseline_id"],
        steps=report["steps"],
        steps_per_day=report["steps_per_day"],
        noise_reference_id=manifest.get("spec", {}).get("reference_id"),
    )
    report["experiment_id"] = manifest.get("id")
    report["root"] = manifest.get("root")
    report["name"] = manifest.get("spec", {}).get("name")
    report["created_at"] = manifest.get("created_at")
    report["group"] = manifest.get("group")
    report["seed"] = manifest.get("spec", {}).get("seed")
    report["comparability_epoch"] = manifest.get("comparability_epoch")
    report["summary"] = [] if manifest["spec"].get("execution_mode") in ("civic_window", "wage_relief") else summarize_report(report)
    directories = {wid: Path(repo_root) / entry["dir"] for wid, entry in resolved.items() if entry.get("dir")}
    compare_civic_windows(report, directories, required_days=manifest["spec"].get("sim_days")
                         if manifest["spec"].get("execution_mode") == "civic_window" else None)
    if manifest["spec"].get("execution_mode") == "wage_relief":
        from gaworld.parallel.wage_relief import compare

        compare(report, manifest, directories)
    compare_work(report, directories)
    compare_education(report, directories)
    for world in report.get("worlds", []):
        entry = resolved.get(world["id"], manifest.get("worlds", {}).get(world["id"], {}))
        world["trace"] = entry.get("trace")
        world["dir"] = entry.get("dir")
    return report


def write_report(repo_root: str, manifest: dict[str, Any], report: dict[str, Any]) -> str:
    """Persist ``report.json``, a flat CSV and a readable Markdown summary."""
    import csv

    root = os.path.join(repo_root, manifest["root"])
    os.makedirs(root, exist_ok=True)

    json_path = os.path.join(root, "report.json")
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)

    if manifest["spec"].get("execution_mode") == "wage_relief":
        from gaworld.parallel.wage_relief import export

        export(Path(root), report)
        return json_path
    if manifest["spec"].get("execution_mode") == "civic_window":
        write_counter_summary(Path(root), report)
        return json_path

    csv_path = os.path.join(root, "divergence_metrics.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "world_id", "world_label", "metric", "baseline_final", "final",
            "delta_final", "baseline_mean", "mean", "delta_mean",
        ])
        labels = {world["id"]: world["label"] for world in report.get("worlds", [])}
        for row in report.get("deltas", []):
            writer.writerow([
                row["world_id"], labels.get(row["world_id"], row["world_id"]),
                row["metric"], f"{row['baseline_final']:.6f}", f"{row['final']:.6f}",
                f"{row['delta_final']:.6f}", f"{row['baseline_mean']:.6f}",
                f"{row['mean']:.6f}", f"{row['delta_mean']:.6f}",
            ])

    education_rows = report.get("education_cohorts")
    if education_rows:
        with open(os.path.join(root, "education_cohorts.csv"), "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(education_rows[0]))
            writer.writeheader()
            writer.writerows(education_rows)
    technology_rows = report.get("technology_daily")
    if technology_rows:
        with open(os.path.join(root, "technology_daily.csv"), "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(technology_rows[0]))
            writer.writeheader()
            writer.writerows(technology_rows)

    md_path = os.path.join(root, "divergence_summary.md")
    spec = manifest.get("spec", {})
    lines = [
        f"# 平行世界实验：{spec.get('name', manifest.get('id'))}",
        "",
        f"- 实验目录：`{manifest.get('root')}`",
        f"- 世界数：{len(spec.get('worlds', []))}｜种子：{spec.get('seed')}"
        f"｜天数：{spec.get('sim_days') or '默认'}",
        "",
        "## 各世界",
        "",
    ]
    for world in report.get("worlds", []):
        events = "；".join(
            f"Day {item['day']} {item['time']} {item['name']}"
            for item in world.get("events", [])
        ) or ("按世界配置运行" if world.get("config") else "（无事件）")
        lines.append(f"- **{world['label']}**：{events}")
    lines += ["", "## 结论", ""]
    lines += [f"- {line}" for line in report.get("summary", [])]
    lines += ["", "## 最大差异（按终值绝对差）", ""]
    labels = {world["id"]: world["label"] for world in report.get("worlds", [])}
    for row in report.get("deltas", [])[:12]:
        lines.append(
            f"- [{labels.get(row['world_id'], row['world_id'])}] `{row['metric']}`"
            f"（{row['label']}）: 基准={row['baseline_final']:.4f}, "
            f"本世界={row['final']:.4f}, Δ={row['delta_final']:+.4f}"
        )
    causal = report.get("causal") or {}
    effects_path = os.path.join(root, "causal_effects.csv")
    with open(effects_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        columns = [
            "world_id", "metric", "n", "ate", "ci_low", "ci_high", "p_value", "q_value", "d_z",
            "ate_final", "pre_gap", "did", "noise", "verdict",
        ]
        writer.writerow(columns)
        for row in causal.get("estimates", []):
            writer.writerow([
                "" if row.get(key) is None else (f"{row[key]:.6f}" if isinstance(row[key], float) else row[key])
                for key in columns
            ])
    lines += [
        "",
        f"## 反事实推断（对照：{labels.get(causal.get('baseline_id'), causal.get('baseline_id'))}）",
        "",
        "每位居民在两个世界里各有一段历史，个体效应 = 处理世界 − 对照世界（事件后窗口均值）；"
        "区间为按居民重抽样的 95% bootstrap，p 为符号翻转随机化检验，q 为 BH-FDR 校正。",
        "",
    ]
    lines += [f"- {line}" for line in summarize_effects(causal, labels)]
    lines += [
        "",
        f"- 指标明细：`{os.path.relpath(csv_path, repo_root)}`",
        f"- 效应估计：`{os.path.relpath(effects_path, repo_root)}`",
        "",
    ]
    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return json_path


__all__ = [
    "DEFAULT_OUTPUT_ROOT",
    "ExperimentRunner",
    "analyze_experiment",
    "failure_hint",
    "latest_day",
    "load_manifest",
    "log_tail",
    "manifest_path",
    "prepare_experiment",
    "write_manifest",
    "write_report",
]
