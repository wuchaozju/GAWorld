"""Paired, opt-in governance experiments. No city or resident state is mutated."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import asdict
from statistics import fmean
from types import ModuleType
from typing import Any

import numpy as np

from gaworld.parallel.causal import bootstrap_ci

from . import cascade, cognition, commons, coordination, incentives, institutions, rules, teams, volunteer
from .model import Experiment, Scenario, Trial
from .references import REFERENCES, SOURCE
from .transfer import guidance

MAX_CALLS = 240
TRACE_TRIALS = 8
_GROUPS: dict[str, tuple[Experiment | ModuleType, ...]] = {
    "collective": (coordination, commons, rules, cascade, volunteer),
    "cognition": tuple(cognition.SCENARIOS),
    "teams": tuple(teams.SCENARIOS),
    "incentives": tuple(incentives.SCENARIOS),
    "institutions": tuple(institutions.SCENARIOS),
}
_SCENARIOS = {s.SPEC.key: s for items in _GROUPS.values() for s in items}
_FAMILIES = {s.SPEC.key: family for family, items in _GROUPS.items() for s in items}
# Descriptive outcomes have a meaningful difference but no preferred direction.
_NEUTRAL = {
    "volunteer": ["first_share"],
    "correlation": ["weight"],
    "transaction_costs": ["external"],
    "checks": ["dissent"],
    "oligarchy": ["delegated"],
    "structural_holes": ["via_broker"],
    "weak_ties": ["contacts"],
    "polycentric": ["transfers"],
}


def _describe(spec: Scenario) -> dict[str, Any]:
    return {
        **asdict(spec),
        "family": _FAMILIES[spec.key],
        "source": REFERENCES.get(spec.key, SOURCE),
        "neutral": list(_NEUTRAL.get(spec.key, [])),
        "guidance": {
            arm: guidance(spec.key, arm, rule) for arm, rule in spec.instructions.items() if arm != "control"
        },
    }


def catalog() -> list[dict[str, Any]]:
    return [_describe(s.SPEC) for s in _SCENARIOS.values()]


def validate(payload: dict[str, Any], *, library_rule: str = "") -> dict[str, Any]:
    """Accept a bounded design, never client-supplied prompts for the control or scores."""
    if not isinstance(payload, dict):
        raise ValueError("请提供实验设计")
    key = payload.get("scenario")
    if not isinstance(key, str) or key not in _SCENARIOS:
        raise ValueError("请选择治理场景")
    spec = _SCENARIOS[key].SPEC
    mode = payload.get("mode", "offline")
    if mode not in ("llm", "offline"):
        raise ValueError("请选择离线演示或模型实验")
    arms = payload.get("interventions")
    allowed = set(spec.arms) - {"control"}
    if mode == "llm":
        allowed.add("custom")
    if (
        not isinstance(arms, list)
        or not arms
        or not all(isinstance(a, str) and a in allowed for a in arms)
        or len(arms) != len(set(arms))
    ):
        raise ValueError("请至少选择一种适用的干预，不能重复。对照组已自动加入。")
    rule = payload.get("custom_rule", "") if "custom" in arms else ""
    if library_rule:
        if "custom" not in arms or not library_rule.strip() or len(library_rule) > 1800:
            raise ValueError("请勾选自定义约定，组合制度不能超过 1800 字")
        rule = library_rule
    elif not isinstance(rule, str) or len(rule) > 400 or ("custom" in arms and not rule.strip()):
        raise ValueError("请填写 1 至 400 字的自定义协作约定")
    provider = payload.get("provider", "") if mode == "llm" else ""
    if not isinstance(provider, str) or len(provider) > 128:
        raise ValueError("模型名称无效")

    def integer(name: str, default: int, low: int, high: int) -> int:
        value = payload.get(name, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name} 应为 {low} 至 {high} 之间的整数")
        return value

    n = integer("team_size", 6, 3, 12)
    trials = integer("trials", 1 if mode == "llm" else 10, 1, 100)
    seed = integer("seed", 42, 0, 2**31 - 1)
    calls = n * spec.rounds * trials * (1 + len(arms)) if mode == "llm" else 0
    if calls > MAX_CALLS:
        raise ValueError(
            f"预计需要 {calls} 次模型决策，超过单次上限 {MAX_CALLS}。请减少人数、组数或重复次数。"
        )
    return {
        "scenario": key,
        "interventions": list(arms),
        "mode": mode,
        "provider": provider.strip(),
        "custom_rule": rule.strip(),
        "team_size": n,
        "trials": trials,
        "seed": seed,
        "max_decisions": calls,
    }


def _interval(diffs: list[float], seed: int) -> list[float] | None:
    if len(diffs) < 10:
        return None
    return list(bootstrap_ci(np.asarray(diffs), np.random.default_rng(seed))[:2])


def _label_effects(trials: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    """Compare attribution effects within each source structure, paired by task."""
    if not {"control", "copied", "independent", "attributed"} <= trials[0]["metrics"].keys():
        return {}
    metrics = [trial["metrics"] for trial in trials]
    independent = [m["independent"]["weight"] - m["control"]["weight"] for m in metrics]
    copied = [m["attributed"]["weight"] - m["copied"]["weight"] for m in metrics]
    diffs = [a - b for a, b in zip(copied, independent, strict=True)]
    return {
        "metric": "weight",
        "independent": fmean(independent),
        "copied": fmean(copied),
        "interaction": fmean(diffs),
        "interval": _interval(diffs, seed),
    }


def _summarize(spec: Scenario, arm: str, trials: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    """Resample whole matched teams. Individual turns and agents are dependent."""
    summary = {}
    for key in spec.metrics:
        values = [trial["metrics"][arm][key] for trial in trials]
        row: dict[str, Any] = {"mean": fmean(values)}
        if arm != "control":
            diffs = [v - trial["metrics"]["control"][key] for v, trial in zip(values, trials, strict=True)]
            row.update(
                delta=fmean(diffs),
                interval=_interval(diffs, seed),
            )
            sign = -1 if key in spec.lower else 1
            if key in _NEUTRAL.get(spec.key, []):
                row.update(better=None, worse=None)
            else:
                row.update(better=sum(sign * d > 0 for d in diffs), worse=sum(sign * d < 0 for d in diffs))
        summary[key] = row
    return summary


def run(
    config: dict[str, Any],
    *,
    decide: Callable[[str], str] | None = None,
    progress: Callable[[float, str], None] | None = None,
    library_rule: str = "",
) -> dict[str, Any]:
    config = validate(config, library_rule=library_rule)
    llm = config["mode"] == "llm"
    if llm != (decide is not None):
        raise ValueError("实验模式与决策方式不一致")
    scenario = _SCENARIOS[config["scenario"]]
    spec = scenario.SPEC
    design = _describe(spec)
    if config["custom_rule"]:
        design["arms"]["custom"] = "自定义约定"
        design["instructions"]["custom"] = config["custom_rule"]
    arms = ["control", *config["interventions"]]
    trials = []
    count = config["trials"]
    n = config["team_size"]
    decisions = 0

    def advance() -> None:
        nonlocal decisions
        decisions += 1
        if llm and progress:
            total = config["max_decisions"]
            progress(decisions / total, f"已完成 {decisions} 次决策，上限 {total} 次")

    for i in range(count):
        seed = (config["seed"] + i) % 2**31
        # Rotate execution order without changing the scenario's stream of random draws.
        order = arms.copy()
        random.Random(f"order/{seed}").shuffle(order)
        metrics, traces = {}, {}
        for arm in order:
            # A custom convention has the exact same environment as the control.
            custom = arm == "custom"
            trial = Trial(
                spec,
                "control" if custom else arm,
                n,
                seed,
                decide,
                extra_rule=config["custom_rule"] if custom else "",
                advance=advance,
            )
            metrics[arm] = scenario.simulate(trial)
            if llm or i < TRACE_TRIALS:
                traces[arm] = trial.events
        trials.append({"seed": seed, "order": order, "metrics": metrics, "traces": traces})
        if not llm and progress:
            progress((i + 1) / count, f"已完成 {i + 1} / {count} 组配对")
    return {
        "version": 1,
        "source": design["source"],
        "config": config,
        "design": design,
        "decisions": decisions,
        "label_effects": _label_effects(trials, config["seed"]) if spec.key == "correlation" else None,
        "summary": {arm: _summarize(spec, arm, trials, config["seed"]) for arm in arms},
        "trials": trials,
    }
