"""HBE commands implemented at this stage; unsupported work is never a success."""

import argparse
import json
import sqlite3
from pathlib import Path

from .commands import run_suite
from .comparison import compare as compare_runs
from .config import resolve
from .contracts import HBEError, canonical, digest
from .evaluation import evaluate
from .inputs import build_files, load_config
from .quality import audit_gate
from .quality_gate import frozen_gate, load_gate
from .runtime import atomic_json, resume, run
from .storage import Store, replay


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GAWorld HBE — synthetic mechanism runs")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("run")
    start.add_argument("--agents", type=int, default=None)
    start.add_argument("--days", type=int, default=None)
    start.add_argument("--seed", type=int, default=None)
    start.add_argument("--provider", choices=["none", "ollama", "existing"])
    start.add_argument("--output", required=True)
    start.add_argument("--config")
    start.add_argument("--fixture-dir")
    start.add_argument("--control", action="store_true")
    start.add_argument("--fault-after", type=int, default=0, help=argparse.SUPPRESS)
    for name in ("resume", "replay", "reexecute", "validate", "evaluate"):
        command = commands.add_parser(name)
        command.add_argument("--run", required=True)
        if name in ("resume", "replay", "reexecute"):
            command.add_argument("--output", required=True)
    doctor = commands.add_parser("doctor")
    doctor.add_argument("--config")
    doctor.add_argument("--provider", choices=["none", "ollama", "existing"])
    doctor.add_argument("--probe-model", action="store_true")
    doctor.add_argument("--output")
    candidate_eval = commands.add_parser("evaluate-candidates")
    candidate_eval.add_argument("--output", required=True)
    model_compare = commands.add_parser("compare-model")
    model_compare.add_argument("--heuristic-run", required=True)
    model_compare.add_argument("--model-run", required=True)
    model_compare.add_argument("--output", required=True)
    compare = commands.add_parser("compare")
    compare.add_argument("--left", required=True)
    compare.add_argument("--right", required=True)
    compare.add_argument("--mode", choices=["exact", "metrics", "declared"], default="exact")
    compare.add_argument("--declaration")
    bench = commands.add_parser("bench")
    bench.add_argument("--suite", choices=["quick", "mvp", "scale"], default="quick")
    bench.add_argument("--config", help="scale configuration")
    bench.add_argument("--seed", type=int, default=20261115)
    bench.add_argument("--output", required=True)
    fixtures = commands.add_parser("fixtures")
    fixture_commands = fixtures.add_subparsers(dest="fixture_command", required=True)
    for name in ("build", "import"):
        command = fixture_commands.add_parser(name)
        command.add_argument("--scenario", default="commute_disruption")
        command.add_argument("--agents", type=int, default=100)
        command.add_argument("--days", type=int, default=30)
        command.add_argument("--seed", type=int, default=20261115)
        command.add_argument("--out", required=True)
        command.add_argument("--csv", required=name == "import")
    diary = fixture_commands.add_parser("diary")
    diary.add_argument("--out", required=True, type=Path)
    diary.add_argument("--seed", type=int, default=21)
    dataset = commands.add_parser("dataset")
    data_commands = dataset.add_subparsers(dest="dataset_command", required=True)
    preparation = data_commands.add_parser("prepare")
    withdrawal = data_commands.add_parser("withdraw")
    withdrawal.add_argument("--dataset", type=Path, required=True)
    withdrawal.add_argument("--source-checksum", required=True)
    preparation.add_argument("--registry", type=Path, required=True)
    preparation.add_argument("--source", type=Path, required=True)
    preparation.add_argument("--output", type=Path, required=True)
    preparation.add_argument("--seed", type=int, default=21)
    calibration = commands.add_parser("calibrate")
    calibration.add_argument("--dataset", type=Path, required=True)
    calibration.add_argument("--split", required=True)
    calibration.add_argument("--search-config", type=Path, required=True)
    calibration.add_argument("--output", type=Path, required=True)
    holdout = commands.add_parser("holdout")
    holdout.add_argument("--dataset", type=Path, required=True)
    holdout.add_argument("--fit", type=Path, required=True)
    holdout.add_argument("--output", type=Path, required=True)
    experiment = commands.add_parser("experiment")
    design = experiment.add_mutually_exclusive_group(required=True)
    design.add_argument("--matrix", type=Path)
    design.add_argument(
        "--scenario",
        choices=["household_subsidy", "community_participation", "subsidy_delivery", "community_norms"],
    )
    experiment.add_argument("--agents", type=int)
    experiment.add_argument("--days", type=int)
    experiment.add_argument("--seed", type=int)
    experiment.add_argument("--output", required=True)
    test = commands.add_parser("test")
    test.add_argument(
        "--suite",
        choices=["contract", "unit", "integration", "fault", "legacy", "mvp", "ollama"],
        required=True,
    )
    test.add_argument("--output")
    test.add_argument("--model", help="explicit local model tag for the Ollama suite")
    benchmark = commands.add_parser("benchmark")
    benchmark.add_argument("--profile", choices=["quick", "mvp", "scale"], required=True)
    benchmark.add_argument("--config", help="scale configuration")
    benchmark.add_argument("--seed", type=int, default=20261115)
    benchmark.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            patch = load_config(args.config)
            if args.provider is not None:
                patch.setdefault("llm", {})["provider"] = args.provider
                if args.provider != "none":
                    patch.setdefault("decision", {})["enabled"] = True
            config = resolve(patch)
            gate = load_gate()
            audit = audit_gate(gate)
            from . import p3

            result = {
                "valid": audit["passed"],
                "quality_gate_hash": digest(gate),
                "quality_gate_audit": audit,
                "status": "ready" if audit["passed"] else "failed",
                "implementation_status": "p3"
                if p3.enabled(config)
                else "p2"
                if config["needs"]["enabled"] or config["decision"]["enabled"]
                else "p1",
                "acceptance_status": "not_checked_by_doctor",
                "provider": config["llm"]["provider"],
                "supported": [
                    "offline synthetic run",
                    "validate",
                    "replay",
                    "resume",
                    "compare",
                    "authorized dataset preparation",
                    "local diary calibration",
                    "heldout evaluation",
                    "benchmark matrix",
                    "console HBE results and downloads",
                ],
                "not_implemented": [
                    "empirically calibrated learning",
                    "external intervention validation",
                ],
                "empirical_status": "pending",
                "config": config,
            }
            if args.probe_model:
                from .model_cli import probe

                result["model_probe"] = probe(config, args.output)
                result["valid"] = result["valid"] and result["model_probe"]["valid"]
                result["status"] = result["model_probe"]["status"]
        elif args.command == "dataset" and args.dataset_command == "withdraw":
            from .p4_withdrawal import withdraw

            result = withdraw(args.dataset, args.source_checksum)
        elif args.command == "dataset":
            from .p4_data import prepare

            result = prepare(args.registry, args.source, args.output, seed=args.seed)
        elif args.command == "calibrate":
            from .p4_calibration import calibrate

            result = calibrate(args.dataset, args.split, args.search_config, args.output)
        elif args.command == "holdout":
            from .p4_calibration import final_evaluate

            result = final_evaluate(args.dataset, args.fit, args.output)
        elif args.command == "experiment" and args.matrix is not None:
            if any(value is not None for value in (args.agents, args.days, args.seed)):
                raise HBEError("CONFIG_INVALID", "population, horizon and seeds are frozen in the matrix")
            from .p4_matrix import experiment as run_matrix

            result = run_matrix(args.matrix, Path(args.output))
        elif args.command == "experiment":
            from .p3_experiments import experiment as run_experiment

            result = run_experiment(
                Path(args.output),
                args.scenario,
                6 if args.agents is None else args.agents,
                3 if args.days is None else args.days,
                21 if args.seed is None else args.seed,
            )
        elif args.command == "fixtures" and args.fixture_command == "diary":
            from .p4_fixture import build

            result = build(args.out, args.seed)
        elif args.command == "fixtures":
            result = build_files(
                args.out,
                agents=args.agents,
                days=args.days,
                seed=args.seed,
                scenario=args.scenario,
                csv_path=args.csv,
            )
        elif args.command == "evaluate-candidates":
            from .model_evaluation import offline

            result = offline(args.output)
        elif args.command == "compare-model":
            from .model_evaluation import paired

            result = paired(args.heuristic_run, args.model_run)
            directory = Path(args.output)
            directory.mkdir(parents=True, exist_ok=False)
            atomic_json(directory / "comparison.json", result)
        elif args.command == "test":
            result = run_suite(args.suite, args.output, model=args.model)
        elif args.command in {"bench", "benchmark"}:
            from .benchmark import run_benchmark

            suite = args.suite if args.command == "bench" else args.profile
            if suite == "scale":
                from .scale import run_scale

                result = run_scale(args.output, seed=args.seed, config_path=args.config)
            elif args.config:
                raise HBEError("CONFIG_INVALID", "--config is supported only for the scale profile")
            else:
                result = run_benchmark(args.output, suite=suite, seed=args.seed)
        elif args.command == "compare":
            if args.mode == "declared":
                from .comparison import compare_declared

                if not args.declaration:
                    raise HBEError("CONFIG_INVALID", "declared comparison needs --declaration")
                result = compare_declared(
                    args.left, args.right, load_config(args.declaration, environment=False)
                )
            else:
                result = compare_runs(args.left, args.right, args.mode)
        elif args.command == "run":
            patch = load_config(args.config)
            if args.provider is not None:
                patch.setdefault("llm", {})["provider"] = args.provider
                if args.provider != "none":
                    patch.setdefault("decision", {})["enabled"] = True
            result = run(
                args.output,
                agents=args.agents,
                days=args.days,
                seed=args.seed,
                disruption=not args.control,
                fault_after=args.fault_after,
                config=patch,
                fixture_dir=args.fixture_dir,
            )
        elif args.command == "resume":
            result = resume(args.run, args.output)
        elif args.command == "reexecute":
            from .p2 import reexecute

            result = reexecute(args.run, args.output)
        else:
            gate = frozen_gate(Path(args.run))
            with Store(Path(args.run) / "state.sqlite") as store:
                if args.command == "replay":
                    from .comparison import manifest_for_comparison
                    from .exports import atomic_output

                    manifest = manifest_for_comparison(Path(args.run))
                    if manifest["run_id"] != store.run_id:
                        raise HBEError("IDENTITY_MISMATCH", "replay database identity")
                    store.db.execute("BEGIN")  # one read snapshot, even if another process is writing
                    state = replay(store.events())
                    target = Path(args.output)
                    target.mkdir(parents=True, exist_ok=False)
                    atomic_json(target / "state_final.json", state)
                    for name in (
                        "config.resolved.json",
                        "config.resolved.yaml",
                        "fixture.json",
                        "input_manifest.json",
                        "synthetic_quality_gate.json",
                        "capabilities.json",
                        "dependencies.json",
                    ):
                        (target / name).write_bytes((Path(args.run) / name).read_bytes())
                    with atomic_output(target / "events.jsonl") as output:
                        for event in store.events():
                            output.write(canonical(event) + "\n")
                    atomic_json(
                        target / "validation.json",
                        {
                            "valid": True,
                            "scope": "committed-event-replay",
                            "commit_index": store.head()["commit_index"],
                            "state_hash": store.head()["after_state_hash"],
                        },
                    )
                    manifest.update(
                        status="replayed",
                        materialization="read_only_event_replay",
                        source=str(Path(args.run).resolve()),
                    )
                    manifest["artifacts"] = {
                        name.stem: name.name for name in target.iterdir() if name.is_file()
                    }
                    atomic_json(target / "manifest.json", manifest)
                    result = {"status": "replayed"}
                else:
                    if store.get("meta:quality_gate")["hash"] != digest(gate):
                        raise HBEError("CONFIG_INVALID", "database quality gate differs from snapshot")
                    result = evaluate(store)
        if result.get("restricted") and args.command in {"calibrate", "holdout"}:
            result = {key: result[key] for key in ("valid", "status", "restricted", "empirical_status")}
        print(canonical(result))
        return (
            0
            if result.get("valid", True)
            and result.get("quality_passed", True)
            and result.get("status") != "failed"
            else 5
        )
    except HBEError as exc:
        print(canonical({"error": exc.code, "detail": str(exc)}))
        if exc.code in {"DATA_UNAVAILABLE", "DEPENDENCY_UNAVAILABLE"}:
            return 3
        return 2 if exc.code in {"CONFIG_INVALID", "SCHEMA_UNSUPPORTED", "UNSUPPORTED_FEATURE"} else 4
    except (OSError, sqlite3.Error, json.JSONDecodeError) as exc:
        print(canonical({"error": "STORAGE_OR_INPUT_ERROR", "detail": str(exc)}))
        return 4
    except KeyboardInterrupt:
        return 130
