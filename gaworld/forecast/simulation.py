"""Running the simulation track: paired worlds, one quiet and one shocked.

The two worlds of a seed share everything — the same residents, the same
random seed, the same horizon, the same model — and differ only in whether
the event was injected. The quiet world is the one that answers "will this
happen by itself"; the shocked world answers "what would it do".

The shock travels through the **life-event** channel, not through
``policy_events``: under fast-forward the tick megaloop is skipped, so the
policy-event channel never fires, while the life-event queue is drained on
every step.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from gaworld.parallel.runner import ExperimentRunner, prepare_experiment, write_manifest
from gaworld.parallel.spec import ExperimentSpec, WorldSpec

#: Where a forecast's artifacts live, relative to the repo root.
FORECAST_ROOT = "output/forecast"

BASELINE = "baseline"
SHOCK = "shock"


@dataclass
class WorldResult:
    """One world of one seed, and what came out of it."""

    world_id: str
    seed: int
    role: str
    directory: str
    status: str = "pending"
    error: str = ""
    timeline: str = ""
    state_csv: str = ""
    responses_dir: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    matched: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == "done"

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_id": self.world_id,
            "seed": self.seed,
            "role": self.role,
            "directory": self.directory,
            "status": self.status,
            "error": self.error,
            "timeline": self.timeline,
            "state_csv": self.state_csv,
            "responses_dir": self.responses_dir,
            "events": list(self.events),
            "matched": dict(self.matched),
        }


def world_ids(seed_index: int) -> tuple[str, str]:
    """The two world ids of one seed."""
    return (f"s{seed_index}-baseline", f"s{seed_index}-shock")


def build_spec(
    scenario: Any,
    *,
    seed_index: int,
    seed: int,
    agent_ids: list[int],
) -> ExperimentSpec:
    """The experiment of one seed: a quiet world and a shocked one."""
    baseline_id, shock_id = world_ids(seed_index)
    return ExperimentSpec(
        name=f"未来预测 · {scenario.city_name} · {scenario.event.name}",
        note=f"第 {seed_index} 组种子 · {scenario.horizon_label}",
        worlds=[
            WorldSpec(id=baseline_id, label=f"第 {seed_index} 组 · 不注入", role=BASELINE, events=[]),
            WorldSpec(
                id=shock_id,
                label=f"第 {seed_index} 组 · 注入「{scenario.event.name}」",
                role="treatment",
                events=[],
            ),
        ],
        baseline_id=baseline_id,
        sim_days=int(scenario.total_days),
        agent_ids=list(agent_ids),
        seed=int(seed),
        llm_provider=scenario.provider or None,
        fast=False,
        # Left empty on purpose: ``world_overrides`` decides the step unit from
        # the execution mode alone — it forces unit="day" for "daily_brief" and
        # disables fast-forward for "tick". The forecast needs the unit the
        # scenario chose, so it writes it onto the manifest itself.
        execution_mode="",
        max_parallel=2,
    )


def patch_overrides(manifest: dict[str, Any], scenario: Any) -> None:
    """Pin both simulations to the sampled population and the same horizon."""
    from gaworld import worlds
    from gaworld.city.config import agent_file_overrides
    from gaworld.forecast.residents import roster_city
    from gaworld.settings.overrides import deep_update
    from gaworld.worlds import paths

    city = roster_city(scenario.city)
    world = paths.current_world()
    seed = None
    if world and city == (paths.effective_config().get("city") or ""):
        seed = worlds.seed_paths(world["id"])
    for entry in manifest["worlds"].values():
        overrides = entry["overrides"]
        overrides["city"] = city
        if seed:
            # Only inherit inputs. Each simulation keeps its own output paths.
            overrides["csv_path"], overrides["md_path"] = seed
            deep_update(overrides, agent_file_overrides(os.path.dirname(seed[0])))
        overrides["long_run"] = {
            "enabled": True,
            "unit": scenario.unit,
            "brief_llm": True,
        }
        overrides["simulate_realtime"] = False
        overrides["sim_days"] = int(scenario.total_days)
        if scenario.agent_ids:
            overrides["agent_ids"] = list(scenario.agent_ids)


def inject_shock(repo_root: str, world_dir: str, scenario: Any) -> str:
    """Put the event into the shocked world as a city-wide life event.

    An empty ``agent_ids`` reaches every resident and ``scope="city"`` says
    the event is not personal. The event carries no ``state_effects``: the
    difference between the two worlds must come from the model's own
    appraisal of the event, not from a delta this module invented.
    """
    from gaworld.events.life import add_life_event

    absolute = os.path.join(repo_root, world_dir, "life_events")
    payload = {
        "title": scenario.event.name,
        "description": scenario.event.shock_text,
        "severity": float(scenario.event.severity),
        "scope": "city",
        "agent_ids": [],
        "day": int(scenario.event_day),
        "time": "23:59",
        "schedule_mode": "scheduled",
        "created_by": "forecast",
    }
    event = add_life_event(payload, {"life_events": {"event_dir": absolute}})
    return str(event.get("id") or "")


def _state_by_id(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("id")): item for item in (manifest.get("world_timings") or []) if isinstance(item, dict)
    }


def run_seed(
    scenario: Any,
    *,
    seed_index: int,
    seed: int,
    agent_ids: list[int],
    repo_root: str,
    run_dir: str,
    progress: Any = None,
) -> tuple[WorldResult, WorldResult]:
    """Run one seed's two worlds and return both results.

    The runner's ``reset`` is skipped: the reset clears the world's own
    life-event directory, which is where the shock has just been written, and
    a freshly created world directory has nothing to clear anyway.
    """
    from gaworld.settings import CONFIG

    spec = build_spec(scenario, seed_index=seed_index, seed=seed, agent_ids=agent_ids)
    manifest = prepare_experiment(
        spec,
        repo_root,
        output_root=run_dir,
        experiment_id=f"s{seed_index}",
        base_config=CONFIG,
        group=scenario.city,
    )
    patch_overrides(manifest, scenario)
    write_manifest(repo_root, manifest)

    baseline_id, shock_id = world_ids(seed_index)
    inject_shock(repo_root, manifest["worlds"][shock_id]["dir"], scenario)

    runner = ExperimentRunner(manifest, repo_root, max_parallel=2, reset=False)
    runner.run(on_progress=progress)

    states = _state_by_id(manifest)
    results = []
    for world_id, role in ((baseline_id, BASELINE), (shock_id, SHOCK)):
        entry = manifest["worlds"][world_id]
        state = states.get(world_id) or {}
        results.append(
            WorldResult(
                world_id=world_id,
                seed=int(seed),
                role=role,
                directory=entry["dir"],
                status=str(state.get("status") or "unknown"),
                error=str(state.get("error") or ""),
                timeline=os.path.join(entry["dir"], "environment", "timeline.jsonl"),
                state_csv=entry["state_csv"],
                responses_dir=os.path.join(entry["dir"], "event_impact"),
            )
        )
    return results[0], results[1]


def read_world(repo_root: str, result: WorldResult, scenario: Any, *, judge: Any = None) -> WorldResult:
    """Read a world's own events and match the event's signature.

    Only the events up to the target day count: something that happens after
    the forecast's horizon is not the forecast's answer.
    """
    from gaworld.forecast.signature import match_stream, read_timeline

    timeline = os.path.join(repo_root, result.timeline)
    events = read_timeline(timeline)
    window = [item for item in events if int(item.get("day") or 0) <= scenario.event_day]
    result.events = window
    result.matched = match_stream(window, scenario.event.signature, judge=judge)
    return result


def read_appraisals(repo_root: str, result: WorldResult) -> list[dict[str, Any]]:
    """Every resident's appraisal of the events they received."""
    import csv

    directory = os.path.join(repo_root, result.responses_dir)
    if not os.path.isdir(directory):
        return []
    rows: list[dict[str, Any]] = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".csv"):
            continue
        try:
            with open(os.path.join(directory, name), newline="", encoding="utf-8") as handle:
                rows.extend(dict(row) for row in csv.DictReader(handle))
        except OSError:
            continue
    return rows


__all__ = [
    "BASELINE",
    "FORECAST_ROOT",
    "SHOCK",
    "WorldResult",
    "build_spec",
    "inject_shock",
    "patch_overrides",
    "read_appraisals",
    "read_world",
    "run_seed",
    "world_ids",
]
