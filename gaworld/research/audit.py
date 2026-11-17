"""Question the result — and let the code question the questions.

Two layers. The first is deterministic: fourteen checks that read what a
study already produced and say what is wrong with it, each with a severity
the *code* assigns. The second is a model that may only annotate those
checks — every objection has to point at a check or at a number, and the
code audits the objections the way it audits everything else: an objection
that contradicts a number the code computed is dropped, an objection that
cannot be resolved is kept but does not count, and a severity the model
claims above what the code allows is capped.

The verdict is the code's, not the model's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

__all__ = ["Context", "run_checks"]

#: Severity, worst first. A model may not exceed the cap the code sets.
SEVERITIES = ("fatal", "major", "minor")
#: Status of one check. ``detected`` means the problem is there.
STATUSES = ("detected", "stable", "insufficient", "not_applicable")

#: Below this many valid repeats, an interval means nothing.
MIN_REPEATS = 5
#: Below this direction agreement, the sign is not established.
MIN_DIRECTION_RATE = 0.8
#: Above this model-request failure rate, the result may be the failure's.
MAX_REQUEST_FAILURE_RATE = 0.1

#: Words that make a sentence about people a sentence about people.
HUMAN_MARKERS = ("人们会", "人们将", "真人", "现实中人们", "受访者会")
#: Words that keep a sentence about people a sentence about a simulation.
SIMULATION_MARKERS = ("居民", "仿真", "代理人", "模拟", "被试")


@dataclass
class Context:
    """Everything the critique is allowed to look at."""

    scope: str = "study"
    protocol: dict[str, Any] = field(default_factory=dict)
    evaluation: dict[str, Any] = field(default_factory=dict)
    comparison: dict[str, Any] | None = None
    batch: dict[str, Any] | None = None
    interpretation: dict[str, Any] = field(default_factory=dict)
    base_config: dict[str, Any] | None = None


def _row(
    check_id: str,
    label: str,
    status: str,
    detail: str,
    *,
    severity: str = "major",
    evidence: Any = None,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "label": label,
        "status": status,
        "severity": severity,
        "detail": detail,
        "evidence": evidence or [],
    }


def _detected(
    check_id: str, label: str, detail: str, evidence: Any, severity: str = "major"
) -> dict[str, Any]:
    return _row(check_id, label, "detected", detail, severity=severity, evidence=evidence)


def _stable(check_id: str, label: str, detail: str, evidence: Any = None) -> dict[str, Any]:
    return _row(check_id, label, "stable", detail, severity="minor", evidence=evidence)


def _not_applicable(check_id: str, label: str, detail: str) -> dict[str, Any]:
    return _row(check_id, label, "not_applicable", detail, severity="minor")


def _insufficient(check_id: str, label: str, detail: str, evidence: Any = None) -> dict[str, Any]:
    return _row(check_id, label, "insufficient", detail, severity="minor", evidence=evidence)


# ---------------------------------------------------------------------------
# The fourteen checks
# ---------------------------------------------------------------------------


def _a01_robustness(ctx: Context) -> dict[str, Any]:
    """Enough valid repeats to say anything about a direction."""
    if ctx.scope == "batch":
        groups = (ctx.comparison or {}).get("groups") or []
        thin = [
            {
                "provider": g.get("provider"),
                "city": g.get("city"),
                "hypothesis": g.get("hypothesis"),
                "n": g.get("n"),
            }
            for g in groups
            if (g.get("n") or 0) < MIN_REPEATS
        ]
        if thin:
            return _detected(
                "A01",
                "稳健性证据不足",
                f"以下组合的有效重复不足 {MIN_REPEATS} 次，区间与方向一致率都不可靠",
                thin,
            )
        return _stable("A01", "稳健性证据不足", f"每个组合至少有 {MIN_REPEATS} 次有效重复")
    thin = [
        h.get("id") for h in ctx.evaluation.get("hypotheses") or [] if (h.get("seeds_with_data") or 0) < 2
    ]
    if thin:
        return _detected(
            "A01",
            "稳健性证据不足",
            "以下假设只有一次种子证据，不能当作稳健结论",
            thin,
        )
    seeds = ctx.evaluation.get("seeds") or []
    if len(seeds) < 2:
        return _detected("A01", "稳健性证据不足", "只有一次运行，没有跨种子证据", list(seeds))
    return _stable("A01", "稳健性证据不足", f"有 {len(seeds)} 个种子")


def _a02_ungrounded(ctx: Context) -> dict[str, Any]:
    """Every claim must hang on a hypothesis the code judged."""
    findings = ctx.interpretation.get("findings") or []
    if not findings:
        return _not_applicable("A02", "结论不挂假设", "本次没有模型解读，无法检查")
    bad = [f.get("hypothesis") for f in findings if not f.get("grounded")]
    if bad:
        return _detected("A02", "结论不挂假设", "以下结论没有挂在任何已判定的假设上", bad)
    return _stable("A02", "结论不挂假设", "每条结论都挂在已判定的假设上")


def _a03_direction_as_size(ctx: Context) -> dict[str, Any]:
    """A direction-only measure has no size to quote."""
    findings = ctx.interpretation.get("findings") or []
    if not findings:
        return _not_applicable("A03", "方向性指标被当大小引用", "本次没有模型解读，无法检查")
    bad = [f.get("hypothesis") for f in findings if f.get("cites_size")]
    if bad:
        return _detected(
            "A03",
            "方向性指标被当大小引用",
            "以下结论给方向性指标写了大小，这类指标的大小没有现实含义",
            bad,
        )
    return _stable("A03", "方向性指标被当大小引用", "没有给方向性指标写大小")


def _a04_interval(ctx: Context) -> dict[str, Any]:
    """A verdict the interval cannot separate from zero."""
    bad = []
    for hypothesis in ctx.evaluation.get("hypotheses") or []:
        interval = hypothesis.get("seed_ci")
        if not interval or len(interval) != 2:
            continue
        low, high = float(interval[0]), float(interval[1])
        if low <= 0 <= high and hypothesis.get("verdict") in {"supported", "contradicted"}:
            bad.append(
                {
                    "hypothesis": hypothesis.get("id"),
                    "ci95": [low, high],
                    "verdict": hypothesis.get("verdict"),
                }
            )
    if bad:
        return _detected(
            "A04",
            "区间未排除零却判定为有效应",
            "以下假设的种子区间包含零，方向尚未被区间确立",
            bad,
        )
    return _stable("A04", "区间未排除零却判定为有效应", "被判定的假设区间都不含零")


def _a05_model_dependence(ctx: Context) -> dict[str, Any]:
    """Does the conclusion survive a change of model?"""
    if ctx.scope != "batch":
        return _not_applicable("A05", "结论依赖模型选择", "单个研究没有跨模型比较")
    by_hypothesis: dict[str, dict[str, str]] = {}
    for group in (ctx.comparison or {}).get("groups") or []:
        verdicts = group.get("verdicts") or {}
        picked = next((name for name, count in verdicts.items() if count), "")
        by_hypothesis.setdefault(group.get("hypothesis"), {})[group.get("provider")] = picked
    bad = [
        {"hypothesis": name, "verdicts": verdicts}
        for name, verdicts in by_hypothesis.items()
        if len(set(verdicts.values())) > 1
    ]
    if bad:
        return _detected(
            "A05",
            "结论依赖模型选择",
            "以下假设在不同模型下判定不同，结论取决于选了哪个模型",
            bad,
        )
    return _stable("A05", "结论依赖模型选择", "所有模型对每个假设的判定一致")


def _a06_direction(ctx: Context) -> dict[str, Any]:
    """Do the seeds agree on the sign?"""
    if ctx.scope == "batch":
        bad = [
            {
                "provider": g.get("provider"),
                "city": g.get("city"),
                "hypothesis": g.get("hypothesis"),
                "direction_rate": g.get("direction_rate"),
                "n": g.get("n"),
            }
            for g in (ctx.comparison or {}).get("groups") or []
            if (g.get("direction_rate") or 0) < MIN_DIRECTION_RATE
        ]
        if bad:
            return _detected(
                "A06",
                "跨种子方向不稳",
                f"以下组合的方向一致率低于 {MIN_DIRECTION_RATE}",
                bad,
            )
        return _stable("A06", "跨种子方向不稳", "所有组合的方向一致率达标")
    bad = []
    for hypothesis in ctx.evaluation.get("hypotheses") or []:
        effects = [
            row.get("effect") for row in hypothesis.get("effects") or [] if row.get("effect") is not None
        ]
        if len(effects) < 2:
            continue
        decrease = hypothesis.get("direction") == "decrease"
        matched = sum((effect < 0) if decrease else (effect > 0) for effect in effects)
        rate = matched / len(effects)
        if rate < MIN_DIRECTION_RATE:
            bad.append(
                {
                    "hypothesis": hypothesis.get("id"),
                    "direction_rate": rate,
                    "seeds": len(effects),
                }
            )
    if bad:
        return _detected(
            "A06",
            "跨种子方向不稳",
            f"以下假设的方向一致率低于 {MIN_DIRECTION_RATE}",
            bad,
        )
    return _stable("A06", "跨种子方向不稳", "所有假设的方向一致率达标")


def _a07_city_without_interval(ctx: Context) -> dict[str, Any]:
    """A difference between cities, without an interval, is a description."""
    if ctx.scope != "batch":
        return _not_applicable("A07", "跨城差异无区间", "单个研究没有跨城比较")
    bad = [
        {"left": row.get("left"), "right": row.get("right"), "difference": row.get("difference")}
        for row in (ctx.comparison or {}).get("contrasts") or []
        if row.get("kind") == "city" and not row.get("ci95")
    ]
    if bad:
        return _detected(
            "A07",
            "跨城差异无区间",
            "以下跨城比较只有均值之差，没有区间，不能作显著性解读",
            bad,
        )
    return _stable("A07", "跨城差异无区间", "跨城比较都有区间")


def _a08_failures(ctx: Context) -> dict[str, Any]:
    """A failed run that is not on the page is a result nobody checked."""
    if ctx.scope != "batch":
        return _not_applicable("A08", "存在失败或缺失运行", "单个研究没有批次任务表")
    bad = [
        {"cell": cell.get("id"), "status": cell.get("status"), "error": cell.get("error")}
        for cell in (ctx.batch or {}).get("cells") or []
        if cell.get("status") in {"failed", "interrupted", "stopped"}
    ]
    if bad:
        return _detected(
            "A08",
            "存在失败或缺失运行",
            "以下任务没有跑完，稳健性统计只覆盖了剩下的部分",
            bad,
        )
    return _stable("A08", "存在失败或缺失运行", "所有任务都跑完了")


def _a09_request_failures(ctx: Context) -> dict[str, Any]:
    """Model calls that failed are missing data, not missing opinions."""
    if ctx.scope != "batch":
        return _not_applicable("A09", "模型调用失败率过高", "单个研究没有批次遥测")
    bad = [
        {
            "provider": metric.get("provider"),
            "city": metric.get("city"),
            "request_failure_rate": metric.get("request_failure_rate"),
        }
        for metric in (ctx.comparison or {}).get("runtime_metrics") or []
        if (metric.get("request_failure_rate") or 0) > MAX_REQUEST_FAILURE_RATE
    ]
    if bad:
        return _detected(
            "A09",
            "模型调用失败率过高",
            f"以下组合的模型请求失败率超过 {MAX_REQUEST_FAILURE_RATE}",
            bad,
        )
    return _stable("A09", "模型调用失败率过高", "模型请求失败率都在阈值内")


def _a10_epoch(ctx: Context) -> dict[str, Any]:
    """Results from two code versions are not one result."""
    comparability = ctx.evaluation.get("comparability") or {}
    mixed = bool(comparability.get("mixed") or comparability.get("mixed_runtime"))
    if mixed:
        return _detected(
            "A10",
            "可比性版本混合",
            "本次结果混入了不同代码版本或不同运行模式的种子，不能合并作正式判定",
            comparability,
            severity="fatal",
        )
    return _stable("A10", "可比性版本混合", "全部种子来自同一代码版本与运行模式")


def _a11_fingerprint(ctx: Context) -> dict[str, Any]:
    """The machine must be the machine the experiment was frozen on."""
    if ctx.scope != "batch" or ctx.base_config is None:
        return _not_applicable("A11", "非传输配置指纹不符", "没有本机配置可比")
    from gaworld.research import batch_inputs

    bad = []
    for city, entry in ((ctx.batch or {}).get("inputs") or {}).items():
        if batch_inputs.nonportable_hash(ctx.base_config) != entry.get("nonportable_hash"):
            bad.append({"city": city})
    if bad:
        return _detected(
            "A11",
            "非传输配置指纹不符",
            "本机的插件或服务配置与实验冻结时不同，跑的就不是同一个系统",
            bad,
            severity="fatal",
        )
    return _stable("A11", "非传输配置指纹不符", "本机配置与实验冻结时一致")


def _a12_scope(ctx: Context) -> dict[str, Any]:
    """One city is one city."""
    if ctx.scope != "batch":
        return _not_applicable("A12", "外部效度未声明", "单个研究没有城市矩阵")
    cities = ((ctx.batch or {}).get("matrix") or {}).get("cities") or []
    notes = str(ctx.protocol.get("notes") or "")
    if len(cities) == 1 and not re.search(r"限于|仅适用|外部效度|范围", notes):
        return _detected(
            "A12",
            "外部效度未声明",
            "只测了一个城市，协议的适用范围里没有写明结论限于该城市",
            cities,
            severity="minor",
        )
    return _stable("A12", "外部效度未声明", "适用范围已声明")


def _a13_human_claims(ctx: Context) -> dict[str, Any]:
    """A simulation result is not a claim about people."""
    texts = []
    for finding in ctx.interpretation.get("findings") or []:
        texts.append(str(finding.get("claim") or ""))
    for item in ctx.interpretation.get("limitations") or []:
        texts.append(str(item))
    bad = []
    for text in texts:
        if not text:
            continue
        if any(marker in text for marker in HUMAN_MARKERS) and not any(
            marker in text for marker in SIMULATION_MARKERS
        ):
            bad.append(text[:200])
    if bad:
        return _detected(
            "A13",
            "把仿真结论说成真人行为",
            "以下表述没有限定在仿真内，可能被读成关于真人的结论",
            bad,
        )
    return _stable("A13", "把仿真结论说成真人行为", "所有表述都限定在仿真内")


def _a14_circular(ctx: Context) -> dict[str, Any]:
    """A measure the treatment writes is not evidence for the treatment."""
    measures = {h.get("measure") for h in ctx.protocol.get("hypotheses") or [] if h.get("measure")}
    bad = []
    for condition in ctx.protocol.get("conditions") or []:
        for key in condition.get("config") or {}:
            if key in measures:
                bad.append({"condition": condition.get("id"), "measure": key})
    if bad:
        return _detected(
            "A14",
            "指标与处理同源",
            "以下条件直接改写了被测指标，处理与测量同源，构成循环论证",
            bad,
        )
    return _stable("A14", "指标与处理同源", "处理没有直接改写被测指标")


#: The catalogue, in the order a reviewer reads it.
CHECKS = (
    ("A01", "稳健性证据不足", _a01_robustness),
    ("A02", "结论不挂假设", _a02_ungrounded),
    ("A03", "方向性指标被当大小引用", _a03_direction_as_size),
    ("A04", "区间未排除零却判定为有效应", _a04_interval),
    ("A05", "结论依赖模型选择", _a05_model_dependence),
    ("A06", "跨种子方向不稳", _a06_direction),
    ("A07", "跨城差异无区间", _a07_city_without_interval),
    ("A08", "存在失败或缺失运行", _a08_failures),
    ("A09", "模型调用失败率过高", _a09_request_failures),
    ("A10", "可比性版本混合", _a10_epoch),
    ("A11", "非传输配置指纹不符", _a11_fingerprint),
    ("A12", "外部效度未声明", _a12_scope),
    ("A13", "把仿真结论说成真人行为", _a13_human_claims),
    ("A14", "指标与处理同源", _a14_circular),
)


def run_checks(ctx: Context) -> dict[str, Any]:
    """Run the fourteen deterministic checks. No model is called."""
    rows = [fn(ctx) for _, _, fn in CHECKS]
    return {
        "version": 1,
        "scope": ctx.scope,
        "checks": rows,
        "severity_counts": {
            severity: sum(1 for row in rows if row["status"] == "detected" and row["severity"] == severity)
            for severity in SEVERITIES
        },
    }
