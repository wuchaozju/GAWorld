"""Offline HBE event driver, plugin assembly and recoverable run outputs."""

from __future__ import annotations

import json
import os
import platform
import resource
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gaworld.kernel import SimContext, build_kernel
from gaworld.kernel.filelock import file_lock
from gaworld.plugins import builtin_plugins

from . import checkpoints
from .capabilities import dependency_manifest, runtime_metadata
from .config import resolve
from .contracts import HBEError, digest, integer
from .envelope import EVENT_SCHEMA_VERSION
from .evaluation import evaluate
from .execution import WorldExecutor
from .exports import run_report, write_exports, write_text
from .fixture import build_fixture, paired_base
from .inputs import load_fixture
from .quality_gate import frozen_gate
from .routine import propose
from .scheduler import FAIRNESS_VERSION, SCHEDULER_VERSION, EventScheduler
from .schemas import SCHEMA_CONTRACT
from .storage import Store, atomic_json, replay

EPOCH = "2026-11-16T00:00:00+08:00"
TIMEZONE = "Asia/Shanghai"


if TYPE_CHECKING:
    from .mobile_compute import Desk


@contextmanager
def run_lock(path: str) -> Iterator[None]:
    try:
        with file_lock(path, blocking=False):
            yield
    except BlockingIOError as exc:
        raise HBEError("RUN_BUSY", "the run already has a writer") from exc


def code_fingerprint() -> str:
    root = Path(__file__).resolve().parents[1]
    paths = sorted((root / "human_behavior").glob("*.py")) + sorted((root / "kernel").glob("*.py"))
    paths.append(root / "plugins" / "__init__.py")
    paths.append(root / "human_behavior" / "synthetic_quality_gate.json")
    return digest({str(path.relative_to(root)): digest(path.read_text()) for path in paths})


def preflight(config: object) -> dict[str, Any]:
    return resolve(config)


def assemble(store: Store, directory: Path) -> tuple[SimContext, WorldExecutor]:
    ctx = build_kernel(
        {
            "human_behavior": {"enabled": True},
            "random_seed": 0,
            "records": {"output_dir": str(directory / "records")},
        },
        load_entry_points=False,
    )
    ctx.extras["human_behavior_store"] = store
    manifest_path = directory / "manifest.json"
    if manifest_path.exists():
        ctx.extras["human_behavior_world_id"] = json.loads(manifest_path.read_text())["world_id"]
    from .plugin import HumanBehaviorPlugin

    plugins = builtin_plugins(engine_mode="hbe")
    if len(plugins) != 1 or type(plugins[0]) is not HumanBehaviorPlugin:
        ctx.recorder.close()
        raise HBEError("UNSUPPORTED_FEATURE", "unadapted plugin rejected before setup")
    for plugin in plugins:
        ctx.registry.register(plugin)
    if ctx.registry.setup_all(ctx) != ["human_behavior"]:
        raise HBEError("CONFIG_INVALID", "HBE plugin setup failed")
    ctx.clock.advance_seconds(store.get("meta:time")["sim_time_s"], epoch=EPOCH, timezone=TIMEZONE)
    return ctx, ctx.extras["human_behavior_executor"]


def drive(
    store: Store,
    directory: Path,
    manifest: dict,
    *,
    config: dict | None = None,
    fault_after: int = 0,
    stop_requested: Callable[[], bool] | None = None,
    recorded: dict | None = None,
    mobile_desk: Desk | None = None,
) -> dict:
    started = time.monotonic()
    ctx, executor = assemble(store, directory)
    simulation = store.get("meta:simulation")
    horizon = simulation["horizon_s"]
    processed = 0
    resolved = preflight(config)
    schedule = resolved["simulation"]
    policy = propose
    if resolved["needs"]["enabled"] or resolved["decision"]["enabled"]:
        from .routing import RoutingPolicy

        model = None
        if resolved["llm"]["provider"] != "none":
            from .model import ModelClient

            model = ModelClient(executor, resolved, recorded=recorded)
        policy = RoutingPolicy(executor, resolved, model)
    scheduler = EventScheduler(
        executor,
        seed=simulation["seed"],
        max_microsteps=schedule["max_microsteps_per_timestamp"],
        diagnostic_path=directory / "scheduler_failure.json",
        horizon=horizon,
    )
    mobile = None
    if mobile_desk is not None and policy is propose:
        from .mobile_policy import MobilePolicy

        mobile = MobilePolicy(mobile_desk, executor, simulation["seed"], horizon)
        try:
            mobile.initialize()
        except sqlite3.Error:
            mobile.available = False
    interval = schedule["checkpoint_every_events"]
    last_checkpoint = store.commit_index()
    try:
        while (item := scheduler.next_event()) is not None:
            if stop_requested is not None and stop_requested():
                raise HBEError("RUN_STOPPED", "stopped at a committed event boundary")
            _, event = item
            if event["time_s"] > horizon:
                break
            if store.commit_index() >= schedule["max_events"]:
                raise HBEError("BUDGET_EXHAUSTED", "event cap")
            with store.read_snapshot():
                active_policy = (
                    mobile if mobile and mobile.available and event["kind"] == "decision" else policy
                )
                scheduler.step(active_policy, item=item)
            if mobile and mobile.available:
                try:
                    mobile.after(event)
                except sqlite3.Error:
                    mobile.available = False
            processed += 1
            current_index = store.commit_index()
            day_changed = (
                schedule["checkpoint_at_day_boundary"]
                and event["kind"] == "day_projection"
                and event["time_s"] < horizon
            )
            if current_index - last_checkpoint >= interval or day_changed:
                entry = checkpoints.create_checkpoint(
                    store,
                    directory,
                    manifest,
                    "day_boundary" if day_changed else "event_interval",
                )
                last_checkpoint = entry["commit_index"]
            if fault_after and processed == fault_after:
                os._exit(77)
        ctx.clock.advance_seconds(horizon, epoch=EPOCH, timezone=TIMEZONE)
        for agent in store.snapshot("agent:").values():
            if agent["active_action_id"]:
                executor.settle(agent["active_action_id"])
        checkpoints.create_checkpoint(store, directory, manifest, "completed")
    except (KeyboardInterrupt, HBEError) as exc:
        if isinstance(exc, KeyboardInterrupt) or getattr(exc, "code", "") == "RUN_STOPPED":
            checkpoints.create_checkpoint(store, directory, manifest, "interrupted")
        raise
    finally:
        ctx.registry.teardown_all(ctx)
        ctx.recorder.close()
    return publish(store, directory, manifest, started=started, config=config)


def publish(
    store: Store, directory: Path, manifest: dict, *, started: float | None = None, config: dict | None = None
) -> dict:
    result = evaluate(store)
    atomic_json(directory / "validation.json", result)
    atomic_json(directory / "metrics.json", result["metrics"] | {"empirical_status": "pending"})
    atomic_json(directory / "state_final.json", store.snapshot())
    from .p2 import RoutingAudit, export

    resolved = preflight(config)
    routing = RoutingAudit() if resolved["needs"]["enabled"] or resolved["decision"]["enabled"] else None
    manifest["artifacts"] = write_exports(
        store,
        directory,
        trajectory=resolved["output"]["write_15min_projection"],
        observe_event=routing.observe if routing is not None else None,
    )
    routing_report = None
    community_report = None
    if routing is not None:
        manifest["artifacts"].update(
            export(
                store,
                directory,
                resolved,
                recorded=manifest.get("response_mode") == "recorded",
                routing=routing,
            )
        )
        routing_report = json.loads((directory / "p2.json").read_text())
        if not routing_report["valid"]:
            raise HBEError("INVARIANT_VIOLATION", "P2 budget or gate audit failed")
    if store.contains("meta:p3"):
        from . import p3

        community_report = p3.export(store, directory)
        manifest["artifacts"]["p3"] = "p3.json"
    manifest["validation_summary"] = {
        "valid": result["valid"],
        "quality_passed": result["quality_passed"],
        "violation_count": len(result["violations"]),
        "quality_failure_count": len(result["quality_failures"]),
    }
    manifest["status"] = "completed" if result["valid"] and result["quality_passed"] else "failed"
    manifest["empirical_status"] = "pending"
    manifest["model_requests"] = store.get("meta:model")["requests"] if store.contains("meta:model") else 0
    report = run_report(result, manifest, resolved["llm"]["provider"], routing_report, community_report)
    if result["valid"]:
        from . import time_use

        comparison = time_use.from_run(store, directory)
        atomic_json(directory / "time_use.json", comparison)
        manifest["artifacts"]["time_use"] = "time_use.json"
        report += "\n" + time_use.markdown(comparison)
    write_text(directory / "report.md", report)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    atomic_json(
        directory / "performance.json",
        {
            "elapsed_s": time.monotonic() - started if started is not None else None,
            "peak_rss_bytes": rss if platform.system() == "Darwin" else rss * 1024,
            "rss_scope": "process_lifetime_peak",
            "model_requests": manifest["model_requests"],
            "network_requests": 0
            if manifest.get("response_mode") == "recorded" or manifest["model_requests"] == 0
            else None,
            "network_request_upper_bound": 0
            if manifest.get("response_mode") == "recorded"
            else manifest["model_requests"],
        },
    )
    atomic_json(directory / "manifest.json", manifest)
    return manifest


def run(
    output: str | Path,
    *,
    agents: int | None = None,
    days: int | None = None,
    seed: int | None = None,
    config: dict | None = None,
    disruption: bool = True,
    fault_after: int = 0,
    fixture_dir: str | Path | None = None,
    identity: dict | None = None,
    stop_requested: Callable[[], bool] | None = None,
    recorded: dict | None = None,
    mobile_desk: Desk | None = None,
) -> dict:
    config = preflight(config)
    for key, value in (("agents", agents), ("days", days), ("seed", seed)):
        if value is not None:
            config["simulation"][key] = value
    config = preflight(config)
    agents, days, seed = (config["simulation"][key] for key in ("agents", "days", "seed"))
    integer(agents, "agents", 1)
    integer(days, "days", 1)
    integer(seed, "seed", None)
    input_metadata = None
    if fixture_dir is not None:
        state, input_metadata = load_fixture(fixture_dir)
        simulation = state["meta:simulation"]
        if any(simulation[key] != config["simulation"][key] for key in ("agents", "days", "seed")):
            raise HBEError("CONFIG_INVALID", "fixture and resolved population/duration/seed differ")
        if not disruption and simulation["disruption"]:
            raise HBEError("CONFIG_INVALID", "control requires an independently frozen control fixture")
    else:
        state = build_fixture(agents, days, seed, disruption=disruption)
    if recorded is not None:
        state = recorded["fixture"]
    if config["needs"]["enabled"]:
        from .dynamics import install

        install(state, config)
    from . import p3

    if "meta:p3" in state:
        base = {key: value for key, value in state.items() if not p3.owned_key(key)}
        if p3.enabled(config):
            p3.install(base, config, parameter_version=state["meta:p3"]["parameter_version"])
        if base != state:
            raise HBEError("CONFIG_INVALID", "P3 fixture does not match requested initial configuration")
    elif any(p3.owned_key(key) for key in state):
        raise HBEError("CONFIG_INVALID", "P3 entities lack frozen configuration")
    elif p3.enabled(config):
        p3.install(state, config)
    model_preflight = None
    if config["llm"]["provider"] != "none":
        from .model import install as install_model
        from .model_transport import inspect_model

        model_preflight = (
            {"identity": recorded["identity"]} if recorded is not None else inspect_model(config)
        )
        install_model(state, model_preflight["identity"])
    directory = Path(output).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "run_id": uuid.uuid4().hex,
        "world_id": f"synthetic-{uuid.uuid4().hex}",
        "engine_mode": "hbe",
        "event_schema_version": EVENT_SCHEMA_VERSION,
        "mechanism_version": "hbe-v1",
        "scheduler_version": SCHEDULER_VERSION,
        "fairness_version": FAIRNESS_VERSION,
        "execution_contract_version": SCHEMA_CONTRACT,
        "status": "running",
        "capabilities": ["offline-routine", "transactions", "replay", "resume"],
        "model_requests": 0,
        "empirical_status": "pending",
        "input_hash": digest(state),
        "quality_gate_hash": state["meta:quality_gate"]["hash"],
        "paired_base_hash": digest(paired_base(state)),
        "allowed_pair_difference": [
            "meta:simulation.disruption",
            "queue:external:close",
            "queue:external:reopen",
        ],
        "config_hash": digest(config),
        "code_fingerprint": code_fingerprint(),
        "implemented_scope": "opt-in P1 offline engine; empirical validation pending",
        "lock_path": str(directory / "writer.lock"),
        "execution_context": "local_cli",
    }
    metadata, capabilities, dependencies = runtime_metadata(config)
    manifest.update(metadata)
    if config["needs"]["enabled"] or config["decision"]["enabled"]:
        manifest["implemented_scope"] = "opt-in P2 dynamics and bounded choices; empirical validation pending"
    if p3.enabled(config):
        manifest["implemented_scope"] = "opt-in P3 synthetic mechanisms; empirical validation pending"
    if model_preflight is not None:
        manifest["model"] = model_preflight["identity"]
        atomic_json(directory / "model_preflight.json", model_preflight)
    if recorded is not None:
        manifest["response_mode"] = "recorded"
        atomic_json(directory / "recorded_inputs.json", recorded)
    atomic_json(directory / "capabilities.json", capabilities)
    atomic_json(directory / "dependencies.json", dependencies)
    if identity is not None:
        manifest.update(
            {key: identity[key] for key in ("run_id", "world_id", "owner_id", "execution_context")}
        )
    if identity and identity.get("mobile_mode"):
        from .mobile_compute import VERSION

        manifest["mobile_compute"] = {
            "mode": identity["mobile_mode"],
            "rule_version": VERSION,
            "counts": None,
        }
    atomic_json(directory / "manifest.json", manifest)
    atomic_json(
        directory / "config.resolved.json",
        config,
    )
    atomic_json(
        directory / "input_manifest.json",
        {"hash": digest(state), "kind": "synthetic", "fixture_version": "hbe-synthetic-v1"},
    )
    if input_metadata is not None:
        metadata = dict(input_metadata)
        if metadata["hash"] != manifest["input_hash"]:
            metadata.update(source_fixture_hash=metadata["hash"], hash=manifest["input_hash"])
        atomic_json(directory / "input_manifest.json", metadata)
    atomic_json(directory / "config.resolved.yaml", config)
    atomic_json(directory / "fixture.json", state)
    atomic_json(directory / "synthetic_quality_gate.json", state["meta:quality_gate"]["definition"])
    with (
        run_lock(manifest["lock_path"]),
        Store.create(
            directory / "state.sqlite",
            state,
            run_id=manifest["run_id"],
            dashboard_indexes=manifest["execution_context"] == "dashboard",
        ) as store,
    ):
        try:
            result = drive(
                store,
                directory,
                manifest,
                config=config,
                fault_after=fault_after,
                mobile_desk=mobile_desk,
                stop_requested=stop_requested,
                recorded=(recorded["requests"] | recorded.get("timeouts", {}))
                if recorded is not None
                else None,
            )
        except BaseException as exc:
            manifest["status"] = (
                "interrupted"
                if isinstance(exc, KeyboardInterrupt) or getattr(exc, "code", "") == "RUN_STOPPED"
                else "failed"
            )
            manifest["failure_code"] = getattr(exc, "code", type(exc).__name__)
            atomic_json(directory / "manifest.json", manifest)
            raise
    return result


def resume(
    source: str | Path,
    output: str | Path,
    *,
    identity: dict | None = None,
    stop_requested: Callable[[], bool] | None = None,
) -> dict:
    source = Path(source).resolve()
    destination = Path(output).resolve()
    manifest = json.loads((source / "manifest.json").read_text())
    if manifest.get("schema_version") != 1 or manifest.get("mechanism_version") != "hbe-v1":
        raise HBEError("SCHEMA_UNSUPPORTED", "resume manifest")
    if manifest.get("execution_context") == "dashboard":
        if identity is None or any(
            manifest.get(key) != identity.get(key)
            for key in ("run_id", "world_id", "owner_id", "execution_context")
        ):
            raise HBEError("IDENTITY_MISMATCH", "dashboard recovery requires the original owner and world")
    elif identity is not None:
        raise HBEError("IDENTITY_MISMATCH", "local runs cannot become dashboard runs")
    config = json.loads((source / "config.resolved.json").read_text())
    fixture = json.loads((source / "fixture.json").read_text())
    if (
        manifest.get("code_fingerprint") != code_fingerprint()
        or manifest.get("config_hash") != digest(config)
        or manifest.get("input_hash") != digest(fixture)
        or manifest.get("dependency_lock_hash") != digest(dependency_manifest())
    ):
        raise HBEError("VERSION_MISMATCH", "code/config/input differs from the frozen run")
    preflight(config)
    recorded = None
    if manifest.get("response_mode") == "recorded":
        if not (source / "recorded_inputs.json").is_file():
            raise HBEError("RECORDED_RESPONSE_MISSING", "recorded_inputs.json")
        recorded = json.loads((source / "recorded_inputs.json").read_text())
    if recorded is None and config["llm"]["provider"] != "none" and manifest["model"]["status"] == "ready":
        from .model_transport import inspect_model

        if inspect_model(config)["identity"] != manifest["model"]:
            raise HBEError("MODEL_CHANGED", "resume requires the frozen model identity")
    gate = frozen_gate(source)
    if fixture.get("meta:quality_gate", {}).get("hash") != digest(gate):
        raise HBEError("CONFIG_INVALID", "fixture quality gate differs from frozen definition")
    with run_lock(manifest["lock_path"]):
        with Store(source / "state.sqlite") as store:
            if store.run_id != manifest["run_id"]:
                raise HBEError("VERSION_MISMATCH", "database belongs to a different run")
            expected_initial = {
                key: value | {"schema_version": 1, "version": 1} for key, value in fixture.items()
            }
            if replay([next(iter(store.events()))]) != expected_initial:
                raise HBEError("VERSION_MISMATCH", "database initialization differs from frozen input")
            store.verify()
            source_checkpoint = checkpoints.verify_latest(store, source, manifest)
            source_commit_index = store.commit_index()
            destination.mkdir(parents=True, exist_ok=False)
            store.checkpoint(destination / "state.sqlite")
        for name in (
            "config.resolved.json",
            "config.resolved.yaml",
            "input_manifest.json",
            "fixture.json",
            "synthetic_quality_gate.json",
            "capabilities.json",
            "dependencies.json",
        ):
            (destination / name).write_bytes((source / name).read_bytes())
        manifest = manifest | {
            "recovery_attempt_id": uuid.uuid4().hex,
            "source_commit_index": source_commit_index,
            "source_checkpoint": source_checkpoint,
            "source": str(source),
            "status": "running",
        }
        if "mobile_compute" in manifest:
            manifest["source_mobile_compute"] = manifest.pop("mobile_compute")
        manifest.pop("failure_code", None)
        if recorded is not None:
            atomic_json(destination / "recorded_inputs.json", recorded)
        atomic_json(destination / "manifest.json", manifest)
        with Store(destination / "state.sqlite") as store:
            try:
                return drive(
                    store,
                    destination,
                    manifest,
                    config=config,
                    stop_requested=stop_requested,
                    recorded=(recorded["requests"] | recorded.get("timeouts", {}))
                    if recorded is not None
                    else None,
                )
            except BaseException as exc:
                manifest["status"] = (
                    "interrupted"
                    if isinstance(exc, KeyboardInterrupt) or getattr(exc, "code", "") == "RUN_STOPPED"
                    else "failed"
                )
                manifest["failure_code"] = getattr(exc, "code", type(exc).__name__)
                atomic_json(destination / "manifest.json", manifest)
                raise
