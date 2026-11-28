"""The orchestrator: three tracks, one run record, one directory.

The three tracks are run side by side and their readings are kept side by
side. Nothing averages them into one number, because a mechanism frequency
and a resident's expectation are not the same kind of thing.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gaworld.forecast import effects as ffx
from gaworld.forecast import judge as fcj
from gaworld.forecast import report as fcrp
from gaworld.forecast import residents as fcr
from gaworld.forecast import simulation as fsim
from gaworld.forecast import verdict as fcv

#: Where the runs live, relative to the repo root.
FORECAST_DIRNAME = "output/forecast"

_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")

#: Overridden by the tests; ``None`` means the repo's own output tree.
_ROOT_OVERRIDE: str | None = None


def set_root(root: str | None) -> None:
    """Point the store at another directory. Used by tests."""
    global _ROOT_OVERRIDE
    _ROOT_OVERRIDE = root


def forecast_root() -> Path:
    if _ROOT_OVERRIDE:
        return Path(_ROOT_OVERRIDE)
    from gaworld.settings.overrides import PROJECT_ROOT

    return Path(PROJECT_ROOT) / FORECAST_DIRNAME


def _safe_id(value: str) -> str:
    if not _ID_RE.fullmatch(str(value or "")):
        raise KeyError(value)
    return str(value)


def new_run_id() -> str:
    return f"fc_{time.strftime('%Y%m%d_%H%M%S')}"


def save_run(run: dict[str, Any]) -> None:
    path = forecast_root() / f"{_safe_id(run['id'])}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_run(run_id: str) -> dict[str, Any] | None:
    try:
        path = forecast_root() / f"{_safe_id(run_id)}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
    except (KeyError, OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def delete_run(run_id: str) -> bool:
    try:
        path = forecast_root() / f"{_safe_id(run_id)}.json"
    except KeyError:
        return False
    if not path.exists():
        return False
    path.unlink()
    return True


def list_runs() -> list[dict[str, Any]]:
    root = forecast_root()
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json")) if root.exists() else []:
        data = load_run(path.stem)
        if data:
            rows.append(data)
    rows.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return rows


def run_forecast(
    scenario: Any,
    *,
    simulate: Callable[[Any, str], list[dict[str, Any]]] | None = None,
    rehearse: Callable[[Any], dict[str, Any]] | None = None,
    effects: Callable[[Any, list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
    progress: Callable[[float, str], None] | None = None,
    repo_root: str | None = None,
) -> dict[str, Any]:
    """Run the three tracks and assemble the run record.

    The three callables are injected so the whole orchestration is testable
    without a simulator: ``simulate`` returns the world's readings,
    ``rehearse`` the residents' answers, ``effects`` the paired difference.
    """
    from gaworld.forecast.scenario import estimate_calls

    def say(fraction: float, message: str) -> None:
        if progress:
            progress(fraction, message)

    run_id = new_run_id()
    say(0.02, "正在准备世界…")

    worlds: list[dict[str, Any]] = []
    if simulate is not None:
        worlds = list(simulate(scenario, run_id))
    say(0.7, "正在读居民的回答…")

    rehearsal: dict[str, Any] = {}
    if rehearse is not None:
        rehearsal = dict(rehearse(scenario))
    say(0.85, "正在比较两个世界…")

    impact_effects: list[dict[str, Any]] = []
    if effects is not None:
        impact_effects = list(effects(scenario, worlds))

    mechanism = fcv.mechanism_frequency(worlds, seeds=scenario.seeds)
    resident = fcv.resident_rate(rehearsal)
    verdict = fcv.band(mechanism["frequency"], ok_worlds=mechanism["ok_worlds"], seeds=scenario.seeds)
    agreement = fcv.agreement(mechanism["frequency"], resident["rate"])

    run: dict[str, Any] = {
        "id": run_id,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "scenario": scenario.to_dict(),
        "city": scenario.city,
        "city_name": scenario.city_name,
        "event": scenario.event.to_dict(),
        "horizon": scenario.horizon,
        "horizon_label": scenario.horizon_label,
        "seeds": scenario.seeds,
        "residents": scenario.residents,
        "cost": estimate_calls(scenario),
        "mechanism": mechanism,
        "resident": resident,
        "agreement": agreement,
        "verdict": verdict,
        "impact": {"effects": impact_effects},
        "worlds": worlds,
        "rehearsal": rehearsal,
    }
    say(0.95, "正在写报告…")
    run["report"] = _write_report(run)
    return run


def _write_report(run: dict[str, Any]) -> str:
    """The run's own directory: the Markdown report and the raw readings."""
    directory = forecast_root() / run["id"]
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "report.md"
    path.write_text(fcrp.export_markdown(run), encoding="utf-8")
    (directory / "rehearsal.json").write_text(
        json.dumps(run.get("rehearsal") or {}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (directory / "estimate.json").write_text(
        json.dumps(run.get("impact") or {}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return os.path.relpath(path, forecast_root().parent.parent)


def default_simulate(
    scenario: Any,
    run_id: str,
    *,
    progress: Any = None,
    repo_root: str | None = None,
    react: Callable[[str], str] | None = None,
) -> list[dict[str, Any]]:
    """The real simulation track: every seed's pair of worlds.

    The worlds live under the run's own directory
    (``output/forecast/<run_id>/s1/worlds/s1-baseline``), so a run's
    artifacts are all in one place and a run can be deleted as one.

    ``react`` is the model call the near-miss judgement uses; without it
    the suspects stay unjudged and the frequency is unaffected — a suspect
    never counts as a hit either way.
    """
    from gaworld.settings.overrides import PROJECT_ROOT

    root = repo_root or str(PROJECT_ROOT)
    run_dir = os.path.join(FORECAST_DIRNAME, run_id)
    people = fcr.sample_people(scenario.city, scenario.residents, scenario.seed)
    agent_ids = [int(person["id"]) for person in people] or list(scenario.agent_ids)
    judge = fcj.build_event_judge(react, scenario.event) if react is not None else None

    worlds: list[dict[str, Any]] = []
    for index in range(1, scenario.seeds + 1):
        seed = scenario.seed + index - 1
        if progress:
            progress(0.05 + 0.6 * (index - 1) / scenario.seeds, f"正在跑第 {index}/{scenario.seeds} 组世界…")
        baseline, shock = fsim.run_seed(
            scenario,
            seed_index=index,
            seed=seed,
            agent_ids=agent_ids,
            repo_root=root,
            run_dir=run_dir,
        )
        for result in (baseline, shock):
            fsim.read_world(root, result, scenario, judge=judge)
            worlds.append(result.to_dict())
    return worlds


def default_rehearse(scenario: Any, *, react: Callable[[str], str]) -> dict[str, Any]:
    """The real resident track."""
    people = fcr.sample_people(scenario.city, scenario.residents, scenario.seed)
    return fcr.run_rehearsal(scenario, people=people, react=react)


def default_effects(scenario: Any, worlds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The real paired difference between the two worlds of each seed.

    One row per metric and seed, then pooled over the seeds: the seed is
    one draw of the whole simulation, so it — not the resident — is the
    unit of replication.
    """
    from gaworld.settings.overrides import PROJECT_ROOT

    root = str(PROJECT_ROOT)
    rows: list[dict[str, Any]] = []
    quiet = {world.get("world_id"): world for world in worlds if world.get("role") == "baseline"}
    for world in worlds:
        if world.get("role") != "shock":
            continue
        seed_index = str(world.get("world_id") or "").split("-")[0]
        baseline = quiet.get(f"{seed_index}-baseline") or {}
        if not baseline:
            continue
        for row in ffx.paired_effects(
            os.path.join(root, baseline.get("state_csv") or ""),
            os.path.join(root, world.get("state_csv") or ""),
            event_step=scenario.event_step,
        ):
            row["seed"] = world.get("world_id")
            rows.append(row)
    return ffx.pool_effects(rows)


__all__ = [
    "FORECAST_DIRNAME",
    "default_effects",
    "default_rehearse",
    "default_simulate",
    "delete_run",
    "forecast_root",
    "list_runs",
    "load_run",
    "new_run_id",
    "run_forecast",
    "save_run",
    "set_root",
]
