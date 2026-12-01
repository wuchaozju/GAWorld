"""Freeze a conditional daily sleep prior using only calibration and validation diaries."""

from __future__ import annotations

import json
import math
import random
import time
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from .contracts import HBEError, digest, integer
from .p4_data import read_metadata, read_split
from .p4_withdrawal import managed_output
from .storage import atomic_json

VERSION = "hbe-diary-sleep-v1"
PRIVATE_MIN_CLUSTERS = 10
PRIVATE_STRATA = ("worker", "home", "retired")
TRIAL_LIMIT = 128
BOOTSTRAPS = 400
METRIC = "weighted_respondent_day_sleep_mae_minutes"


def _object(path: Path) -> dict:
    try:
        value = json.loads(path.read_bytes())
    except (OSError, UnicodeError, ValueError) as exc:
        raise HBEError("DATA_INVALID", f"invalid or missing {path.name}") from exc
    if not isinstance(value, dict):
        raise HBEError("DATA_INVALID", f"expected object in {path.name}")
    return value


def _config(path: Path) -> dict:
    cfg = _object(path)
    if cfg.keys() - {"seed", "max_trials", "shrinkage_bounds"}:
        raise HBEError("CONFIG_INVALID", "unsupported sleep search option")
    seed = integer(cfg.get("seed", 21), "search seed", None)
    trials = integer(cfg.get("max_trials", 8), "max_trials", 1)
    bounds = cfg.get("shrinkage_bounds", [0, 8])
    if trials > TRIAL_LIMIT or not isinstance(bounds, list) or len(bounds) != 2:
        raise HBEError("CONFIG_INVALID", "invalid trial budget or bounds")
    if any(type(v) not in (float, int) or not 0 <= v <= 10000 for v in bounds) or bounds[0] > bounds[1]:
        raise HBEError("CONFIG_INVALID", "shrinkage_bounds require 0 <= low <= high <= 10000")
    return {"seed": seed, "max_trials": trials, "shrinkage_bounds": bounds}


def _binding(directory: Path) -> dict:
    meta = read_metadata(directory)
    restricted = (
        not meta["synthetic"]
        or not meta["redistribution_allowed"]
        or meta["contains_personal_data"]
        or meta["sensitivity"] != "public"
    )
    if restricted and "local_derived_outputs" not in meta["allowed_uses"]:
        raise HBEError("DATA_UNAUTHORIZED", "study lacks permission for local derived outputs")
    if meta["kind"] != "diary":
        raise HBEError("DATA_INVALID", "respondent-day sleep fitting requires diary records")
    binding = {
        key: meta[key]
        for key in (
            "manifest_checksum",
            "synthetic",
            "dataset_id",
            "version",
            "source_checksum",
            "registry_checksum",
            "normalization_version",
            "split_id",
        )
    }
    binding["restricted"] = restricted
    binding["split_hashes"] = {
        key: meta["splits"][key]["sha256"] for key in ("calibration", "validation", "test")
    }
    return binding


@dataclass(frozen=True)
class Day:
    household: tuple[str, str]
    stratum: str
    weight: float
    sleep: float


def _days(rows: list[dict]) -> list[Day]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["respondent_id"], row["diary_date"]].append(row)
    days = []
    for key, episodes in groups.items():
        first = episodes[0]
        # The preparer quarantines whole bad days. A sleep-free complete day contributes zero.
        if not math.isclose(math.fsum(e["duration_min"] for e in episodes), 1440, abs_tol=1e-8):
            raise HBEError("DATA_INVALID", "incomplete respondent-day")
        if any(e[k] != first[k] for e in episodes for k in ("weight", "stratum", "household_id")):
            raise HBEError("DATA_INVALID", "inconsistent respondent-day survey design")
        weight = first["weight"]
        if type(weight) not in (int, float) or not math.isfinite(weight) or weight <= 0:
            raise HBEError("DATA_INVALID", "invalid respondent-day survey weight")
        group_id = first.get("group_id")
        hid = first.get("household_id")
        cluster = ("household", hid) if hid else ("respondent", key[0])
        if group_id:
            cluster = ("connected_group", group_id)
        sleep = math.fsum(e["duration_min"] for e in episodes if e["activity_code"] == "sleep")
        days.append(Day(cluster, first["stratum"], weight, sleep))
    if not days:
        raise HBEError("DATA_INVALID", "partition has no complete diary days")
    return days


def _releasable_strata(days: list[Day]) -> set[str]:
    # Fit and publish conditional strata only if every released cell and its
    # residual have adequate independent support. Pool all unsupported labels.
    eligible = set()
    for s in PRIVATE_STRATA:
        own = {d.household for d in days if d.stratum == s}
        other = {d.household for d in days if d.stratum != s}
        if len(own) >= PRIVATE_MIN_CLUSTERS and (not other or len(other) >= PRIVATE_MIN_CLUSTERS):
            eligible.add(s)
    residual = {d.household for d in days if d.stratum not in eligible}
    if 0 < len(residual) < PRIVATE_MIN_CLUSTERS:
        eligible.clear()
    return eligible


def _read_days(dataset: Path, binding: dict, partition: str) -> list[Day]:
    rows = read_split(dataset, partition, expected_manifest=binding["manifest_checksum"])
    days = _days(rows)
    if not binding["restricted"]:
        return days
    if len({d.household for d in days}) < PRIVATE_MIN_CLUSTERS:
        raise HBEError("INSUFFICIENT_CLUSTERS", "private partition is below the release threshold")
    # Validation and test predictions always follow the frozen stratum map.
    allowed = _releasable_strata(days) if partition == "calibration" else set(PRIVATE_STRATA)
    return [d if d.stratum in allowed else replace(d, stratum="pooled") for d in days]


def _save(path: Path, value: object) -> None:
    # The new 0700 study output directory protects the temporary file as well.
    atomic_json(path, value)
    path.chmod(0o600)


def _kind(binding: dict) -> str:
    return "synthetic_pipeline_test" if binding["synthetic"] else "observational_diary_fit"


def _mean(days: list[Day]) -> float:
    factor = max(d.weight for d in days)
    return math.fsum(d.sleep * (d.weight / factor) for d in days) / math.fsum(d.weight / factor for d in days)


def _estimate(days: list[Day], shrinkage: float) -> dict:
    overall = _mean(days)
    strata: dict[str, list[Day]] = defaultdict(list)
    for day in days:
        strata[day.stratum].append(day)
    conditional = {}
    for stratum, group in strata.items():
        # With each household's total survey mass w, Kish effective n = (sum w)^2 / sum w^2.
        scale = max(d.weight for d in group)
        masses: dict[tuple, float] = defaultdict(float)
        for d in group:
            masses[d.household] += d.weight / scale
        n = math.fsum(masses.values()) ** 2 / math.fsum(w * w for w in masses.values())
        conditional[stratum] = (n * _mean(group) + shrinkage * overall) / (n + shrinkage)
    return {"global_mean_min": overall, "by_stratum": conditional, "shrinkage": shrinkage}


def predict(parameters: dict, stratum: str) -> float:
    values = parameters["values"]
    return values["by_stratum"].get(stratum, values["global_mean_min"])


def _loss(days: list[Day], values: dict) -> float:
    scale = max(d.weight for d in days)
    return math.fsum(
        abs(values["by_stratum"].get(d.stratum, values["global_mean_min"]) - d.sleep) * (d.weight / scale)
        for d in days
    ) / math.fsum(d.weight / scale for d in days)


def _gate(seed: int, binding: dict) -> dict:
    return {
        "version": VERSION,
        "purpose": "synthetic engineering comparison"
        if binding["synthetic"]
        else "local observational comparison",
        "release_scope": "protected_local" if binding["restricted"] else "synthetic_public",
        "private_min_clusters": PRIVATE_MIN_CLUSTERS if binding["restricted"] else None,
        "private_strata": list(PRIVATE_STRATA) if binding["restricted"] else None,
        "primary_metric": METRIC,
        "direction": "lower",
        "units": "minutes per complete respondent-day",
        "reference": binding["split_hashes"]["test"],
        "validation_objective": METRIC,
        "baseline": "unconditional calibration-weighted daily mean",
        "contrast": "baseline MAE minus fitted MAE",
        "min_improvement_minutes": 0,
        "noninferiority_margin_minutes": 0,
        "groups": ["stratum"],
        "interval": "household cluster percentile bootstrap",
        "bootstrap_seed": seed,
        "bootstrap_replicates": BOOTSTRAPS,
        "confidence": 0.95,
        "limits": "Descriptive sleep means. Complex-survey variance, population generalization and intervention validity require separate assessment.",
    }


def calibrate(dataset: Path, split: str, search_config: Path, output: Path) -> dict:
    cfg = _config(Path(search_config))
    directory = Path(dataset)
    binding = _binding(directory)
    with managed_output(directory, Path(output), "fit", binding["restricted"]):
        return _calibrate(directory, split, cfg, Path(output), binding)


def _calibrate(directory: Path, split: str, cfg: dict, output: Path, binding: dict) -> dict:
    if split != binding["split_id"]:
        raise HBEError("DATA_INVALID", "requested split differs from registered split")
    gate = _gate(cfg["seed"], binding)
    protocol = {
        "model": VERSION,
        "dataset": binding,
        "config": cfg,
        "evaluation_gate_hash": digest(gate),
        "objective": METRIC,
        "selection": "lowest validation MAE; first trial wins ties",
        "search": "endpoints then uniform seeded draws",
        "fallback": "global calibration mean",
    }
    train = _read_days(directory, binding, "calibration")
    validation = _read_days(directory, binding, "validation")
    out = Path(output)
    out.mkdir(mode=0o700, parents=True, exist_ok=binding["restricted"])
    _save(out / "evaluation_gate.json", gate)
    _save(out / "protocol.json", protocol)
    best = None
    best_values = None
    trials = []
    lo, hi = cfg["shrinkage_bounds"]
    for index in range(cfg["max_trials"]):
        seed = int(digest([cfg["seed"], index, "shrinkage"])[:16], 16)
        k = lo if index == 0 else hi if index == 1 else random.Random(seed).uniform(lo, hi)
        trial = {
            "trial": index,
            "seed": seed,
            "shrinkage": k,
            "dataset_id": binding["dataset_id"],
            "dataset_version": binding["version"],
            "protocol_hash": digest(protocol),
            "status": "failed",
            "reason": None,
            "calibration_mae_min": None,
            "validation_mae_min": None,
        }
        start = time.perf_counter()
        try:
            values = _estimate(train, k)
            if binding["restricted"]:
                values["by_stratum"].pop("pooled", None)
            train_loss = _loss(train, values)
            loss = _loss(validation, values)
            if not all(math.isfinite(x) for x in [train_loss, loss]):
                raise HBEError("NONFINITE_LOSS")
            trial.update(status="completed", calibration_mae_min=train_loss, validation_mae_min=loss)
            if best is None or loss < best["validation_mae_min"]:
                best = trial
                best_values = values
        except (HBEError, ArithmeticError) as exc:
            trial["reason"] = exc.code if isinstance(exc, HBEError) else "NUMERICAL_FAILURE"
        trial["elapsed_s"] = time.perf_counter() - start
        trials.append(trial)
    _save(out / "trials.json", trials)
    report = {
        "valid": best is not None,
        "status": "frozen" if best else "failed",
        "parameter_version": VERSION,
        "protocol_hash": digest(protocol),
        "dataset_binding_hash": digest(binding),
        "trials_hash": digest(trials),
        "evaluation_gate_hash": digest(gate),
        "empirical_status": "pending",
        "evidence_kind": _kind(binding),
        "restricted": binding["restricted"],
        "completed_trials": sum(t["status"] == "completed" for t in trials),
        "failed_trials": sum(t["status"] == "failed" for t in trials),
    }
    if best is not None and best_values is not None:
        params = {
            "parameter_version": VERSION,
            "mechanism_version": "conditional_sleep_mean",
            "values": best_values,
            "units": {"daily_sleep": "minutes", "shrinkage": "equivalent households"},
            "bounds": {"daily_sleep": [0, 1440], "shrinkage": cfg["shrinkage_bounds"]},
            "fit_dataset_ids": [binding["dataset_id"]],
            "dataset_binding": binding,
            "provenance_refs": {
                "calibration": binding["split_hashes"]["calibration"],
                "selection": binding["split_hashes"]["validation"],
            },
            "applicable_population": "registered study respondents",
            "uncertainty": "conditional mean estimate; not an individual sleep-duration distribution",
            "checksum": digest(best_values),
        }
        _save(out / "parameters.json", params)
        report.update(
            best_trial=best["trial"],
            parameter_hash=digest(params),
            best_validation_mae_min=best["validation_mae_min"],
        )
    report["checksum"] = digest(report)
    _save(out / "fit.json", report)
    if not report["valid"]:
        raise HBEError("CALIBRATION_FAILED", "all budgeted trials failed; see trials.json")
    return report


def _read_frozen(dataset_dir: Path, fit_dir: Path) -> tuple[dict, dict]:
    folder = Path(fit_dir)
    binding = _binding(Path(dataset_dir))
    if binding["restricted"] and (
        folder.is_symlink() or folder.resolve() != Path(dataset_dir).resolve() / "private-fit"
    ):
        raise HBEError("DATA_UNAUTHORIZED", "protected fit must be loaded from its registered directory")
    report = _object(folder / "fit.json")
    if report.get("valid") is not True or report.get("status") != "frozen":
        raise HBEError("DATA_INVALID", "completed frozen fit required")
    protocol = _object(folder / "protocol.json")
    params = _object(folder / "parameters.json")
    gate = _object(folder / "evaluation_gate.json")
    try:
        trials = json.loads((folder / "trials.json").read_bytes())
    except (OSError, UnicodeError, ValueError) as exc:
        raise HBEError("DATA_INVALID", "unreadable frozen trials") from exc
    if (
        digest({k: v for k, v in report.items() if k != "checksum"}) != report.get("checksum")
        or digest(binding) != report.get("dataset_binding_hash")
        or params.get("dataset_binding") != binding
        or protocol.get("dataset") != binding
        or protocol.get("model") != VERSION
        or digest(protocol) != report.get("protocol_hash")
        or digest(params) != report.get("parameter_hash")
        or digest(trials) != report.get("trials_hash")
        or digest(gate) != report.get("evaluation_gate_hash")
        or digest(gate) != protocol.get("evaluation_gate_hash")
        or digest(params.get("values")) != params.get("checksum")
    ):
        raise HBEError("DATA_INVALID", "dataset or frozen fit checksum mismatch")
    return params, gate


def load_frozen(dataset_dir: Path, fit_dir: Path) -> dict:
    """Read checked frozen parameters without opening any diary partition."""
    params, _ = _read_frozen(dataset_dir, fit_dir)
    return params


def _metrics(days: list[Day], values: dict, seed: int) -> dict:
    mae = _loss(days, values)
    base = _loss(days, values | {"by_stratum": {}})
    scale = max(d.weight for d in days)
    clusters: dict[tuple, list[float]] = defaultdict(lambda: [0.0, 0.0])
    by_stratum: dict[str, list[Day]] = defaultdict(list)
    for day in days:
        p = values["by_stratum"].get(day.stratum, values["global_mean_min"])
        delta = abs(values["global_mean_min"] - day.sleep) - abs(p - day.sleep)
        w = day.weight / scale
        cluster = clusters[day.household]
        cluster[0] += w * delta
        cluster[1] += w
        by_stratum[day.stratum].append(day)
    ci = None
    if len(clusters) >= 2:
        pairs = [clusters[k] for k in sorted(clusters)]
        rng = random.Random(seed)
        contrasts = []
        for _ in range(BOOTSTRAPS):
            draw = rng.choices(pairs, k=len(pairs))
            denominator = math.fsum(p[1] for p in draw)
            if denominator:
                contrasts.append(math.fsum(p[0] for p in draw) / denominator)
        if contrasts:
            contrasts.sort()
            ci = [
                contrasts[math.floor(0.025 * (len(contrasts) - 1))],
                contrasts[math.ceil(0.975 * (len(contrasts) - 1))],
            ]
    return {
        "respondent_days": len(days),
        "households": len(clusters),
        "diary_weight_sum": math.fsum(d.weight for d in days),
        "fallback_days": sum(d.stratum not in values["by_stratum"] for d in days),
        "mae_minutes": mae,
        "baseline_mae_minutes": base,
        "improvement_minutes": base - mae,
        "paired_improvement_ci95_minutes": ci,
        "interval_unavailable_reason": None if ci else "insufficient distinct household clusters",
        "by_stratum": {
            s: {
                "diary_days": len(g),
                "clusters": len({d.household for d in g}),
                "mae_minutes": _loss(g, values),
            }
            for s, g in sorted(by_stratum.items())
        },
    }


def final_evaluate(dataset: Path, fit: Path, output: Path) -> dict:
    binding = _binding(Path(dataset))
    with managed_output(Path(dataset), Path(output), "holdout", binding["restricted"]):
        return _final_evaluate(Path(dataset), Path(fit), Path(output), binding)


def _final_evaluate(dataset: Path, fit: Path, output: Path, binding: dict) -> dict:
    params, gate = _read_frozen(dataset, fit)
    if params["dataset_binding"] != binding:
        raise HBEError("DATA_INVALID", "registration changed")
    # The test reader is reached only after the fit, gate, version, and dataset binding have matched.
    days = _read_days(dataset, binding, "test")
    metrics = _metrics(days, params["values"], gate["bootstrap_seed"])
    if binding["restricted"]:
        # Exact support, unknown-label counts and weights can expose rare cells.
        for field in ("respondent_days", "households", "diary_weight_sum", "fallback_days"):
            metrics[field] = None
        allowed = _releasable_strata(days)
        metrics["by_stratum"] = {
            s: {"mae_minutes": g["mae_minutes"]} for s, g in metrics["by_stratum"].items() if s in allowed
        }
    bounds = None if binding["restricted"] else metrics["paired_improvement_ci95_minutes"]
    report = {
        "valid": True,
        "status": "evaluated",
        "evidence_kind": _kind(binding),
        "restricted": binding["restricted"],
        "empirical_status": "pending",
        "metric": METRIC,
        "parameter_hash": digest(params),
        "evaluation_gate_hash": digest(gate),
        "metrics": metrics,
        "synthetic_superiority": None if bounds is None else bounds[0] > gate["min_improvement_minutes"],
        "synthetic_noninferiority": None
        if bounds is None
        else bounds[0] >= -gate["noninferiority_margin_minutes"],
    }
    directory = Path(output)
    directory.mkdir(mode=0o700, parents=True, exist_ok=binding["restricted"])
    _save(directory / "heldout.json", report)
    return report
