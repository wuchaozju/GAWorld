"""Preregistered, offline HBE baseline and ablation experiments with a held-out diary."""

from __future__ import annotations

import hashlib
import json
import platform
import sqlite3
import time
from pathlib import Path
from statistics import fmean

from .contracts import HBEError, digest, integer
from .cross_engine import read_metrics
from .inputs import build_files, load_config, load_fixture
from .p4_calibration import load_frozen, predict
from .p4_data import read_metadata, read_split
from .p4_matrix_metrics import (
    DRAWS,
    MIN_HOUSES,
    activity_summary,
    comparisons,
    duration_comparison,
    hierarchical_interval,
    observed_days,
    paired_interval,
    regularity,
    sequence,
    simulated_days,
)
from .parameters import ROUTINE
from .runtime import code_fingerprint, run
from .storage import atomic_json

ARMS = ("S0", "A0", "B1", "B2", "B3", "B4", "B5", "B6", "B6-no-norms", "B6-no-learning")
PARENTS = dict(zip(ARMS[1:8], ARMS[:7], strict=True)) | {"B6-no-norms": "B6", "B6-no-learning": "B6"}
MECHANISMS = {
    "S0": "fixed schedule conditional on occupation and weekday; no executor",
    "A0": "synthetic conditional semi-Markov routine, bounded physical executor, no LLM",
    "B1": "A0 plus registered fitted occupation-dependent sleep prior",
    "B2": "B1 plus physiological dynamics and emergency heuristic, other actions use routine",
    "B3": "B2 plus caregiver eligibility and automatic household transfers",
    "B4": "B3 plus candidate feasibility, adaptation and deliberation gate on every decision; provider none",
    "B5": "B4 plus social invitations and community norms",
    "B6": "B5 plus daily evidence-driven habit updates",
    "B6-no-norms": "B6 without community norms; invitations and learning remain enabled",
    "B6-no-learning": "B6 without daily learning; equivalent B5 protocol",
}


def _read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _config(arm: str) -> dict | None:
    if arm == "S0":
        return None
    level = 6 if arm.startswith("B6") else 0 if arm == "A0" else int(arm[1])
    cfg: dict = {"output": {"write_15min_projection": False}}
    if level >= 2:
        cfg["needs"] = {"enabled": True}
        if level <= 3:
            cfg["routine"] = {"model": "needs_first"}
    if level >= 3:
        cfg["subsidy"] = {"enabled": True}
    if level >= 4:
        cfg["decision"] = {"enabled": True}
    if level >= 5:
        cfg["social"] = {"enabled": True}
        cfg["norms"] = {"enabled": arm != "B6-no-norms"}
    if level == 6 and arm != "B6-no-learning":
        cfg["learning"] = {"enabled": True}
    return cfg


def _spec(matrix: Path) -> dict:
    spec = load_config(str(matrix), environment=False)
    if (
        type(spec.get("schema_version")) is not int
        or spec["schema_version"] != 1
        or spec.keys()
        - {
            "schema_version",
            "agents",
            "days",
            "seeds",
            "dataset",
            "fit",
            "arms",
            "legacy_manifest",
            "legacy_sha256",
        }
    ):
        raise HBEError("CONFIG_INVALID", "unsupported matrix schema or field")
    seeds = spec.get("seeds")
    if (
        not isinstance(seeds, list)
        or not seeds
        or any(type(s) is not int for s in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise HBEError("CONFIG_INVALID", "seeds must be predeclared distinct integers")
    for key in ("agents", "days"):
        integer(spec.get(key), key, 1)
    for key in ("dataset", "fit"):
        if not isinstance(spec.get(key), str) or not spec[key]:
            raise HBEError("CONFIG_INVALID", f"missing matrix {key}")
    arms = spec.setdefault("arms", list(ARMS))
    if (
        not isinstance(arms, list)
        or not arms
        or any(not isinstance(a, str) or a not in ARMS for a in arms)
        or len(set(arms)) != len(arms)
    ):
        raise HBEError("CONFIG_INVALID", "unknown or duplicate matrix arm")
    if ("legacy_manifest" in spec) != ("legacy_sha256" in spec):
        raise HBEError("CONFIG_INVALID", "legacy evidence requires a frozen manifest and its SHA256")
    return spec


def _legacy(spec: dict, root: Path) -> dict:
    result: dict = {
        "status": "not_evaluated",
        "reason": "No matched P0 behavioral episode and population snapshot. The legacy adapter exposes operations only.",
    }
    if "legacy_manifest" in spec:
        if not isinstance(spec["legacy_manifest"], str) or not isinstance(spec["legacy_sha256"], str):
            raise HBEError("CONFIG_INVALID", "legacy evidence needs a path and a SHA256")
        path = root / spec["legacy_manifest"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != spec["legacy_sha256"]:
            raise HBEError("DATA_INVALID", "legacy checksum mismatch")
        identity, measures = read_metrics(str(path))
        if identity["engine"] != "legacy":
            raise HBEError("DATA_INVALID", "archived legacy evidence required")
        result["archived_operations"] = {
            "sha256": spec["legacy_sha256"],
            "identity": identity,
            "metrics": measures,
        }
    return result


def _fixtures(root: Path, spec: dict, seed: int, parameters: dict) -> dict:
    base = root / "base"
    built = build_files(base, agents=spec["agents"], days=spec["days"], seed=seed)
    state, metadata = load_fixture(base)
    low = ROUTINE["wake_min_s"]
    high = low + ROUTINE["wake_span_s"] - 1
    night = 86400 - ROUTINE["sleep_start_s"]
    clipped = 0
    groups = {}
    for key, agent in state.items():
        if not key.startswith("agent:"):
            continue
        target = 60 * predict(parameters, agent["occupation"]) - night
        # Keep a minute of within-stratum variation even for targets outside executor support.
        center = max(low + 60, min(high - 60, target))
        clipped += int(target != center)
        groups[agent["occupation"]] = {
            "fitted_sleep_min": (night + target) / 60,
            "applied_center_sleep_min": (night + center) / 60,
        }
        jitter = 2 * (agent["wake_s"] - low) / (high - low) - 1
        agent["wake_s"] = round(center + jitter * min(center - low, high - center))
    fitted = root / "fitted"
    fitted.mkdir()
    metadata.update(
        hash=digest(state),
        source_fixture_hash=built["hash"],
        adaptation="frozen sleep prior modifies only agent.wake_s",
        fitted_checksum=parameters["checksum"],
    )
    atomic_json(fitted / "fixture.json", state)
    atomic_json(fitted / "input_manifest.json", metadata)
    return {
        "base_hash": built["hash"],
        "fitted_hash": metadata["hash"],
        "clipped_agents": clipped,
        "centers": groups,
    }


def _run_arm(
    name: str, seed: int, root: Path, fixture: Path, hashes: dict, spec: dict
) -> tuple[dict, list[dict]]:
    state, manifest = load_fixture(fixture)
    expected = hashes["base_hash" if name in ("A0", "S0") else "fitted_hash"]
    if manifest["hash"] != expected:
        raise HBEError("DATA_INVALID", "fixture differs from frozen matrix")
    row: dict = {
        "seed": seed,
        "base_hash": hashes["base_hash"],
        "fixture_hash": manifest["hash"],
        "status": "completed",
    }
    start = time.monotonic()
    if name == "S0":
        days = simulated_days(state, None)
        elapsed = time.monotonic() - start
        return row | {
            "wall_s": elapsed,
            "wall_s_per_agent_day": elapsed / len(days),
            "hard_violations": None,
            "model_requests": 0,
            "peak_rss_bytes": None,
            "routing": None,
        }, days
    directory = root / name
    manifest = run(
        directory,
        fixture_dir=fixture,
        agents=spec["agents"],
        days=spec["days"],
        seed=seed,
        config=_config(name),
    )
    elapsed = time.monotonic() - start
    gate = _read(directory / "validation.json")
    perf = _read(directory / "performance.json")
    row.update(
        status=manifest["status"],
        path=f"seeds/{seed}/{name}",
        config_hash=manifest["config_hash"],
        input_hash=manifest["input_hash"],
        code_fingerprint=manifest["code_fingerprint"],
        synthetic_gate=manifest["quality_gate_hash"],
        hard_violations=len(gate["violations"]),
        quality_failures=len(gate["quality_failures"]),
        wall_s=elapsed,
        wall_s_per_agent_day=elapsed / (spec["agents"] * spec["days"]),
        peak_rss_bytes=perf["peak_rss_bytes"],
        rss_scope=perf["rss_scope"],
        model_requests=perf["model_requests"],
        routing=None,
        grant_claims=None,
        social=None,
    )
    if (directory / "p2.json").exists():
        p2 = _read(directory / "p2.json")
        n = p2["routing_decisions"]
        row["routing"] = {
            "decisions": n,
            "modes": p2["decision_modes"],
            "fallback_rate": p2["decision_modes"].get("fallback", 0) / n if n else None,
        }
    if (directory / "p3.json").exists():
        p3 = _read(directory / "p3.json")
        row["grant_claims"] = p3["subsidy"]["claims"]
        row["learning_updates"] = p3["learning_updates"]
        if (_config(name) or {}).get("social", {}).get("enabled"):
            proposed = p3["proposals"]
            statuses = p3["by_status"]
            row["social"] = {
                k: p3[k]
                for k in ("proposals", "commitments", "attendances", "by_status", "repeat_participants")
            }
            row["social"].update(
                success_per_proposal=statuses.get("completed", 0) / proposed if proposed else None,
                rejection_per_proposal=statuses.get("rejected", 0) / proposed if proposed else None,
                directed_relations=len(p3["relations"]),
                reciprocity_total=sum(r["reciprocity"] for r in p3["relations"].values()),
            )
    return row, simulated_days(state, directory / "episodes.jsonl") if row["status"] == "completed" else []


def _subgroups(per_seed: list[list[dict]], reference: list[dict]) -> dict:
    groups = sorted({d["stratum"] for d in reference} | {d["stratum"] for days in per_seed for d in days})
    cells = {}
    for group in groups:
        sim = [[d for d in days if d["stratum"] == group] for days in per_seed]
        ref = [d for d in reference if d["stratum"] == group]
        n = min((len({d["house"] for d in days}) for days in sim), default=0)
        ref_n = len({d["house"] for d in ref})
        cell: dict = {"sim_min_households_per_seed": n, "reference_households": ref_n}
        if min(n, ref_n) < MIN_HOUSES:
            cell.update(status="not_evaluated", reason="insufficient independent households")
        else:
            cell.update(
                status="evaluated",
                sleep_difference_min=comparisons([d for days in sim for d in days], ref)["sleep"][
                    "difference_mean_min_all_days"
                ],
                sleep_ci95_min=hierarchical_interval(sim, ref),
            )
        cells[group] = cell
    return cells


def _arm_report(runs: list[dict], samples: dict[int, list[dict]], reference: list[dict]) -> dict:
    pooled = [d | {"person": (seed, d["person"])} for seed, days in samples.items() for d in days]
    per_seed = list(samples.values())
    seq, ref_seq = sequence(pooled), sequence(reference)
    a, b = seq["transition_share"], ref_seq["transition_share"]
    return {
        "runs": runs,
        "status": "evaluated",
        "comparisons": comparisons(pooled, reference),
        "sleep_difference_ci95_min": hierarchical_interval(per_seed, reference),
        "group_errors": _subgroups(per_seed, reference),
        "durations": duration_comparison(pooled, reference),
        "sequence": seq
        | {
            "transition_total_variation": sum(abs(a.get(k, 0) - b.get(k, 0)) for k in a.keys() | b.keys()) / 2
            if a and b
            else None
        },
        "regularity": regularity(pooled),
    }


def experiment(matrix: Path, output: Path) -> dict:
    matrix, output = Path(matrix), Path(output)
    spec = _spec(matrix)
    dataset = matrix.parent / spec["dataset"]
    meta = read_metadata(dataset)
    if not (
        meta["synthetic"] is True
        and meta["redistribution_allowed"] is True
        and meta["contains_personal_data"] is False
        and meta["sensitivity"] == "public"
    ):
        raise HBEError(
            "DATA_UNAUTHORIZED",
            "this public matrix accepts only redistributable nonpersonal synthetic diaries",
        )
    params = load_frozen(dataset, matrix.parent / spec["fit"])
    if params["dataset_binding"]["manifest_checksum"] != meta["manifest_checksum"]:
        raise HBEError("DATA_INVALID", "frozen fit and registered matrix dataset differ")
    legacy = _legacy(spec, matrix.parent)
    protocol: dict = {
        "schema_version": 1,
        "matrix": spec,
        "code_fingerprint": code_fingerprint(),
        "runtime": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "system": platform.system(),
            "machine": platform.machine(),
        },
        "parameters_sha256": digest(params),
        "dataset_binding": params["dataset_binding"],
        "primary": "absolute error in mean daily sleep minutes, all complete primary respondent-days",
        "direction": "smaller absolute error",
        "practical_improvement_min": None,
        "noninferiority_margin_min": None,
        "threshold_status": "not_evaluated; no approved external margin or intervention reference",
        "designs": {name: {"mechanism": MECHANISMS[name], "patch": _config(name)} for name in spec["arms"]},
        "interval": "95% percentile bootstrap, 500 draws, fixed seed 20261130; seed/household draws for signed reference errors; paired seed draws for conditional differences",
        "duration_rule": "merge adjacent identical primary activities within local day; exclude boundary-touching or ongoing runs from duration distributions; use all observed minutes for time use",
        "sequence_rule": "weighted joint consecutive activity frequencies; no smoothing; merge same-day adjacent identical activities; do not cross midnight",
        "sleep_prior_mapping": "22:00 bedtime, fitted daily sleep defines wake center clipped to 06:01–06:58:59; linearly rescale the original seeded within-group wake variation into the bounded schedule",
        "suppression_min_households": MIN_HOUSES,
        "draws": DRAWS,
        "seed": 20261130,
    }
    output.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for seed in spec["seeds"]:
        hashes[str(seed)] = _fixtures(output / "seeds" / str(seed), spec, seed, params)
    protocol["frozen_inputs"] = hashes
    atomic_json(output / "evaluation_gate.json", protocol)
    runs: dict[str, list] = {a: [] for a in spec["arms"]}
    samples: dict[str, dict] = {a: {} for a in spec["arms"]}
    for seed in spec["seeds"]:
        root = output / "seeds" / str(seed)
        cache: dict[tuple[str, str], tuple[str, dict, list[dict]]] = {}
        for name in spec["arms"]:
            fixture = root / ("base" if name in ("A0", "S0") else "fitted")
            cache_key = (fixture.name, digest(_config(name)))
            if cache_key in cache:
                source, row, days = cache[cache_key]
                row = row | {"reused_from": source}
            else:
                try:
                    row, days = _run_arm(name, seed, root, fixture, hashes[str(seed)], spec)
                except HBEError as exc:
                    row, days = (
                        {
                            "seed": seed,
                            "status": "failed",
                            "error": str(exc),
                            "base_hash": hashes[str(seed)]["base_hash"],
                        },
                        [],
                    )
                cache[cache_key] = name, row, days
            runs[name].append(row)
            if row["status"] == "completed":
                samples[name][seed] = days
    if read_metadata(dataset)["manifest_checksum"] != meta["manifest_checksum"]:
        raise HBEError("DATA_INVALID", "registered dataset changed after preregistration")
    if code_fingerprint() != protocol["code_fingerprint"] or any(
        row.get("code_fingerprint", protocol["code_fingerprint"]) != protocol["code_fingerprint"]
        for arm in runs.values()
        for row in arm
    ):
        raise HBEError("VERSION_MISMATCH", "implementation changed during matrix execution")
    if any(len(samples[name]) != len(spec["seeds"]) for name in spec["arms"]):
        failed = {
            "schema_version": 1,
            "valid": False,
            "empirical_status": "pending",
            "legacy": legacy,
            "evaluation_gate_hash": digest(protocol),
            "synthetic_reference": meta["synthetic"],
            "test_reference": {
                "status": "not_evaluated",
                "reason": "incomplete frozen matrix; test withheld",
            },
            "arms": {
                name: {"status": "not_evaluated", "runs": results, "reason": "incomplete matrix"}
                for name, results in runs.items()
            },
            "paired_contrasts": {},
        }
        atomic_json(output / "comparison.json", failed)
        return failed
    reference = observed_days(read_split(dataset, "test", expected_manifest=meta["manifest_checksum"]))
    if not reference or len({d["house"] for d in reference}) < MIN_HOUSES:
        raise HBEError("DATA_INVALID", "held-out comparison requires sufficient independent diary households")
    arms = {name: _arm_report(runs[name], samples[name], reference) for name in spec["arms"]}
    target = activity_summary(reference)["sleep"]["mean_min_all_days"]
    contrasts: dict[str, dict] = {}
    for name, parent in PARENTS.items():
        if name not in arms or parent not in arms:
            continue
        key = f"{name}-vs-{parent}"
        if any(arms[a]["status"] != "evaluated" for a in (name, parent)):
            contrasts[key] = {"status": "not_evaluated", "reason": "incomplete matched seeds"}
            continue
        diffs = []
        for seed in spec["seeds"]:
            means = [activity_summary(samples[a][seed])["sleep"]["mean_min_all_days"] for a in (name, parent)]
            diffs.append(abs(means[0] - target) - abs(means[1] - target))
        contrasts[key] = {
            "status": "evaluated",
            "paired_seeds": spec["seeds"],
            "delta_absolute_sleep_error_min": fmean(diffs),
            "differences_min": diffs,
            "paired_seed_ci95_min": paired_interval(diffs),
        }
    result = {
        "schema_version": 1,
        "valid": all(a["status"] == "evaluated" for a in arms.values()),
        "empirical_status": "pending",
        "synthetic_reference": meta["synthetic"],
        "evaluation_gate_hash": digest(protocol),
        "legacy": legacy,
        "arms": arms,
        "paired_contrasts": contrasts,
        "test_reference": {
            "diary_days": len(reference),
            "households": len({d["house"] for d in reference}),
            "quarantined_items_before_split": meta["quarantined_items"],
            "privacy_min_households": MIN_HOUSES,
            "sequence": sequence(reference),
            "regularity": regularity(reference),
        },
        "not_evaluated": {
            "S0_constraints": "analytical schedule has no transaction or capacity ledger; hard violations and process peak are unmeasured",
            "demographic_breakdowns": "only occupational stratum has a matching diary field",
            "null_metrics": "a null rate, mean, distance or interval denotes an empty denominator, a missing reference, or insufficient independent clusters",
            "external_intervention": "no observed treatment and control outcomes",
            "social_reference": "no matched social diary outcomes or relationship reference",
            "llm_increment": "offline decision provider; no actual model request",
            "long_term_effect": "short simulation horizon; daily updates only",
            "secondary_activities": "single primary-activity diary",
            "cost_phases": "whole-run wall time and process-lifetime RSS only",
            "complex_survey_variance": "fixture uses household clusters; no design strata or replicate weights",
            "empirical_gate": "synthetic calibration and reference; external acceptance remains pending",
        },
    }
    atomic_json(output / "comparison.json", result)
    return result
