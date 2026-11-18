"""Run an exported experiment package with no GAWorld server in sight.

A package is a frozen protocol, a frozen population and a matrix of
(provider x city x repeat x seed). The dashboard runs it over HTTP; this
runs it in this process, so the package works on a machine that has GAWorld
installed and no server running.

The engine is still forked per world — two worlds in one interpreter would
share the module-level config — so what this module provides is the
*driver*: it resolves the workspace, rebuilds the config, freezes nothing
(the package is already frozen), runs one cell at a time and writes the
results down.

The results come with a critique and a paper, because a number nobody
questioned is not a result yet: the code's own checks decide what is wrong
with the run, and the reviewer model — optional, and off by default — may
only annotate them.

Nothing here talks to a server, and nothing here writes into a city bundle.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from gaworld.core.comparability import CURRENT_EPOCH
from gaworld.research import batch_compare, batches
from gaworld.research.batch_plan import _batch_evaluation, cell_config, cell_protocol
from gaworld.research.execution import execute_study
from gaworld.research.protocol import Protocol

__all__ = ["check_package", "load_package", "main", "run_package"]

#: The package format this build understands. Version 1 packages drove a
#: local dashboard over HTTP; version 2 runs in-process.
SCHEMA = 2


def load_package(directory: Path) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Read a package and prove it is the one it claims to be.

    Returns ``(manifest, assets)`` where *assets* maps a file name to its
    bytes. Every check that fails raises ``ValueError`` with a message that
    says what to do about it.
    """
    directory = Path(directory)
    manifest_path = directory / "experiment.json"
    if not manifest_path.is_file():
        raise ValueError(f"没有找到实验包：{manifest_path}")
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("实验包 manifest 必须是对象")
    if manifest.get("schema") != SCHEMA:
        raise ValueError(
            f"实验包格式为 schema {manifest.get('schema')}，本机只支持 schema {SCHEMA}；请重新导出"
        )
    if manifest.get("epoch") != CURRENT_EPOCH:
        raise ValueError("实验包的代码可比性版本与本机不一致，请使用对应版本的 GAWorld")
    integrity = manifest.pop("integrity", None)
    if integrity != batches.digest(manifest):
        raise ValueError("实验包 manifest 校验失败")
    assets: dict[str, bytes] = {}
    for entry in (manifest.get("inputs") or {}).values():
        for asset in (entry.get("assets") or {}).values():
            name = asset.get("name") or ""
            path = (directory / name).resolve()
            if not path.is_relative_to(directory.resolve()):
                raise ValueError(f"实验包输入越界：{name}")
            if not path.is_file():
                raise ValueError(f"实验包缺少输入文件：{name}")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != asset.get("sha256"):
                raise ValueError(f"实验包输入被修改：{name}")
            assets[name] = data
    return manifest, assets


def _write_inputs(directory: Path, manifest: dict[str, Any], assets: dict[str, bytes]) -> None:
    """Put the frozen inputs where the engine will look for them."""
    for index, entry in enumerate((manifest.get("inputs") or {}).values()):
        for key, asset in (entry.get("assets") or {}).items():
            name = asset.get("name") or ""
            suffix = Path(name).suffix
            target = directory / "inputs" / str(index) / (key.replace(".", "-") + suffix)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(assets[name])
            asset["path"] = str(target)


def _record_from(manifest: dict[str, Any]) -> dict[str, Any]:
    """The batch record the dashboard would hold, rebuilt from the manifest.

    The package carries the matrix, not the cells: the cells are derived
    from the matrix the same way the dashboard derives them, so a package
    and the batch it came from run the very same tasks.
    """
    record = batches.new(manifest["protocol"], manifest["matrix"])
    record.update(
        epoch=manifest["epoch"],
        models=manifest["models"],
        model_fingerprints=manifest["model_fingerprints"],
        sample_size=manifest.get("sample_size", 0),
        imported=True,
    )
    record["inputs"] = copy.deepcopy(manifest.get("inputs") or {})
    return record


def _cell_result(
    record: dict[str, Any],
    cell: dict[str, Any],
    protocol: Protocol,
    evaluation: dict[str, Any],
    runs: list[dict[str, Any]],
    config: dict[str, Any],
) -> dict[str, Any]:
    """The cell's result in the shape the comparison reads.

    The dashboard writes this through ``batch_execution.capture``; a
    standalone run has no study record to capture from, so the same fields
    are assembled here from the run that just happened. The evaluation
    itself is kept whole — these fields only say *which* run produced it.
    """
    entry = record["inputs"][cell["city"]]
    provider = cell["provider"]
    model = ((config.get("llm") or {}).get("providers") or {}).get(provider) or {}
    comparability = evaluation.get("comparability") or {}
    stamped = {value for value in (comparability.get("epochs") or {}).values() if value is not None}
    worlds = {condition["id"] for condition in protocol.conditions}
    complete = bool(runs) and all(
        run.get("status") == "done"
        and set(run.get("world_status") or {}) == worlds
        and all(value == "done" for value in (run.get("world_status") or {}).values())
        for run in runs
    )
    return {
        **evaluation,
        "protocol_hash": record["protocol_hash"],
        "provider": provider,
        "model": model.get("model") or "",
        "mode": protocol.mode,
        "epoch": next(iter(stamped)) if len(stamped) == 1 else CURRENT_EPOCH,
        "sample_hash": entry.get("sample_hash"),
        "model_config_hash": (record.get("model_fingerprints") or {}).get(provider),
        "valid": complete and not comparability.get("mixed") and not comparability.get("mixed_runtime"),
        "telemetry": evaluation.get("telemetry") or {},
    }


# ---------------------------------------------------------------------------
# The critique and the manuscript
#
# A package ships its results with a critique and a paper: the code's own
# checks say what is wrong with the run, and the reviewer model may only
# annotate those checks — the verdict is the code's. The reviewer model is
# optional: a package may run on a machine where no model is configured at
# all, so the audit and the manuscript are written either way.
# ---------------------------------------------------------------------------


def _critic_provider(record: dict[str, Any], base_config: dict[str, Any]) -> str:
    """The reviewer model for this package: the configured one, else the package's first model."""
    limits = base_config.get("research_workbench") or {}
    configured = str(limits.get("audit_provider") or "")
    if configured:
        return configured
    providers = (record.get("matrix") or {}).get("providers") or []
    return str(providers[0]) if providers else ""


def _reviewer_llm(provider: str, max_tokens: int) -> Any:
    """One reviewer model call, bounded like the dashboard's research calls."""
    from gaworld.llm.call_scope import bounded_call, limit
    from gaworld.llm.providers import call_llm

    def call(prompt: str) -> str:
        with limit(300):
            return bounded_call(
                lambda: call_llm(prompt, task="research", provider=provider, max_tokens=max_tokens)
            )

    return call


def _critique(context: Any, checks: dict[str, Any], provider: str) -> dict[str, Any]:
    """The reviewer model's objections, when a reviewer model was asked for.

    The audit does not depend on it: the code's own checks are the audit's
    spine, and the reviewer model only annotates them. A model that fails
    leaves the audit whole and says so — the same contract the HTTP layer
    has, so one run and one batch are judged the same way.
    """
    from gaworld.research import audit

    if not provider:
        return {
            "objections": [],
            "not_checked": [],
            "audit_degraded": False,
            "warnings": ["本次只做了代码检查，没有审稿人模型的补充质疑。"],
        }
    return audit.critique(context, checks, _reviewer_llm(provider, audit.MAX_TOKENS))


def _manuscript_audit(audit_result: dict[str, Any]) -> dict[str, Any]:
    """The critique as the manuscript reads it. One view, two readers."""
    from gaworld.research import manuscript

    return manuscript.checks_view(audit_result)


def _write_audit_and_manuscript(
    record: dict[str, Any],
    comparison: dict[str, Any],
    output: Path,
    *,
    base_config: dict[str, Any] | None = None,
    reviewer: bool = False,
) -> dict[str, Any]:
    """The critique and the paper that ship with the package's results.

    The batch's own runs are judged the way a study's are: the code's checks
    first, the reviewer model annotating them when one was asked for, and
    the verdict the code's. *reviewer* is off by default — a package runs on
    a machine with no model configured — so both documents are written from
    the code's checks alone when it is off.
    """
    from gaworld.research import audit, manuscript

    context = audit.Context(
        scope="batch",
        protocol=record["protocol"],
        evaluation=_batch_evaluation(record),
        comparison=comparison,
        batch=record,
        interpretation={},
        base_config=base_config,
    )
    checks = audit.run_checks(context)
    provider = _critic_provider(record, base_config) if reviewer and base_config else ""
    critique_result = _critique(context, checks, provider)
    verdict, counts = audit.verdict_for(checks, critique_result, evaluation=context.evaluation)
    audit_result = {
        "batch_id": record["id"],
        "checks": checks,
        **critique_result,
        "verdict": verdict,
        "severity_counts": counts,
        "critic_provider": provider,
        "markdown": audit.markdown(checks, critique_result, verdict=verdict, counts=counts),
    }
    (output / "audit.json").write_text(
        json.dumps(audit_result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output / "audit.md").write_text(str(audit_result["markdown"]), encoding="utf-8")

    evaluation = context.evaluation
    slots = manuscript.build_slots(record["protocol"], evaluation, comparison, audit_result)
    prose = (
        manuscript.write_prose(
            record["protocol"],
            evaluation,
            slots,
            _reviewer_llm(provider, manuscript.MAX_TOKENS),
        )
        if provider
        else {}
    )
    paper = manuscript.build(
        record["protocol"],
        evaluation,
        comparison,
        _manuscript_audit(audit_result),
        prose=prose,
    )
    (output / "manuscript.md").write_text(str(paper["markdown"]), encoding="utf-8")
    (output / "manuscript.json").write_text(
        json.dumps(
            {
                "sections": paper["sections"],
                "verdict": paper["verdict"],
                "warnings": paper["warnings"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return audit_result


def run_package(
    directory: Path,
    *,
    output: Path,
    repo_root: str,
    base_config: dict[str, Any] | None = None,
    only: list[str] | None = None,
    report: Any = None,
    reviewer: bool = False,
) -> dict[str, Any]:
    """Run every cell of the package and write the results down.

    *base_config* is the machine's config; without one it is rebuilt from
    the workspace. *only* restricts the run to the named cell ids.
    *reviewer* asks the reviewer model to annotate the code's checks; it is
    off by default, so a package runs where no model is configured at all.
    """
    from gaworld.research.backends import default_seed_runner, slim_runs

    directory = Path(directory)
    manifest, assets = load_package(directory)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    _write_inputs(output, manifest, assets)
    record = _record_from(manifest)
    if base_config is None:
        from gaworld.apps.world_paths import effective_config

        base_config = effective_config(root=repo_root)
    cells = [cell for cell in record["cells"] if only is None or cell["id"] in only]
    for cell in cells:
        cell["status"] = "pending"
    stop = threading.Event()
    for cell in cells:
        if stop.is_set():
            cell["status"] = "cancelled"
            continue
        try:
            config = cell_config(record, cell, base_config=base_config)
            protocol = cell_protocol(record, cell)
            active: dict[str, Any] = {
                "actual_provider": cell["provider"],
                "ledger": "",
                "frozen_batch": True,
                "base_config": config,
                "stop": stop,
                "pause": threading.Event(),
            }
            seed_runner = default_seed_runner(
                repo_root=repo_root,
                base_config=config,
                experiment_prefix=f"package_{cell['id']}",
                active=active,
            )
            result = execute_study(
                protocol,
                seed_runner=seed_runner,
                active=active,
                report=report,
                name=record["title"],
            )
            cell["status"] = "done"
            cell["result"] = _cell_result(
                record, cell, protocol, result["evaluation"], result["runs"], config
            )
            cell["runs"] = slim_runs(result["runs"])
            (output / f"{cell['id']}.json").write_text(
                json.dumps(cell["result"], ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as exc:  # one failed cell must not lose the others
            cell["status"] = "failed"
            cell["error"] = str(exc)
    record["status"] = (
        "done"
        if all(cell["status"] == "done" for cell in record["cells"])
        else "partial"
        if any(cell["status"] == "done" for cell in record["cells"])
        else "failed"
    )
    comparison = batch_compare.compare(record)
    (output / "batch.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "report.md").write_text(batch_compare.markdown(record, comparison), encoding="utf-8")
    _write_audit_and_manuscript(record, comparison, output, base_config=base_config, reviewer=reviewer)
    return record


def check_package(directory: Path, *, repo_root: str, base_config: dict[str, Any] | None = None) -> int:
    """Everything the run would refuse, without calling a model.

    This is the check a researcher runs on a new machine *before* paying for
    a single token: the package is intact, the models are configured, the
    population is present and the budget is known.

    *base_config* is the machine's config; without one it is rebuilt from
    the workspace.
    """
    from gaworld.research import batch_plan

    directory = Path(directory)
    manifest, assets = load_package(directory)
    if base_config is None:
        from gaworld.apps.world_paths import effective_config

        base_config = effective_config(root=repo_root)
    # The frozen inputs have to exist on disk before the cells are built: the
    # config they produce points at the extracted copies, and a missing file
    # is exactly what this check is supposed to find.
    with tempfile.TemporaryDirectory(prefix="gaworld-package-check-") as scratch:
        _write_inputs(Path(scratch), manifest, assets)
        record = _record_from(manifest)
        result = batch_plan.preflight(record, base_config=base_config, repo_root=repo_root)
    for error in result["errors"]:
        print(f"✗ {error}", file=sys.stderr)
    for warning in result["warnings"]:
        print(f"! {warning}", file=sys.stderr)
    print(
        f"{result['tasks']} 个任务 · {result['worlds']} 个世界 · 预计 {result['estimated_calls']:,} 次模型调用"
    )
    if not result["ok"]:
        return 2
    print("检查通过。去掉 --check-only 即可运行。")
    return 0


def main(argv: list[str] | None = None) -> int:
    """The package's own entry point: ``run_experiment.py`` calls this."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", help="实验包目录（含 experiment.json）")
    parser.add_argument("--output", type=Path, default=Path("results"))
    parser.add_argument("--workspace", help="含 generative_city_sim.py 的工作区")
    parser.add_argument("--only", nargs="*", help="只跑这些格子 id")
    parser.add_argument(
        "--reviewer",
        action="store_true",
        help="让审稿人模型在代码检查之上补充质疑（需要本机已配置模型）",
    )
    parser.add_argument("--check-only", action="store_true", help="只检查，不调用任何模型")
    args = parser.parse_args(argv)
    from gaworld.launcher import resolve_workspace

    try:
        workspace = Path(args.workspace).resolve() if args.workspace else resolve_workspace()
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.check_only:
        return check_package(Path(args.package), repo_root=str(workspace))
    record = run_package(
        Path(args.package),
        output=args.output,
        repo_root=str(workspace),
        only=args.only,
        reviewer=args.reviewer,
    )
    print(record["status"])
    return 0 if record["status"] == "done" else 2


if __name__ == "__main__":
    raise SystemExit(main())
