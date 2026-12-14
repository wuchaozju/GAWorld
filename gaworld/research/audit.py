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

import json
import re
from dataclasses import dataclass, field
from typing import Any

__all__ = ["Context", "build_prompt", "critique", "markdown", "run_checks", "verdict_for"]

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
                "重复次数不够，结论不稳",
                f"以下组合的有效重复不足 {MIN_REPEATS} 次，可能范围和方向一致率都不可靠",
                thin,
            )
        return _stable("A01", "重复次数不够，结论不稳", f"每个组合都至少有 {MIN_REPEATS} 次有效重复")
    thin = [
        h.get("id") for h in ctx.evaluation.get("hypotheses") or [] if (h.get("seeds_with_data") or 0) < 2
    ]
    if thin:
        return _detected(
            "A01",
            "重复次数不够，结论不稳",
            f"假设 {'、'.join(map(str, thin))} 的有效重复不足两次，无法判断结果是否稳定。",
            thin,
        )
    seeds = ctx.evaluation.get("seeds") or []
    if len(seeds) < 2:
        return _detected(
            "A01", "重复次数不够，结论不稳", "只跑了一次，没有换随机起点再跑过的证据", list(seeds)
        )
    return _stable("A01", "重复次数不够，结论不稳", f"有 {len(seeds)} 个种子")


def _a02_ungrounded(ctx: Context) -> dict[str, Any]:
    """Every claim must hang on a hypothesis the code judged."""
    findings = ctx.interpretation.get("findings") or []
    if not findings:
        return _not_applicable("A02", "有结论没对上假设", "这次没有模型解读，这项没法检查")
    bad = [f.get("hypothesis") for f in findings if not f.get("grounded")]
    if bad:
        return _detected("A02", "有结论没对上假设", "以下结论没有对应到任何一条已判定的假设", bad)
    return _stable("A02", "有结论没对上假设", "每条结论都对得上已判定的假设")


def _a03_direction_as_size(ctx: Context) -> dict[str, Any]:
    """A direction-only measure has no size to quote."""
    findings = ctx.interpretation.get("findings") or []
    if not findings:
        return _not_applicable("A03", "把只看方向的指标当成了大小", "这次没有模型解读，这项没法检查")
    bad = [f.get("hypothesis") for f in findings if f.get("cites_size")]
    if bad:
        return _detected(
            "A03",
            "把只看方向的指标当成了大小",
            "以下结论给「只看方向」的指标写了具体大小——这类指标的大小没有现实含义",
            bad,
        )
    return _stable("A03", "把只看方向的指标当成了大小", "没有给「只看方向」的指标写大小")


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
            "区间里还含着 0，却判成了有效",
            "以下假设的可能范围里含着 0，方向还没被这个范围确立",
            bad,
        )
    return _stable("A04", "区间里还含着 0，却判成了有效", "被判定的假设，可能范围都不含 0")


def _a05_model_dependence(ctx: Context) -> dict[str, Any]:
    """Does the conclusion survive a change of model?"""
    if ctx.scope != "batch":
        return _not_applicable("A05", "换个模型结论就变了", "这项研究只用一个模型，没法跟别的模型比")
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
            "换个模型结论就变了",
            "以下假设换模型就判出不同结果，结论取决于你选了哪个模型",
            bad,
        )
    return _stable("A05", "换个模型结论就变了", "所有模型对每个假设的判定都一样")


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
                "换几次重复方向就不一致",
                f"以下组合的方向一致率低于 {MIN_DIRECTION_RATE}",
                bad,
            )
        return _stable("A06", "换几次重复方向就不一致", "所有组合的方向一致率都达标")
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
            "换几次重复方向就不一致",
            f"以下假设的方向一致率低于 {MIN_DIRECTION_RATE}",
            bad,
        )
    return _stable("A06", "换几次重复方向就不一致", "所有假设的方向一致率都达标")


def _a07_city_without_interval(ctx: Context) -> dict[str, Any]:
    """A difference between cities, without an interval, is a description."""
    if ctx.scope != "batch":
        return _not_applicable("A07", "跨城市的比较没有区间", "这项研究只测了一个城市，没法跟别的城市比")
    bad = [
        {"left": row.get("left"), "right": row.get("right"), "difference": row.get("difference")}
        for row in (ctx.comparison or {}).get("contrasts") or []
        if row.get("kind") == "city" and not row.get("ci95")
    ]
    if bad:
        return _detected(
            "A07",
            "跨城市的比较没有区间",
            "以下跨城市的比较只给了平均差，没有可能范围，不能拿来说「显不显著」",
            bad,
        )
    return _stable("A07", "跨城市的比较没有区间", "跨城市的比较都有可能范围")


def _a08_failures(ctx: Context) -> dict[str, Any]:
    """A failed run that is not on the page is a result nobody checked."""
    if ctx.scope != "batch":
        return _not_applicable("A08", "有没跑完的任务", "这项研究没有批次任务表")
    bad = [
        {"cell": cell.get("id"), "status": cell.get("status"), "error": cell.get("error")}
        for cell in (ctx.batch or {}).get("cells") or []
        if cell.get("status") in {"failed", "interrupted", "stopped"}
    ]
    if bad:
        return _detected(
            "A08",
            "有没跑完的任务",
            "以下任务没跑完，所以稳定性统计只覆盖了跑完的那部分",
            bad,
        )
    return _stable("A08", "有没跑完的任务", "所有任务都跑完了")


def _a09_request_failures(ctx: Context) -> dict[str, Any]:
    """Model calls that failed are missing data, not missing opinions."""
    if ctx.scope != "batch":
        return _not_applicable("A09", "模型调用失败太多", "这项研究没有批次运行记录")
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
            "模型调用失败太多",
            f"以下组合的模型请求失败率超过 {MAX_REQUEST_FAILURE_RATE}",
            bad,
        )
    return _stable("A09", "模型调用失败太多", "模型请求失败率都在阈值以内")


def _a10_epoch(ctx: Context) -> dict[str, Any]:
    """Results from two code versions are not one result."""
    comparability = ctx.evaluation.get("comparability") or {}
    mixed = bool(comparability.get("mixed") or comparability.get("mixed_runtime"))
    if mixed:
        return _detected(
            "A10",
            "混进了不同的代码版本",
            "这次结果里混进了不同代码版本或不同运行模式的随机起点，不能合并成一条正式结论",
            comparability,
            severity="fatal",
        )
    return _stable("A10", "混进了不同的代码版本", "全部随机起点都来自同一个代码版本和运行模式")


def _a11_fingerprint(ctx: Context) -> dict[str, Any]:
    """The machine must be the machine the experiment was frozen on."""
    if ctx.scope != "batch" or ctx.base_config is None:
        return _not_applicable("A11", "这台机器的配置变了", "没有这台机器的配置可比")
    from gaworld.research import batch_inputs

    bad = []
    for city, entry in ((ctx.batch or {}).get("inputs") or {}).items():
        if batch_inputs.nonportable_hash(ctx.base_config) != entry.get("nonportable_hash"):
            bad.append({"city": city})
    if bad:
        return _detected(
            "A11",
            "这台机器的配置变了",
            "这台机器的插件或服务配置和实验冻结时不一样，跑的就不是同一个系统了",
            bad,
            severity="fatal",
        )
    return _stable("A11", "这台机器的配置变了", "这台机器的配置和实验冻结时一致")


def _a12_scope(ctx: Context) -> dict[str, Any]:
    """One city is one city."""
    if ctx.scope != "batch":
        return _not_applicable("A12", "没说结论适用于哪些城市", "这项研究没有城市矩阵")
    cities = ((ctx.batch or {}).get("matrix") or {}).get("cities") or []
    notes = str(ctx.protocol.get("notes") or "")
    if len(cities) == 1 and not re.search(r"限于|仅适用|外部效度|范围", notes):
        return _detected(
            "A12",
            "没说结论适用于哪些城市",
            "只测了一个城市，协议的适用范围里也没写明结论只限于这座城市",
            cities,
            severity="minor",
        )
    return _stable("A12", "没说结论适用于哪些城市", "适用范围已经写明")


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
            "把仿真结论说成了真人行为",
            "以下说法没有限定「这是在仿真里」，可能被读成是在说真人",
            bad,
        )
    return _stable("A13", "把仿真结论说成了真人行为", "所有说法都限定了「这是在仿真里」")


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
            "指标和处理是同一个东西",
            "以下条件直接改写了要测的指标——处理和测量是同一个东西，等于自己证明自己",
            bad,
        )
    return _stable("A14", "指标和处理是同一个东西", "处理没有直接改写要测的指标")


#: The catalogue, in the order a reviewer reads it.
CHECKS = (
    ("A01", "重复次数不够，结论不稳", _a01_robustness),
    ("A02", "有结论没对上假设", _a02_ungrounded),
    ("A03", "把只看方向的指标当成了大小", _a03_direction_as_size),
    ("A04", "区间里还含着 0，却判成了有效", _a04_interval),
    ("A05", "换个模型结论就变了", _a05_model_dependence),
    ("A06", "换几次重复方向就不一致", _a06_direction),
    ("A07", "跨城市的比较没有区间", _a07_city_without_interval),
    ("A08", "有没跑完的任务", _a08_failures),
    ("A09", "模型调用失败太多", _a09_request_failures),
    ("A10", "混进了不同的代码版本", _a10_epoch),
    ("A11", "这台机器的配置变了", _a11_fingerprint),
    ("A12", "没说结论适用于哪些城市", _a12_scope),
    ("A13", "把仿真结论说成了真人行为", _a13_human_claims),
    ("A14", "指标和处理是同一个东西", _a14_circular),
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


# ---------------------------------------------------------------------------
# The second layer: a model that may only annotate the checks
# ---------------------------------------------------------------------------

MAX_TOKENS = 3_000

_PROMPT = """你是 GAWorld 平台的审稿人。下面是一项已经跑完、并且已经由代码判定过的仿真研究，以及代码已经做过的检查。

你的任务**只**是针对这些检查提出质疑，不是重新判定研究，也不是重新做统计。

规则：
- 每条质疑必须锚定到一个检查 id（如 A05）或一个具体数字（如 H1.mean）；
- 只能质疑上面列出的检查；代码没有检查过的方面请放进 not_checked；
- severity 只能是 fatal / major / minor，含义是「如果这个问题成立，这项研究能不能发」；
- improvement 必须是可执行的动作（「换第二个模型重跑」「改用 X 指标重新测量」），不要写「需要更谨慎」；
- 不要重复检查卡里已经写明的细节，直接说问题在哪、为什么重要、怎么改。

## 研究设计
{design}

## 逐假设判定
{hypotheses}

## 代码检查卡
{checks}

## 批次比较
{comparison}

## 已有解读
{interpretation}

输出语言：{language}。只输出一个 JSON 对象：
{{"objections": [{{"anchor": {{"kind": "check", "id": "A05"}}, "severity": "major", "objection": "…", "why_it_matters": "…", "improvement": "…"}}], "not_checked": ["…"]}}"""


def _format_hypotheses(evaluation: dict[str, Any]) -> str:
    lines = []
    for hypothesis in evaluation.get("hypotheses") or []:
        lines.append(
            "| {id} | {verdict} | {direction} | {mean} | {ci} | n={n} | {label} |".format(
                id=hypothesis.get("id"),
                verdict=hypothesis.get("verdict"),
                direction=hypothesis.get("direction"),
                mean=hypothesis.get("mean_effect"),
                ci=hypothesis.get("seed_ci"),
                n=hypothesis.get("seeds_with_data"),
                label=hypothesis.get("measure_label") or "",
            )
        )
    return "\n".join(lines) or "（无）"


def _format_checks(checks: dict[str, Any]) -> str:
    lines = []
    for row in checks.get("checks") or []:
        lines.append(f"- {row['id']} {row['label']}：{row['status']}（{row['severity']}）— {row['detail']}")
    return "\n".join(lines) or "（无）"


def build_prompt(ctx: Context, checks: dict[str, Any], *, language: str = "简体中文") -> str:
    conditions = ctx.protocol.get("conditions") or []
    design = "\n".join(
        f"- {c.get('id')}（{c.get('role') or ''}）：{c.get('label') or ''}" for c in conditions
    )
    comparison = ctx.comparison or {}
    return _PROMPT.format(
        design=design or "（无）",
        hypotheses=_format_hypotheses(ctx.evaluation),
        checks=_format_checks(checks),
        comparison=json.dumps(comparison.get("contrasts") or [], ensure_ascii=False)[:4000] or "（无）",
        interpretation=json.dumps(ctx.interpretation, ensure_ascii=False)[:4000] or "（无）",
        language=language,
    )


def _severity_rank(severity: str) -> int:
    try:
        return SEVERITIES.index(severity)
    except ValueError:
        return len(SEVERITIES)


def _cap(model_severity: str, ceiling: str) -> str:
    """The model may not report worse than the code allows.

    A severity the contract does not name is not a severity: it is read as
    the mildest of the three, so a model cannot smuggle in "catastrophic"
    and have it survive to the verdict.
    """
    if model_severity not in SEVERITIES:
        model_severity = "minor"
    return model_severity if _severity_rank(model_severity) >= _severity_rank(ceiling) else ceiling


def _ceiling(row: dict[str, Any]) -> str:
    """How serious the model is allowed to call the thing this check is about.

    A check that found something: the code's own severity is the cap. A
    check that looked and found nothing: the model may note a residual
    doubt, but not call it serious. A check that has nothing to say here
    (``not_applicable``) or could not decide (``insufficient``): the
    check's own severity is the cap, because the code has no opinion.
    """
    severity = str(row.get("severity") or "minor")
    if row.get("status") == "stable":
        return "minor"
    return severity


def _slot_value(ctx: Context, ref: str) -> tuple[bool, Any]:
    """The code's own value for a number the model quoted."""
    if ref.startswith("H") and "." in ref:
        head, _, tail = ref.partition(".")
        for hypothesis in ctx.evaluation.get("hypotheses") or []:
            if hypothesis.get("id") != head:
                continue
            if tail == "mean":
                return hypothesis.get("mean_effect") is not None, hypothesis.get("mean_effect")
            if tail == "verdict":
                return True, hypothesis.get("verdict")
            if tail == "seeds_with_data":
                return True, hypothesis.get("seeds_with_data")
            if tail == "direction":
                return True, hypothesis.get("direction")
    return False, None


def audit_objection(objection: dict[str, Any], checks: dict[str, Any], ctx: Context) -> dict[str, Any]:
    """Resolve one objection against the code's own facts."""
    result = {
        **objection,
        "grounded": False,
        "status": "unresolved",
        "note": "",
    }
    anchor = objection.get("anchor") or {}
    kind = anchor.get("kind")
    if kind == "check":
        row = next((r for r in checks.get("checks") or [] if r.get("id") == anchor.get("id")), None)
        if row is None:
            result["note"] = f"检查 {anchor.get('id')} 不存在，这条质疑不计入判定"
            return result
        result["grounded"] = True
        ceiling = _ceiling(row)
        result["status"] = "kept"
        result["severity"] = _cap(str(result.get("severity") or "minor"), ceiling)
        if row.get("status") == "stable":
            result["note"] = "代码未在该检查上检出问题，严重度已降为 minor"
        return result
    if kind == "number":
        found, value = _slot_value(ctx, str(anchor.get("ref") or ""))
        if not found:
            result["note"] = f"数字 {anchor.get('ref')} 不在结果里，这条质疑不计入判定"
            return result
        quoted = anchor.get("value")
        if quoted is not None and value is not None and abs(float(quoted) - float(value)) > 1e-9:
            result["status"] = "contradicted"
            result["note"] = f"模型引用的 {quoted} 与代码算出的 {value} 不符，这条质疑被剔除"
            return result
        result["grounded"] = True
        result["status"] = "kept"
        # A number may be called major; only the code may call something fatal.
        result["severity"] = _cap(str(result.get("severity") or "minor"), "major")
        return result
    result["note"] = "质疑没有锚点，这条质疑不计入判定"
    return result


def critique(
    ctx: Context,
    checks: dict[str, Any],
    llm_fn: Any,
) -> dict[str, Any]:
    """Ask the reviewer model for objections, then audit what it said.

    A model that fails is not a failed audit: the deterministic checks stay,
    ``audit_degraded`` says so, and the paper still gets written.
    """
    try:
        raw = llm_fn(build_prompt(ctx, checks))
    except Exception as exc:
        return {
            "objections": [],
            "not_checked": [],
            "audit_degraded": True,
            "warnings": [f"审稿人模型调用失败，本次只做代码检查：{exc}"],
        }
    try:
        answer = json.loads(raw)
    except (TypeError, ValueError):
        return {
            "objections": [],
            "not_checked": [],
            "audit_degraded": True,
            "warnings": ["审稿人模型没有返回可解析的 JSON，本次只做代码检查"],
        }
    if not isinstance(answer, dict):
        answer = {}
    raw_objections = answer.get("objections")
    objections = []
    for item in raw_objections if isinstance(raw_objections, list) else []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("objection") or "").strip()
        if not text:
            continue
        objections.append(
            audit_objection(
                {
                    "anchor": item.get("anchor") or {},
                    "severity": str(item.get("severity") or "minor"),
                    "objection": text[:800],
                    "why_it_matters": str(item.get("why_it_matters") or "")[:600],
                    "improvement": str(item.get("improvement") or "")[:600],
                },
                checks,
                ctx,
            )
        )
    not_checked = [str(x)[:400] for x in (answer.get("not_checked") or []) if str(x).strip()]
    if not not_checked:
        # The honesty field is mandatory. An answer that declares no blind
        # spot says so, rather than reading as "there are none".
        not_checked = ["（模型未说明盲区）"]
    return {
        "objections": objections,
        "not_checked": not_checked,
        "audit_degraded": False,
        "warnings": [],
    }


# ---------------------------------------------------------------------------
# The verdict, and the document
# ---------------------------------------------------------------------------

VERDICTS = ("publishable", "publishable_with_minor", "major_revision", "not_publishable")
VERDICT_LABELS = {
    "publishable": "可发表",
    "publishable_with_minor": "可发表（有次要问题）",
    "major_revision": "需大修",
    "not_publishable": "不建议发表",
}
STATUS_LABELS = {
    "detected": "检出问题",
    "stable": "未检出",
    "insufficient": "证据不足",
    "not_applicable": "不适用",
}
SEVERITY_LABELS = {"fatal": "致命", "major": "重要", "minor": "次要"}


def _inconclusive_only(evaluation: dict[str, Any]) -> bool:
    """Nothing in this study was settled."""
    verdicts = {h.get("verdict") for h in evaluation.get("hypotheses") or [] if h.get("verdict")}
    return bool(verdicts) and verdicts <= {"inconclusive", "unmeasured"}


def _bump(counts: dict[str, int], severity: str | None) -> None:
    """Count one finding. A severity the contract does not name is the mildest."""
    key = severity if severity in SEVERITIES else "minor"
    counts[key] = counts.get(key, 0) + 1


def verdict_for(
    checks: dict[str, Any], critique_result: dict[str, Any], *, evaluation: dict[str, Any] | None = None
) -> tuple[str, dict[str, int]]:
    """The code's verdict. A model may raise a problem; it may not grade itself."""
    counts = {"fatal": 0, "major": 0, "minor": 0}
    for row in checks.get("checks") or []:
        if row.get("status") == "detected":
            _bump(counts, row.get("severity"))
    for objection in critique_result.get("objections") or []:
        # An objection the code could not resolve, and one that contradicts
        # what the code computed, do not move the verdict.
        if objection.get("status") in {"contradicted", "unresolved"} or not objection.get("grounded"):
            continue
        _bump(counts, objection.get("severity"))
    if counts["fatal"]:
        verdict = "not_publishable"
    elif counts["major"]:
        verdict = "major_revision"
    elif counts["minor"]:
        verdict = "publishable_with_minor"
    else:
        verdict = "publishable"
    if (
        evaluation is not None
        and _inconclusive_only(evaluation)
        and verdict in {"publishable", "publishable_with_minor"}
    ):
        # Nothing was settled: the verdict may be no better than "需大修".
        verdict = "major_revision"
        counts["major"] += 1
    return verdict, counts


def markdown(
    checks: dict[str, Any],
    critique_result: dict[str, Any],
    *,
    verdict: str = "",
    counts: dict[str, int] | None = None,
) -> str:
    lines = ["# 质疑性评审", ""]
    if critique_result.get("audit_degraded"):
        lines += [
            "> 审稿人模型未成功调用，本次只做了代码检查。",
            "",
        ]
    lines += ["## 发表判定", ""]
    if verdict:
        lines.append(f"**{VERDICT_LABELS.get(verdict, verdict)}**（{verdict}）")
        if counts:
            lines.append("")
            lines.append(
                "致命 {} · 重要 {} · 次要 {}".format(
                    counts.get("fatal", 0), counts.get("major", 0), counts.get("minor", 0)
                )
            )
        lines.append("")
    lines += ["## 代码检查", "", "| 检查 | 状态 | 严重度 | 说明 |", "|---|---|---|---|"]
    for row in checks.get("checks") or []:
        lines.append(
            "| {id} {label} | {status} | {severity} | {detail} |".format(
                id=row.get("id"),
                label=row.get("label"),
                status=STATUS_LABELS.get(row.get("status"), row.get("status")),
                severity=SEVERITY_LABELS.get(row.get("severity"), row.get("severity")),
                detail=str(row.get("detail") or "").replace("|", "\\|"),
            )
        )
    objections = critique_result.get("objections") or []
    lines += ["", "## 审稿人质疑", ""]
    if not objections:
        lines.append("（无）")
    for objection in objections:
        marks = []
        if not objection.get("grounded"):
            marks.append("未锚定")
        if objection.get("status") == "contradicted":
            marks.append("与代码事实矛盾")
        if objection.get("note"):
            marks.append(str(objection["note"]))
        suffix = ("（" + "；".join(marks) + "）") if marks else ""
        lines.append(
            "- **{severity}** {objection}{suffix}".format(
                severity=SEVERITY_LABELS.get(objection.get("severity"), objection.get("severity")),
                objection=str(objection.get("objection") or ""),
                suffix=suffix,
            )
        )
        if objection.get("why_it_matters"):
            lines.append(f"  - 为什么重要：{objection['why_it_matters']}")
        if objection.get("improvement"):
            lines.append(f"  - 怎么改：{objection['improvement']}")
    not_checked = critique_result.get("not_checked") or []
    lines += ["", "## 未覆盖的方面", ""]
    if not_checked:
        lines += [f"- {item}" for item in not_checked]
    else:
        lines.append("- （无）")
    for warning in critique_result.get("warnings") or []:
        lines += ["", f"> {warning}"]
    lines += [
        "",
        "这些是仿真稳健性分析，不能直接证明现实效力。",
    ]
    return "\n".join(lines) + "\n"
