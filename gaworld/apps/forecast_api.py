"""Dashboard backend for 未来预测 — the research workbench's forecast tab.

Reached through :mod:`gaworld.apps.research_api`, which forwards everything
under ``/api/research/forecast`` here.

A run is ``seeds × 2 worlds × steps × residents`` model calls, so it is a job
on a :class:`JobStore`; the finished run is written to ``output/forecast/``
and listed from disk, so a restart loses only runs still in flight.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from gaworld.accounts import ownership
from gaworld.apps.game_jobs import JobStore
from gaworld.forecast import events as fce
from gaworld.forecast import run as fcrun
from gaworld.forecast import scenario as fcs

_JOBS = JobStore("forecast")

#: Injected by tests; ``None`` means the configured provider via ``call_llm``.
_LLM_OVERRIDE: Callable[[str, str, str], str] | None = None

PREFIX = "/api/research/forecast"


def _llm(provider: str, task: str, temperature: float, max_tokens: int) -> Callable[[str], str]:
    def call(prompt: str) -> str:
        if _LLM_OVERRIDE is not None:
            return _LLM_OVERRIDE(prompt, task, provider)
        from gaworld.llm.providers import call_llm

        return str(
            call_llm(
                prompt,
                task=f"research.forecast.{task}",
                provider=provider or None,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        )

    return call


def reset() -> None:
    """Drop in-memory jobs. Used by tests; production code never calls it."""
    _JOBS.reset()


def _horizon_plans() -> list[dict[str, Any]]:
    """The preset horizons with their step plans and their cost."""
    from gaworld.forecast.scenario import plan_steps, sim_start_date

    start = sim_start_date()
    plans: list[dict[str, Any]] = []
    for key, preset in fcs.HORIZONS.items():
        periods = plan_steps(preset["unit"], preset["span_steps"], preset["after_steps"], start)
        total_steps = preset["span_steps"] + preset["after_steps"]
        plans.append(
            {
                "key": key,
                "label": preset["label"],
                "unit": preset["unit"],
                "span_steps": preset["span_steps"],
                "after_steps": preset["after_steps"],
                "total_steps": total_steps,
                "total_days": int(periods[-1].end_day),
                "event_day": int(periods[preset["span_steps"] - 1].end_day),
                "event_step": preset["span_steps"] - 1,
            }
        )
    return plans


def overview() -> dict[str, Any]:
    """What the page needs to draw itself."""
    from gaworld.forecast.verdict import band_table
    from gaworld.interview.roster import city_catalogue
    from gaworld.research.base_config import providers

    return {
        "events": fce.list_events(),
        "cities": city_catalogue(),
        "horizons": _horizon_plans(),
        # The bands the verdict uses, with the numbers that decide them,
        # so the page can show the reader where a run landed instead of
        # repeating the thresholds in the frontend.
        "bands": band_table(),
        "limits": {
            "seeds": list(fcs.SEED_CHOICES),
            "residents": list(fcs.RESIDENT_CHOICES),
            "max_horizon_days": fcs.MAX_HORIZON_DAYS,
            "default_seeds": fcs.DEFAULT_SEEDS,
            "default_residents": fcs.DEFAULT_RESIDENTS,
        },
        "providers": providers(),
        "runs": ownership.owned(fcrun.list_runs()),
    }


def start_run(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate the request and start the job."""
    payload = payload if isinstance(payload, dict) else {}
    provider = str(payload.get("provider") or "")
    scenario = fcs.normalize_scenario(payload)

    def work(progress: Callable[[float, str], None]) -> dict[str, Any]:
        run = fcrun.run_forecast(
            scenario,
            simulate=lambda sc, run_id: fcrun.default_simulate(
                sc,
                run_id,
                progress=progress,
                react=_llm(provider, "judge", temperature=0.0, max_tokens=300),
            ),
            rehearse=lambda sc: fcrun.default_rehearse(
                sc, react=_llm(provider, "rehearse", temperature=0.7, max_tokens=400)
            ),
            effects=lambda sc, worlds: fcrun.default_effects(sc, worlds),
            progress=progress,
        )
        run.update(ownership.stamp())
        fcrun.save_run(run)
        return {"run_id": run["id"]}

    return {"job_id": _JOBS.run(work)}


def _parts(path: str) -> list[str]:
    """``/api/research/forecast/a/b`` → ``["a", "b"]``."""
    return [part for part in path[len(PREFIX) :].split("/") if part]


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    parts = _parts(path)
    if not parts:
        return overview(), 200
    if parts[0] == "jobs" and len(parts) == 2:
        record = _JOBS.status(parts[1])
        return (record, 200) if record else ({"error": "Unknown job"}, 404)
    run = fcrun.load_run(parts[0])
    if run is None or not ownership.visible(run):
        return {"error": "Unknown forecast run"}, 404
    if len(parts) == 1:
        return run, 200
    if len(parts) == 2 and parts[1] == "export":
        from gaworld.forecast import report as fcrp

        return {"filename": f"{run['id']}.md", "markdown": fcrp.export_markdown(run)}, 200
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    payload = payload if isinstance(payload, dict) else {}
    parts = _parts(path)
    try:
        if parts == ["run"]:
            return start_run(payload), 202
        if len(parts) == 2 and parts[1] == "delete":
            if not ownership.visible(fcrun.load_run(parts[0])):
                return {"error": "Unknown forecast run"}, 404
            return {"deleted": fcrun.delete_run(parts[0]), "run_id": parts[0]}, 200
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


__all__ = ["handle_get", "handle_post", "overview", "reset", "start_run"]
