"""Frozen paired quick/MVP suites; each arm gets an independent process."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .config import resolve
from .contracts import HBEError, digest
from .fixture import build_fixture, paired_base
from .paired import PAIR_DIFFERENCE, paired_report
from .quality import audit_gate
from .quality_gate import PAIRED_METRICS, load_gate
from .runtime import code_fingerprint
from .storage import atomic_json


def run_child(command: list[str], log_path: Path, wall_limit_s: float) -> dict[str, Any]:
    """Bound the real child lifetime and always reap it before returning."""
    started = time.monotonic()
    timed_out = False
    with (
        log_path.open("w", encoding="utf-8") as log,
        subprocess.Popen(
            command,
            cwd=Path(__file__).resolve().parents[2],
            stdout=log,
            stderr=subprocess.STDOUT,
        ) as child,
    ):

        def stop() -> None:
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

        try:
            try:
                code = child.wait(timeout=max(0, wall_limit_s - (time.monotonic() - started)))
            except subprocess.TimeoutExpired:
                timed_out = True
                stop()
                code = child.returncode
        except BaseException:
            stop()
            raise
    return {"returncode": code, "child_wall_s": time.monotonic() - started, "timed_out": timed_out}


def _export(directory: Path, report: dict) -> None:
    atomic_json(directory / "paired_report.json", report)
    fields = ["agent_id", "occupation", "care_obligation", "household_id", "exposure"]
    fields += [f"{arm}_{key}" for arm in ("treatment", "control", "delta") for key in sorted(PAIRED_METRICS)]
    with (directory / "paired_residents.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        for row in report["residents"]:
            flat = {key: row[key] for key in fields[:5]}
            flat.update(
                {
                    f"{arm}_{key}": value
                    for arm in ("treatment", "control", "delta")
                    for key, value in row[arm].items()
                }
            )
            writer.writerow(flat)
    lines = [
        "# HBE 配对交通机制验收",
        "",
        f"本次检查：{'通过' if report['passed'] else '未通过'}；经验有效性：尚未验证。",
        "",
        "两组使用同一人口、种子、参数和门槛，仅处理组关闭指定道路。下表差异为处理组减对照组；它们是合成机制响应，不是现实因果估计。",
        "",
        "| 预先定义的分组 | 人数 | 出行差异（秒） | 票价差异（分） | 工资差异（分） | 新增迟到次数 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in report["exposure_groups"]:
        values = row["total_delta"]
        label = row["group"].replace("|", " / ")
        lines.append(
            f"| {label} | {row['residents']} | {values['travel_s']} | {values['fare_minor']} | {values['wage_minor']} | {values['late_count']} |"
        )
    lines += [
        "",
        "家庭余额单独按户计数，避免把共享账户重复加总。逐人、逐日、干预前/中/后描述和义务缺席见 paired_report.json；逐人 CSV 为 paired_residents.csv。",
        "",
        "## 分组运行与工程预算",
        "",
    ]
    for arm, row in report["arms"].items():
        performance = row["performance"]
        lines.append(
            f"- {arm}：独立子进程墙钟 {row.get('child_wall_s', 0):.2f} 秒；运行内部计时 {performance['elapsed_s']:.2f} 秒；RSS 峰值 {performance['peak_rss_bytes']} 字节；模型请求 {performance['model_requests']}。"
        )
    lines += [
        "",
        "Python socket 操作在独立子进程内被阻断并计数；此记录不是操作系统网络字节监测。",
        "",
        "手工正例和四类负例的检查结果见 gate_audit.json。完整 P1 的验收还需结合合同测试、独立重复运行、重放与故障恢复证据，不能仅凭本报告宣告全部通过。",
        "",
    ]
    (directory / "report.md").write_text("\n".join(lines), encoding="utf-8")


def run_benchmark(output: str | Path, *, suite: str = "quick", seed: int = 20261115) -> dict[str, Any]:
    if suite not in {"quick", "mvp"}:
        raise HBEError("CONFIG_INVALID", "unknown benchmark suite")
    config = resolve(
        {
            "simulation": {
                "agents": 10 if suite == "quick" else 100,
                "days": 2 if suite == "quick" else 30,
                "seed": seed,
            }
        }
    )
    gate = load_gate()
    audit = audit_gate(gate)
    directory = Path(output).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    inputs = {
        arm: build_fixture(
            config["simulation"]["agents"], config["simulation"]["days"], seed, disruption=arm == "treatment"
        )
        for arm in ("treatment", "control")
    }
    matrix: dict[str, Any] = {
        "schema_version": 1,
        "suite": suite,
        "status": "running",
        "config_hash": digest(config),
        "code_fingerprint": code_fingerprint(),
        "quality_gate_hash": digest(gate),
        "paired_base_hash": digest(paired_base(inputs["treatment"])),
        "input_hashes": {arm: digest(state) for arm, state in inputs.items()},
        "allowed_pair_difference": PAIR_DIFFERENCE,
        "limits": {
            "per_arm_wall_s": 60 if suite == "quick" else 600,
            "per_arm_peak_rss_bytes": 2 * 1024**3,
            "model_requests": 0,
            "socket_attempts": 0,
        },
        "arms": {},
        "empirical_status": "pending",
    }
    atomic_json(directory / "benchmark_manifest.json", matrix)
    atomic_json(directory / "config.resolved.json", config)
    atomic_json(directory / "synthetic_quality_gate.json", gate)
    atomic_json(directory / "gate_audit.json", audit)
    if not audit["passed"]:
        matrix.update(status="failed", failure_code="QUALITY_GATE_AUDIT_FAILED")
        atomic_json(directory / "benchmark_manifest.json", matrix)
        return {"valid": False, "status": "failed", "manifest": str(directory / "benchmark_manifest.json")}
    try:
        for arm in ("treatment", "control"):
            matrix["active_arm"] = arm
            atomic_json(directory / "benchmark_manifest.json", matrix)
            command = [
                sys.executable,
                "-m",
                "gaworld.human_behavior.benchmark_worker",
                str(directory / f"{arm}-network.json"),
                "--config",
                str(directory / "config.resolved.json"),
                "--output",
                str(directory / arm),
            ]
            for field in ("agents", "days", "seed"):
                command += [f"--{field}", str(config["simulation"][field])]
            if arm == "control":
                command.append("--control")
            measured = run_child(command, directory / f"{arm}.log", matrix["limits"]["per_arm_wall_s"])
            matrix["arms"][arm] = measured
            atomic_json(directory / "benchmark_manifest.json", matrix)
            if measured["timed_out"]:
                raise HBEError("TIME_BUDGET_EXCEEDED", f"{arm} exceeded the frozen wall-clock budget")
            manifest = json.loads((directory / arm / "manifest.json").read_text())
            for field, expected in (
                ("code_fingerprint", matrix["code_fingerprint"]),
                ("input_hash", matrix["input_hashes"][arm]),
                ("config_hash", matrix["config_hash"]),
                ("quality_gate_hash", matrix["quality_gate_hash"]),
            ):
                if manifest.get(field) != expected:
                    raise HBEError("VERSION_MISMATCH", f"benchmark child {arm}: {field} changed")
        report = paired_report(directory / "treatment", directory / "control")
        report["engineering_failures"] = []
        report["limits"] = matrix["limits"]
        for arm, measured in matrix["arms"].items():
            row = report["arms"][arm]
            row.update(measured)
            row["network"] = json.loads((directory / f"{arm}-network.json").read_text())
            performance = row["performance"]
            if (
                measured["returncode"] != 0
                or measured["child_wall_s"] > matrix["limits"]["per_arm_wall_s"]
                or performance["peak_rss_bytes"] > matrix["limits"]["per_arm_peak_rss_bytes"]
                or performance["model_requests"] != 0
                or row["network"]["socket_attempts"] != 0
                or row["network"].get("model_attempts") != 0
            ):
                report["engineering_failures"].append({"code": "ENGINEERING_BUDGET", "arm": arm})
        report["passed"] = report["passed"] and not report["engineering_failures"]
        _export(directory, report)
        matrix.update(status="completed" if report["passed"] else "failed", active_arm=None)
        atomic_json(directory / "benchmark_manifest.json", matrix)
        return {
            "valid": report["passed"],
            "status": matrix["status"],
            "report": str(directory / "report.md"),
            "data": str(directory / "paired_report.json"),
            "empirical_status": "pending",
        }
    except BaseException as exc:
        matrix.update(
            status="interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
            failure_code=getattr(exc, "code", type(exc).__name__),
        )
        atomic_json(directory / "benchmark_manifest.json", matrix)
        if getattr(exc, "code", "") == "TIME_BUDGET_EXCEEDED":
            return {
                "valid": False,
                "status": "failed",
                "failure_code": "TIME_BUDGET_EXCEEDED",
                "manifest": str(directory / "benchmark_manifest.json"),
                "empirical_status": "pending",
            }
        raise
