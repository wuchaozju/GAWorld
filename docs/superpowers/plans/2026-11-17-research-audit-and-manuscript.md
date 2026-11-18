# 质疑性评审与自动写论文 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让研究工作台替研究者挑刺（分层严重度 + 出具发表判定），并把一次跑完的研究写成一篇数字全部可回指的 Markdown 论文。

**Architecture:** 两层质疑——代码先跑 14 条确定性检查并给出严重度，模型只能在这些检查上写批注，每条批注必须锚定到一个检查或一个数字，代码再审计这些批注（矛盾剔除、严重度封顶）；发表判定由代码算。论文的 Method / Results / Limitations / Conclusion 四节由代码生成，Abstract 与 Discussion 由模型写散文，散文里的数字只能走显式 `{{slot}}` 槽位。

**Tech Stack:** Python ≥ 3.11、pytest、re、dataclasses

**规格：** [`docs/superpowers/specs/2026-11-17-portable-research-outputs-design.md`](../specs/2026-11-17-portable-research-outputs-design.md) §5–§8

**前置：** 计划 A（[`2026-11-17-portable-experiment-package.md`](./2026-11-17-portable-experiment-package.md)）的 Task A1–A3 已完成——`gaworld/research/preflight.py`、`batch_plan.py`、`execution.py` 已就位。

---

## 文件结构

**新建**

| 文件 | 职责 |
|---|---|
| `gaworld/research/audit.py` | 质疑性评审：14 条确定性检查 + 模型批注 + 批注审计 + 发表判定 + Markdown |
| `gaworld/research/manuscript.py` | 论文生成：槽位表 + 代码章节 + 模型散文 + token 绑定 + 导出闸门 |

**修改**

| 文件 | 改动 |
|---|---|
| `gaworld/apps/research_api.py` | 研究级审计与论文：跑、读、导出投稿稿 |
| `gaworld/apps/research_batches_api.py` | 批次级审计与论文 |
| `gaworld/apps/openapi.py` | 新路由的文档条目 |
| `gaworld/apps/routes.py` | 只核对，不改——`/api/research/` 前缀已覆盖新路由 |
| `gaworld/research/standalone.py` | 独立运行体也产出 `audit.md` 与 `manuscript.md` |
| `site/dashboard/research.html` / `research.js` / `locales/*.json` | 「论文与评审」tab |

---

## Task B1: 质疑引擎的第一层——14 条确定性检查

**Files:**
- Create: `gaworld/research/audit.py`
- Test: `tests/test_research_audit.py`

- [ ] **Step 1: 写失败的测试**

Create `tests/test_research_audit.py`:

```python
"""The deterministic half of the critique: fourteen checks, code-decided."""

import pytest

from gaworld.research import audit


def evaluation(**over):
    base = {
        "execution_mode": "daily_brief",
        "seeds": [42],
        "hypotheses": [
            {
                "id": "H1",
                "verdict": "supported",
                "direction": "decrease",
                "mean_effect": -0.4,
                "seed_ci": [-0.6, -0.2],
                "seeds_with_data": 1,
                "direction_only": False,
                "effects": [{"seed": 42, "effect": -0.4}],
            }
        ],
        "summary": {"supported": 1},
        "comparability": {"mixed": False, "mixed_runtime": False, "epochs": {42: 1}},
    }
    base.update(over)
    return base


def protocol(**over):
    base = {
        "title": "T",
        "hypotheses": [{"id": "H1", "measure": "stress", "direction": "decrease"}],
        "conditions": [
            {"id": "base", "role": "baseline", "config": {}},
            {"id": "treat", "role": "treatment", "config": {}},
        ],
        "notes": "",
    }
    base.update(over)
    return base


def context(**over):
    base = {
        "scope": "study",
        "protocol": protocol(),
        "evaluation": evaluation(),
        "comparison": None,
        "batch": None,
        "interpretation": {},
    }
    base.update(over)
    return audit.Context(**base)


def by_id(result, check_id):
    return next(row for row in result["checks"] if row["id"] == check_id)


def test_a01_flags_a_single_seed():
    result = audit.run_checks(context())
    assert by_id(result, "A01")["status"] == "detected"
    assert by_id(result, "A01")["severity"] == "major"


def test_a01_is_stable_with_two_seeds():
    result = audit.run_checks(
        context(
            evaluation=evaluation(
                seeds=[42, 43],
                hypotheses=[
                    {
                        "id": "H1",
                        "verdict": "supported",
                        "direction": "decrease",
                        "mean_effect": -0.4,
                        "seed_ci": [-0.6, -0.2],
                        "seeds_with_data": 2,
                        "direction_only": False,
                        "effects": [{"seed": 42, "effect": -0.4}, {"seed": 43, "effect": -0.5}],
                    }
                ],
            )
        )
    )
    assert by_id(result, "A01")["status"] == "stable"


def test_a04_flags_an_interval_that_includes_zero():
    result = audit.run_checks(
        context(evaluation=evaluation(hypotheses=[{**evaluation()["hypotheses"][0], "seed_ci": [-0.6, 0.2]}]))
    )
    assert by_id(result, "A04")["status"] == "detected"


def test_a05_is_not_applicable_to_a_single_study():
    assert by_id(audit.run_checks(context()), "A05")["status"] == "not_applicable"


def test_a10_is_fatal_when_the_epoch_is_mixed():
    result = audit.run_checks(
        context(evaluation=evaluation(comparability={"mixed": True, "mixed_runtime": False}))
    )
    row = by_id(result, "A10")
    assert row["status"] == "detected"
    assert row["severity"] == "fatal"


def test_a14_flags_a_measure_the_treatment_writes_directly():
    data = protocol()
    data["conditions"][1]["config"] = {"stress": {"enabled": True}}
    result = audit.run_checks(context(protocol=data))
    assert by_id(result, "A14")["status"] == "detected"


def test_a02_is_not_applicable_without_an_interpretation():
    assert by_id(audit.run_checks(context()), "A02")["status"] == "not_applicable"


def test_a02_fires_on_an_ungrounded_finding():
    result = audit.run_checks(
        context(
            interpretation={
                "findings": [{"hypothesis": "H9", "grounded": False, "cites_size": False}]
            }
        )
    )
    assert by_id(result, "A02")["status"] == "detected"


def test_checks_never_call_a_model(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("the deterministic layer must not call a model")

    monkeypatch.setattr(audit, "call_llm", boom, raising=False)
    audit.run_checks(context())
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_audit.py -x -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.research.audit'`

- [ ] **Step 3: 建 `gaworld/research/audit.py` 的第一层**

Create `gaworld/research/audit.py`:

```python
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

__all__ = ["Context", "run_checks", "verdict_for", "markdown"]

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


def _detected(check_id: str, label: str, detail: str, evidence: Any, severity: str = "major"):
    return _row(check_id, label, "detected", detail, severity=severity, evidence=evidence)


def _stable(check_id: str, label: str, detail: str, evidence: Any = None):
    return _row(check_id, label, "stable", detail, severity="minor", evidence=evidence)


def _not_applicable(check_id: str, label: str, detail: str):
    return _row(check_id, label, "not_applicable", detail, severity="minor")


def _insufficient(check_id: str, label: str, detail: str, evidence: Any = None):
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
        h.get("id")
        for h in ctx.evaluation.get("hypotheses") or []
        if (h.get("seeds_with_data") or 0) < 2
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
            row.get("effect")
            for row in hypothesis.get("effects") or []
            if row.get("effect") is not None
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
        for key in (condition.get("config") or {}):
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
            severity: sum(
                1
                for row in rows
                if row["status"] == "detected" and row["severity"] == severity
            )
            for severity in SEVERITIES
        },
    }
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_research_audit.py -x -q`
Expected: PASS (9 passed)

- [ ] **Step 5: 提交**

```bash
git add gaworld/research/audit.py tests/test_research_audit.py
git commit -m "feat: fourteen deterministic checks that question a study's result"
```

---

## Task B2: 第二层——模型批注，以及代码对批注的审计

**Files:**
- Modify: `gaworld/research/audit.py`
- Test: `tests/test_research_audit.py`

- [ ] **Step 1: 写失败的测试**

Append to `tests/test_research_audit.py`:

```python
def test_model_objections_are_audited_by_the_code():
    ctx = context()
    checks = audit.run_checks(ctx)
    answer = {
        "objections": [
            {
                "anchor": {"kind": "check", "id": "A01"},
                "severity": "fatal",
                "objection": "换个模型结论可能就不成立",
                "why_it_matters": "结论依赖模型选择",
                "improvement": "用第二个模型重跑同一协议",
            },
            {
                "anchor": {"kind": "check", "id": "A99"},
                "severity": "fatal",
                "objection": "指向一个不存在的检查",
                "why_it_matters": "…",
                "improvement": "…",
            },
        ],
        "not_checked": ["没查交互效应"],
    }
    result = audit.critique(ctx, checks, lambda prompt: json.dumps(answer))
    first, second = result["objections"]
    assert first["grounded"] is True
    assert first["severity"] == "major"  # A01 is detected and rated major, so fatal is capped
    assert second["grounded"] is False
    assert second["status"] == "unresolved"


def test_a_number_anchor_that_quotes_the_wrong_value_is_contradicted():
    ctx = context()
    checks = audit.run_checks(ctx)
    answer = {
        "objections": [
            {
                "anchor": {"kind": "number", "ref": "H1.mean", "value": -9.9},
                "severity": "major",
                "objection": "效应其实很小",
                "why_it_matters": "…",
                "improvement": "…",
            }
        ],
        "not_checked": [],
    }
    result = audit.critique(ctx, checks, lambda prompt: json.dumps(answer))
    objection = result["objections"][0]
    assert objection["status"] == "contradicted"


def test_a_healthy_study_has_no_deadbeat_objections():
    ctx = context()
    checks = audit.run_checks(ctx)
    result = audit.critique(ctx, checks, lambda prompt: '{"objections": [], "not_checked": []}')
    assert result["objections"] == []
    # The honesty field is mandatory: an answer that declares no blind spot
    # says so, rather than reading as "there are none".
    assert result["not_checked"] == ["（模型未说明盲区）"]
```

**Two corrections to the plan as first written**, both settled against the
spec (`docs/superpowers/specs/2026-11-17-portable-research-outputs-design.md` §5.2):

- The first objection anchors to **A01**, not A05. A05 has no object in a
  single study — it is `not_applicable` there — and a check that found
  nothing carries the severity `minor`, not `major`. A01 *is* detected in
  this fixture and *is* rated major, which is what the test is about: the
  model says `fatal`, the code caps it at `major`.
- `not_checked` stays `["（模型未说明盲区）"]` when the model's answer
  declares no blind spot. The spec calls the field 必填: an answer that
  says nothing about its blind spots must be readable as such, and not as
  "there are none".

The severity cap is `min(模型值, 上限)`, where the code sets the ceiling:
a check that found something caps at its own severity, a check that looked
and found nothing caps at `minor`, and a check with nothing to say
(`not_applicable`, `insufficient`) caps at its own severity — the code has
no opinion there. A severity the contract does not name is read as
`minor`, so a model cannot smuggle one past the cap.

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_audit.py -x -q`
Expected: FAIL — `AttributeError: module 'gaworld.research.audit' has no attribute 'critique'`

- [ ] **Step 3: 写模型层与批注审计**

Append to `gaworld/research/audit.py`:

```python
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
        lines.append(
            f"- {row['id']} {row['label']}：{row['status']}（{row['severity']}）— {row['detail']}"
        )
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
        comparison=json.dumps(comparison.get("contrasts") or [], ensure_ascii=False)[:4000]
        or "（无）",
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


def audit_objection(
    objection: dict[str, Any], checks: dict[str, Any], ctx: Context
) -> dict[str, Any]:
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
        row = next(
            (r for r in checks.get("checks") or [] if r.get("id") == anchor.get("id")), None
        )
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
        result["severity"] = _cap(result.get("severity") or "minor", "major")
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
    except Exception as exc:  # noqa: BLE001 - a missing critique is a missing section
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
        not_checked = ["（模型未说明盲区）"]
    return {
        "objections": objections,
        "not_checked": not_checked,
        "audit_degraded": False,
        "warnings": [],
    }
```

Add `import json` to the module's imports.

**The module already exists** — Task B1 created `gaworld/research/audit.py` with `__all__ = ["Context", "run_checks"]`. Append to it; do not rewrite it. After this task, `__all__` must be `["Context", "build_prompt", "critique", "run_checks"]` — `verdict_for` and `markdown` arrive with Task B3, and ruff's F822 flags an `__all__` entry that does not exist, so do not list them yet.

`tests/test_research_audit.py` also already exists (Task B1). It has **no `import pytest`** — ruff F401 would flag an unused one. B2's appended tests do not need pytest, so do not add the import. The file already defines the helpers `evaluation()`, `protocol()`, `context(**over)` and `by_id(result, check_id)`; reuse them.

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_research_audit.py -x -q`
Expected: PASS (12 passed)

- [ ] **Step 5: 提交**

```bash
git add gaworld/research/audit.py tests/test_research_audit.py
git commit -m "feat: a reviewer model whose objections the code audits"
```

---

## Task B3: 发表判定与审计报告

**Files:**
- Modify: `gaworld/research/audit.py`
- Test: `tests/test_research_audit.py`

- [ ] **Step 1: 写失败的测试**

Append to `tests/test_research_audit.py`:

```python
def test_the_verdict_is_the_codes_not_the_models():
    ctx = context()
    checks = audit.run_checks(ctx)
    assert audit.verdict_for(checks, {"objections": []})[0] == "major_revision"


def test_a_fatal_check_stops_publication():
    ctx = context(evaluation=evaluation(comparability={"mixed": True, "mixed_runtime": False}))
    checks = audit.run_checks(ctx)
    assert audit.verdict_for(checks, {"objections": []})[0] == "not_publishable"


def test_an_inconclusive_study_cannot_be_publishable():
    ctx = context(
        evaluation=evaluation(
            hypotheses=[
                {
                    "id": "H1",
                    "verdict": "inconclusive",
                    "direction": "decrease",
                    "mean_effect": -0.4,
                    "seed_ci": [-0.6, -0.2],
                    "seeds_with_data": 2,
                    "direction_only": False,
                    "effects": [{"seed": 42, "effect": -0.4}, {"seed": 43, "effect": -0.5}],
                }
            ]
        )
    )
    checks = audit.run_checks(ctx)
    verdict, _ = audit.verdict_for(checks, {"objections": []})
    assert verdict != "publishable"


def test_a_clean_study_is_publishable():
    ctx = context(
        evaluation=evaluation(
            seeds=[42, 43],
            hypotheses=[
                {
                    "id": "H1",
                    "verdict": "supported",
                    "direction": "decrease",
                    "mean_effect": -0.4,
                    "seed_ci": [-0.6, -0.2],
                    "seeds_with_data": 2,
                    "direction_only": False,
                    "effects": [{"seed": 42, "effect": -0.4}, {"seed": 43, "effect": -0.5}],
                }
            ],
        )
    )
    checks = audit.run_checks(ctx)
    assert audit.verdict_for(checks, {"objections": []})[0] == "publishable"


def test_the_audit_markdown_names_every_check():
    ctx = context()
    checks = audit.run_checks(ctx)
    text = audit.markdown(checks, {"objections": [], "not_checked": [], "audit_degraded": False})
    for check_id, _, _ in audit.CHECKS:
        assert check_id in text
    assert "发表判定" in text
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_audit.py -x -q`
Expected: FAIL — `AttributeError: module 'gaworld.research.audit' has no attribute 'verdict_for'`

- [ ] **Step 3: 写判定与渲染**

**The module already exists** — Task B1 created `gaworld/research/audit.py` and Task B2 added `critique` / `build_prompt` / `audit_objection` to it. Append to it; do not rewrite it. After this task `__all__` must be `["Context", "build_prompt", "critique", "markdown", "run_checks", "verdict_for"]` — ruff's F822 flags an `__all__` entry that does not exist, so the list and the code must agree.

`tests/test_research_audit.py` already exists (Task B1) and has **no `import pytest`** — do not add it unless a test you write actually uses pytest. Reuse the helpers it defines: `evaluation()`, `protocol()`, `context(**over)` and `by_id(result, check_id)`.

Append to `gaworld/research/audit.py`:

```python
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
    verdicts = {h.get("verdict") for h in evaluation.get("hypotheses") or [] if h.get("verdict")}
    return bool(verdicts) and verdicts <= {"inconclusive", "unmeasured"}


def verdict_for(
    checks: dict[str, Any], critique_result: dict[str, Any], *, evaluation: dict[str, Any] | None = None
) -> tuple[str, dict[str, int]]:
    """The code's verdict. A model may raise a problem; it may not grade itself."""
    counts = {"fatal": 0, "major": 0, "minor": 0}
    for row in checks.get("checks") or []:
        if row.get("status") == "detected":
            counts[row.get("severity") or "minor"] += 1
    for objection in critique_result.get("objections") or []:
        if objection.get("status") == "contradicted" or not objection.get("grounded"):
            continue
        counts[objection.get("severity") or "minor"] += 1
    if counts["fatal"]:
        verdict = "not_publishable"
    elif counts["major"]:
        verdict = "major_revision"
    elif counts["minor"]:
        verdict = "publishable_with_minor"
    else:
        verdict = "publishable"
    if evaluation is not None and _inconclusive_only(evaluation) and verdict == "publishable":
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
            )
        )
        if objection.get("why_it_matters"):
            lines.append(f"  - 为什么重要：{objection['why_it_matters']}")
        if objection.get("improvement"):
            lines.append(f"  - 怎么改：{objection['improvement']}")
    not_checked = critique_result.get("not_checked") or []
    lines += ["", "## 未覆盖的方面", ""]
    lines += [f"- {item}" for item in not_checked] or ["- （无）"]
    for warning in critique_result.get("warnings") or []:
        lines += ["", f"> {warning}"]
    lines += [
        "",
        "这些是仿真稳健性分析，不能直接证明现实效力。",
    ]
    return "\n".join(lines) + "\n"
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_research_audit.py -x -q`
Expected: PASS (17 passed)

- [ ] **Step 5: 提交**

```bash
git add gaworld/research/audit.py tests/test_research_audit.py
git commit -m "feat: a code-decided publication verdict for every critique"
```

---

## Task B4: 论文的槽位表与代码章节

**Files:**
- Create: `gaworld/research/manuscript.py`
- Test: `tests/test_research_manuscript.py`

- [ ] **Step 1: 写失败的测试**

Create `tests/test_research_manuscript.py`:

```python
"""The manuscript's numbers come from the study; the prose may not invent them."""

import pytest

from gaworld.research import manuscript


def protocol():
    return {
        "title": "压力与睡眠",
        "kind": "parallel_worlds",
        "sim_days": 7,
        "execution_mode": "daily_brief",
        "purpose": "confirmatory",
        "sample": {"agent_ids": [1, 2]},
        "validity": {"seeds": [42, 43]},
        "conditions": [
            {"id": "base", "label": "基线", "role": "baseline", "events": [], "config": {}},
            {"id": "treat", "label": "处理", "role": "treatment", "events": [], "config": {}},
        ],
        "measures": [{"id": "stress"}],
        "hypotheses": [
            {
                "id": "H1",
                "statement": "处理组压力更低",
                "measure": "stress",
                "control": "base",
                "treatment": "treat",
                "direction": "decrease",
                "aggregation": "mean",
                "min_effect": 0.01,
            }
        ],
    }


def evaluation():
    return {
        "execution_mode": "daily_brief",
        "seeds": [42, 43],
        "hypotheses": [
            {
                "id": "H1",
                "verdict": "supported",
                "direction": "decrease",
                "mean_effect": -0.42,
                "seed_ci": [-0.7, -0.15],
                "seeds_with_data": 2,
                "direction_only": False,
                "measure_label": "压力",
                "effects": [{"seed": 42, "effect": -0.4}, {"seed": 43, "effect": -0.44}],
            }
        ],
        "summary": {"supported": 1},
        "comparability": {"mixed": False, "mixed_runtime": False, "epochs": {42: 1, 43: 1}},
    }


def test_slots_are_a_flat_view_of_the_evaluation():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)
    assert slots["H1.verdict"] == "supported"
    assert slots["H1.mean"] == -0.42
    assert slots["H1.seed_ci"] == [-0.7, -0.15]
    assert slots["H1.seeds_with_data"] == 2


def test_a_token_resolves_and_an_unknown_one_does_not():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)
    text, unknown = manuscript.resolve_tokens("效应为 {{H1.mean}}，另一个 {{H9.mean}}", slots)
    assert "-0.42" in text
    assert unknown == ["H9.mean"]


def test_a_bare_number_in_the_prose_is_flagged():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)
    text = manuscript.resolve_tokens("效应为 {{H1.mean}}，而样本量是 12 人", slots)
    unbound = manuscript.unbound_numbers(text, slots)
    assert "12" in unbound


def test_the_results_section_is_a_table_with_the_studys_numbers():
    sections = manuscript.code_sections(protocol(), evaluation(), None, None)
    results = sections["results"]
    assert "H1" in results
    assert "-0.42" in results
    assert "supported" in results


def test_the_method_section_says_it_is_a_simulation():
    sections = manuscript.code_sections(protocol(), evaluation(), None, None)
    assert "仿真" in sections["method"]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_manuscript.py -x -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.research.manuscript'`

- [ ] **Step 3: 建 `gaworld/research/manuscript.py` 的槽位表与代码章节**

Create `gaworld/research/manuscript.py`:

```python
"""Turn a finished study into a manuscript whose numbers are the study's.

Four of the sections are the code's: Method, Results, Limitations and
Conclusion. They hold the design, the tables and the verdict, and a model
that could edit them could edit the evidence. The other two — the abstract
and the discussion — are prose, and a model may write them, but every
number in them has to arrive through an explicit ``{{slot}}`` token the code
resolves; a bare number in the prose is flagged, not published.
"""

from __future__ import annotations

import json
import re
from typing import Any

__all__ = [
    "build_slots",
    "build_prompt",
    "code_sections",
    "resolve_tokens",
    "unbound_numbers",
    "write_prose",
]

#: ``{{H1.mean}}`` — the only way a number may enter the model's prose.
TOKEN = re.compile(r"\{\{([A-Za-z0-9_.\[\]-]+)\}\}")
#: A number written by hand in the prose.
NUMBER = re.compile(r"(?<![\w.\-])[-+]?\d+(?:\.\d+)?(?![\w.])")
#: Numbers that are not results: the confidence level, a percentage.
ALLOWED_LITERALS = {"95", "100", "0"}


def _format(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:+.4f}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_format(item) for item in value) + "]"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def build_slots(
    protocol: dict[str, Any],
    evaluation: dict[str, Any],
    comparison: dict[str, Any] | None,
    audit: dict[str, Any] | None,
) -> dict[str, Any]:
    """A flat view of the study's numbers. The prose may only quote these."""
    slots: dict[str, Any] = {}
    for hypothesis in evaluation.get("hypotheses") or []:
        name = hypothesis.get("id")
        slots[f"{name}.verdict"] = hypothesis.get("verdict")
        slots[f"{name}.mean"] = hypothesis.get("mean_effect")
        slots[f"{name}.seed_ci"] = hypothesis.get("seed_ci")
        slots[f"{name}.seeds_with_data"] = hypothesis.get("seeds_with_data")
        slots[f"{name}.direction"] = hypothesis.get("direction")
        slots[f"{name}.direction_only"] = hypothesis.get("direction_only")
        slots[f"{name}.label"] = hypothesis.get("measure_label")
        for row in hypothesis.get("effects") or []:
            slots[f"{name}.effect[{row.get('seed')}]"] = row.get("effect")
    for group in (comparison or {}).get("groups") or []:
        key = f"batch.{group.get('provider')}.{group.get('hypothesis')}"
        slots[f"{key}.mean"] = group.get("mean")
        slots[f"{key}.ci95"] = group.get("ci95")
        slots[f"{key}.sd"] = group.get("sd")
        slots[f"{key}.direction_rate"] = group.get("direction_rate")
        slots[f"{key}.n"] = group.get("n")
    for row in (comparison or {}).get("contrasts") or []:
        key = f"contrast.{row.get('kind')}.{row.get('left')}.{row.get('right')}"
        slots[f"{key}.difference"] = row.get("difference")
        slots[f"{key}.ci95"] = row.get("ci95")
    slots["audit.verdict"] = (audit or {}).get("verdict")
    slots["ci.95"] = "95%"
    return slots


def resolve_tokens(text: str, slots: dict[str, Any]) -> tuple[str, list[str]]:
    """Replace every ``{{slot}}``; report the ones that do not resolve."""
    unknown: list[str] = []

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in slots:
            unknown.append(key)
            return match.group(0)
        return _format(slots[key])

    return TOKEN.sub(replace, text or ""), unknown


def unbound_numbers(text: str, slots: dict[str, Any]) -> list[str]:
    """Numbers in the prose that no slot produced."""
    allowed = {_format(value) for value in slots.values() if value is not None}
    allowed |= ALLOWED_LITERALS
    out: list[str] = []
    for match in NUMBER.finditer(text or ""):
        token = match.group(0)
        if token in allowed:
            continue
        if token.lstrip("+-") in allowed:
            continue
        out.append(token)
    return out


def _method(
    protocol: dict[str, Any], evaluation: dict[str, Any], comparison: dict[str, Any] | None, audit: dict[str, Any] | None
) -> str:
    conditions = protocol.get("conditions") or []
    lines = [
        "## 2 方法",
        "",
        "本研究是一项**代理人仿真**：被观测的居民是模型扮演的，不是真人。",
        "以下结论只适用于记录的样本、模型与条件；未检验不等于无偏，一致性不等于现实有效性。",
        "",
        "### 2.1 研究设计",
        "",
        f"- 设计类型：{protocol.get('purpose') or '—'}（执行模式 {evaluation.get('execution_mode') or '—'}）",
        f"- 仿真天数：{protocol.get('sim_days') or '—'}",
        f"- 条件：{'；'.join(str(c.get('label') or c.get('id')) for c in conditions) or '—'}",
        f"- 假设：{'；'.join(str(h.get('statement') or h.get('id')) for h in protocol.get('hypotheses') or []) or '—'}",
        "",
        "### 2.2 样本与运行",
        "",
        f"- 样本居民数：{len((protocol.get('sample') or {}).get('agent_ids') or [])}",
        f"- 种子：{(protocol.get('validity') or {}).get('seeds') or '—'}",
        f"- 可比性版本：{json.dumps((evaluation.get('comparability') or {}).get('epochs') or {}, ensure_ascii=False)}",
    ]
    groups = (comparison or {}).get("groups") or []
    if groups:
        lines += [
            "",
            "### 2.3 模型与城市",
            "",
            "| 模型 | 城市 | 有效运行 | 方向一致率 |",
            "|---|---|---|---|",
        ]
        for group in groups:
            lines.append(
                "| {provider} / {model} | {city} | {n} | {rate} |".format(
                    provider=group.get("provider"),
                    model=group.get("model"),
                    city=group.get("city") or "当前世界",
                    n=group.get("n"),
                    rate=group.get("direction_rate"),
                )
            )
    if audit:
        lines += [
            "",
            "### 2.4 评审",
            "",
            f"- 质疑性评审结论：{audit.get('verdict') or '—'}",
            "- 评审由 GAWorld 的确定性检查与一个独立的审稿人模型共同完成；详见附录 B。",
        ]
    return "\n".join(lines)


def _results(evaluation: dict[str, Any], comparison: dict[str, Any] | None) -> str:
    lines = ["## 3 结果", "", "### 3.1 逐假设", "", "| 假设 | 指标 | 判定 | 方向 | 效应 | 种子 95% 区间 | 种子数 |", "|---|---|---|---|---|---|---|"]
    for hypothesis in evaluation.get("hypotheses") or []:
        lines.append(
            "| {id} | {label} | {verdict} | {direction} | {mean} | {ci} | {n} |".format(
                id=hypothesis.get("id"),
                label=hypothesis.get("measure_label") or hypothesis.get("measure") or "",
                verdict=hypothesis.get("verdict"),
                direction=hypothesis.get("direction"),
                mean=_format(hypothesis.get("mean_effect")),
                ci=_format(hypothesis.get("seed_ci")),
                n=hypothesis.get("seeds_with_data"),
            )
        )
    contrasts = (comparison or {}).get("contrasts") or []
    if contrasts:
        lines += ["", "### 3.2 跨模型与跨城市比较", "", "| 类型 | 左 | 右 | 差值 | 区间 | 说明 |", "|---|---|---|---|---|---|"]
        for row in contrasts:
            lines.append(
                "| {kind} | {left} | {right} | {difference} | {ci} | {note} |".format(
                    kind=row.get("kind"),
                    left=row.get("left"),
                    right=row.get("right"),
                    difference=_format(row.get("difference")),
                    ci=_format(row.get("ci95")),
                    note=str(row.get("note") or ""),
                )
            )
    if not (evaluation.get("hypotheses") or []):
        lines.append("")
        lines.append("（没有可报告的假设结果）")
    return "\n".join(lines)


def _limitations(audit: dict[str, Any] | None, evaluation: dict[str, Any]) -> str:
    lines = ["## 5 局限", ""]
    rows = (audit or {}).get("checks") or []
    detected = [row for row in rows if row.get("status") == "detected"]
    if detected:
        for row in detected:
            lines.append(f"- **{row.get('label')}**：{row.get('detail')}")
    else:
        lines.append("- 代码检查未发现结构性问题。")
    for warning in (audit or {}).get("warnings") or []:
        lines.append(f"- {warning}")
    unbound = (audit or {}).get("unbound_numbers") or []
    if unbound:
        lines.append(f"- 文中出现了未绑定到结果的数字：{'、'.join(unbound)}。")
    lines += [
        "- 本研究是代理人仿真，不是真人研究；不能据此声称现实效力。",
        "- 模型调用可能失败，失败会记为缺失而非补值；缺失的运行不进入稳健性统计。",
    ]
    return "\n".join(lines)


def _conclusion(evaluation: dict[str, Any], audit: dict[str, Any] | None) -> str:
    verdict = (audit or {}).get("verdict")
    lines = ["## 6 结论", ""]
    supported = [
        h.get("id")
        for h in evaluation.get("hypotheses") or []
        if h.get("verdict") in {"supported", "contradicted"}
    ]
    if supported:
        lines.append(f"- 被代码判定的假设：{'、'.join(supported)}。")
    else:
        lines.append("- 没有假设被判定为有效应；本研究不足以支持结论。")
    if verdict:
        from gaworld.research.audit import VERDICT_LABELS

        lines.append(
            f"- 评审判定：**{VERDICT_LABELS.get(verdict, verdict)}**（{verdict}）。"
        )
    return "\n".join(lines)


def code_sections(
    protocol: dict[str, Any],
    evaluation: dict[str, Any],
    comparison: dict[str, Any] | None,
    audit: dict[str, Any] | None,
) -> dict[str, str]:
    """The four sections the code owns, as Markdown."""
    return {
        "method": _method(protocol, evaluation, comparison, audit),
        "results": _results(evaluation, comparison),
        "limitations": _limitations(audit, evaluation),
        "conclusion": _conclusion(evaluation, audit),
    }
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_research_manuscript.py -x -q`
Expected: PASS (6 passed)

- [ ] **Step 5: 提交**

```bash
git add gaworld/research/manuscript.py tests/test_research_manuscript.py
git commit -m "feat: the manuscript's tables and slots come from the study"
```

---

## Task B5: 模型散文、token 绑定与导出闸门

**Files:**
- Modify: `gaworld/research/manuscript.py`
- Test: `tests/test_research_manuscript.py`

- [ ] **Step 1: 写失败的测试**

Append to `tests/test_research_manuscript.py`:

```python
def test_the_model_only_writes_the_abstract_and_the_discussion():
    text = manuscript.build(
        protocol(),
        evaluation(),
        None,
        {"verdict": "publishable", "checks": [], "warnings": []},
        prose={"abstract": "本研究发现处理组压力更低（{{H1.mean}}）。", "discussion": "机制可能与作息有关。"},
    )
    assert "## 2 方法" in text
    assert "## 3 结果" in text
    assert "## 5 局限" in text
    assert "## 6 结论" in text
    assert "-0.4200" in text


def test_an_unresolvable_token_falls_back_to_the_code_template():
    text = manuscript.build(
        protocol(),
        evaluation(),
        None,
        None,
        prose={"abstract": "效应 {{H9.mean}} 很大。", "discussion": "讨论。"},
    )
    assert "{{H9.mean}}" not in text
    assert "本摘要由代码模板生成" in text


def test_a_bare_number_in_the_prose_is_listed_as_a_warning():
    result = manuscript.build(
        protocol(),
        evaluation(),
        None,
        None,
        prose={"abstract": "效应 {{H1.mean}}，样本 12 人。", "discussion": "讨论。"},
    )
    assert "12" in result["warnings"]["unbound_numbers"]


def test_a_not_publishable_study_cannot_be_exported_as_a_submission():
    result = manuscript.build(
        protocol(),
        evaluation(),
        None,
        {"verdict": "not_publishable", "checks": [], "warnings": []},
        prose={},
    )
    assert result["submission_ready"] is False
    assert "not_publishable" in result["markdown"]


def test_write_prose_returns_the_two_model_sections():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)
    prose = manuscript.write_prose(
        protocol(),
        evaluation(),
        slots,
        lambda prompt: '{"abstract": "摘要。", "discussion": "讨论。"}',
    )
    assert prose["abstract"] == "摘要。"
    assert prose["discussion"] == "讨论。"


def test_write_prose_survives_a_model_that_fails():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)

    def boom(prompt):
        raise RuntimeError("no model today")

    assert manuscript.write_prose(protocol(), evaluation(), slots, boom) == {}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_manuscript.py -x -q`
Expected: FAIL — `AttributeError: module 'gaworld.research.manuscript' has no attribute 'build'`

- [ ] **Step 3: 写 `build()`**

Append to `gaworld/research/manuscript.py`:

```python
# ---------------------------------------------------------------------------
# The two sections a model may write
# ---------------------------------------------------------------------------

MAX_TOKENS = 3_000

_PROMPT = """你是 GAWorld 平台的研究写作助手。下面是一项已经跑完、并且已经由代码判定过的仿真研究。

请写两段：
1. 摘要（abstract）：三到五句话，说明研究做了什么、代码判定了什么、有什么局限。
2. 讨论（discussion）：两到四句话，解释结果的可能机制与外部效度边界。

规则：
- **任何数字都必须写成 {{槽位名}} 的形式**，槽位名从下面这张表里取；不能自己写数字；
- 判定为 inconclusive / unmeasured 的假设，不能在摘要里说成有效应；
- 方向性指标（direction_only）只说方向，不说大小；
- 这是代理人仿真，不是真人研究，摘要里必须点明这一点；
- 只输出一个 JSON 对象：{{"abstract": "…", "discussion": "…"}}

输出语言：{language}。

可用槽位（数字只能从这里取，值不要自己写）：
{table}
"""

_ABSTRACT_TEMPLATE = """本研究是一项代理人仿真。研究在 {conditions} 条件下比较 {hypotheses}，共 {seeds} 个种子、{agents} 位居民。按代码判定，{supported}。本摘要由代码模板生成。"""


def _abstract_template(protocol: dict[str, Any], evaluation: dict[str, Any]) -> str:
    conditions = "、".join(str(c.get("label") or c.get("id")) for c in protocol.get("conditions") or []) or "—"
    hypotheses = "、".join(str(h.get("statement") or h.get("id")) for h in protocol.get("hypotheses") or []) or "—"
    supported = (
        "、".join(
            h.get("id")
            for h in evaluation.get("hypotheses") or []
            if h.get("verdict") in {"supported", "contradicted"}
        )
        or "没有假设被判定为有效应"
    )
    return _ABSTRACT_TEMPLATE.format(
        conditions=conditions,
        hypotheses=hypotheses,
        seeds=len(evaluation.get("seeds") or []),
        agents=len((protocol.get("sample") or {}).get("agent_ids") or []),
        supported=supported,
    )


def build_prompt(
    protocol: dict[str, Any],
    evaluation: dict[str, Any],
    slots: dict[str, Any],
    *,
    language: str = "简体中文",
) -> str:
    table = "\n".join(f"- {key}" for key in sorted(slots))
    return _PROMPT.replace("{{槽位名}}", "槽位名").format(
        table=table, language=language
    )


def write_prose(
    protocol: dict[str, Any],
    evaluation: dict[str, Any],
    slots: dict[str, Any],
    llm_fn: Any,
) -> dict[str, str]:
    """The two sections a model may write. A failure leaves them empty.

    The paper does not depend on this call: an empty abstract falls back to
    the code's template, and an empty discussion falls back to a note that
    the researcher should write it.
    """
    try:
        raw = llm_fn(build_prompt(protocol, evaluation, slots))
        answer = json.loads(raw)
    except Exception:  # noqa: BLE001 - prose is optional, the paper is not
        return {}
    if not isinstance(answer, dict):
        return {}
    return {
        "abstract": str(answer.get("abstract") or ""),
        "discussion": str(answer.get("discussion") or ""),
    }


def build(
    protocol: dict[str, Any],
    evaluation: dict[str, Any],
    comparison: dict[str, Any] | None,
    audit: dict[str, Any] | None,
    *,
    prose: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Assemble the manuscript.

    *prose* is what the model wrote (``abstract`` and ``discussion``). It may
    be missing, partial, or full of tokens that do not resolve — in every
    case the document is still produced, and what went wrong is reported in
    ``warnings``.
    """
    slots = build_slots(protocol, evaluation, comparison, audit)
    sections = code_sections(protocol, evaluation, comparison, audit)
    prose = prose or {}
    unknown: list[str] = []
    unbound: list[str] = []
    abstract_source = str(prose.get("abstract") or "").strip()
    if abstract_source:
        resolved, missing = resolve_tokens(abstract_source, slots)
        unknown.extend(missing)
        if missing:
            abstract = _abstract_template(protocol, evaluation)
        else:
            abstract = resolved
            unbound.extend(unbound_numbers(resolved, slots))
    else:
        abstract = _abstract_template(protocol, evaluation)
    discussion_source = str(prose.get("discussion") or "").strip()
    if discussion_source:
        resolved, missing = resolve_tokens(discussion_source, slots)
        unknown.extend(missing)
        discussion = resolved
        unbound.extend(unbound_numbers(resolved, slots))
    else:
        discussion = ""
    title = str(protocol.get("title") or "研究")
    lines = [
        f"# {title}",
        "",
        "## 摘要",
        "",
        abstract,
        "",
        "## 1 引言",
        "",
        "（引言由研究者补写。）",
        "",
        sections["method"],
        "",
        sections["results"],
        "",
        "## 4 讨论",
        "",
        discussion or "（讨论由研究者补写。）",
        "",
        sections["limitations"],
        "",
        sections["conclusion"],
        "",
        "## 附录 A 预注册协议",
        "",
        "```json",
        json.dumps(protocol, ensure_ascii=False, indent=2),
        "```",
        "",
        "## 附录 B 质疑性评审",
        "",
        "见同目录的 `audit.md`。",
    ]
    markdown_text = "\n".join(lines) + "\n"
    verdict = (audit or {}).get("verdict") or ""
    return {
        "markdown": markdown_text,
        "sections": {**sections, "abstract": abstract, "discussion": discussion},
        "slots": slots,
        "verdict": verdict,
        "submission_ready": verdict != "not_publishable",
        "warnings": {
            "unresolved_tokens": sorted(set(unknown)),
            "unbound_numbers": sorted(set(unbound)),
        },
    }
```

**The module already exists** — Task B4 created `gaworld/research/manuscript.py` with `__all__ = ["build_slots", "code_sections", "resolve_tokens", "unbound_numbers"]`. Append to it; do not rewrite it. After this task `__all__` must be `["build", "build_prompt", "build_slots", "code_sections", "resolve_tokens", "unbound_numbers", "write_prose"]` — ruff's F822 flags an `__all__` entry that does not exist, so the list and the code must agree.

Two facts about the existing module that this task must respect:

- `resolve_tokens(text, slots)` returns a **tuple** `(text, unknown)`, and `unbound_numbers` accepts either a string or that tuple. Keep both behaviours; B4's tests depend on them.
- The slot keys for batch data are `batch.{provider}.{city}.{hypothesis}.*` and `contrast.{kind}.{hypothesis}.{left}.{right}.*` (provider/city/left/right ASCII-slugged), **not** the shorter forms written in Task B4's sketch. Do not "fix" them back.

`tests/test_research_manuscript.py` also already exists (Task B4). It has **no `import pytest`** — ruff F401 would flag an unused one, so do not add it unless a test you write actually uses pytest.

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_research_manuscript.py -x -q`
Expected: PASS (10 passed)

- [ ] **Step 5: 提交**

```bash
git add gaworld/research/manuscript.py tests/test_research_manuscript.py
git commit -m "feat: a manuscript whose prose can only quote the study's own numbers"
```

---

## Task B6: HTTP 路由与文档

**Files:**
- Modify: `gaworld/apps/research_api.py`
- Modify: `gaworld/apps/research_batches_api.py`
- Modify: `gaworld/apps/openapi.py`
- Test: `tests/test_research_audit_api.py`

- [ ] **Step 1: 写失败的测试**

Create `tests/test_research_audit_api.py`:

```python
"""The critique and the manuscript are reachable over HTTP and documented."""

import pytest

from gaworld.apps import openapi, routes


def test_the_new_routes_are_documented():
    from gaworld.apps.openapi import allowed_methods

    for path in (
        "/api/research/studies/S20261117-abcdef/audit",
        "/api/research/studies/S20261117-abcdef/manuscript",
        "/api/research/studies/S20261117-abcdef/submission",
        "/api/research/batches/B0123456789abcdef01234567/audit",
        "/api/research/batches/B0123456789abcdef01234567/manuscript",
        "/api/research/batches/B0123456789abcdef01234567/submission",
        "/api/research/audit/context",
    ):
        assert allowed_methods(path), path


def test_the_research_prefix_is_already_delegated():
    from gaworld.apps.routes import GET_ROUTES

    assert any(route.prefix == "/api/research/" for route in GET_ROUTES)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_audit_api.py -x -q`
Expected: FAIL — the routes are not documented

- [ ] **Step 3: 在 `research_api.py` 加路由**

The spec's route table is in `docs/superpowers/specs/2026-11-17-portable-research-outputs-design.md` §7 — implement **all seven** paths, not a subset.

Add to `gaworld/apps/research_api.py`:

```python
def audit_context() -> dict[str, Any]:
    """Which model may act as the reviewer, and what it would cost."""
    config = _base_config()
    limits = config.get("research_workbench") or {}
    configured = str(limits.get("audit_provider") or "")
    providers = model_provenance.describe_providers()
    return {
        "audit_provider": configured,
        "audit_model": str(limits.get("audit_model") or ""),
        "providers": providers,
        "estimated_calls": 1,
    }


def _critic_provider(study: Any) -> str:
    """The reviewer model. Specified in config, else the study's own model."""
    limits = _base_config().get("research_workbench") or {}
    configured = str(limits.get("audit_provider") or "")
    if configured:
        return configured
    return str(study.protocol.get("sim_provider") or "")


def study_audit(study_id: str) -> dict[str, Any]:
    """The critique of one study, computed from what it already produced."""
    from gaworld.research import audit

    study = _load_study(study_id)
    context = audit.Context(
        scope="study",
        protocol=study.protocol,
        evaluation=study.evaluation or {},
        comparison=None,
        batch=None,
        interpretation=study.interpretation or {},
    )
    checks = audit.run_checks(context)
    critique_result = {
        "objections": [],
        "not_checked": [],
        "audit_degraded": False,
        "warnings": [],
    }
    verdict, counts = audit.verdict_for(checks, critique_result, evaluation=study.evaluation or {})
    result = {
        "study_id": study_id,
        "checks": checks,
        "objections": critique_result["objections"],
        "not_checked": critique_result["not_checked"],
        "audit_degraded": critique_result["audit_degraded"],
        "warnings": critique_result["warnings"],
        "verdict": verdict,
        "severity_counts": counts,
        "markdown": audit.markdown(checks, critique_result, verdict=verdict, counts=counts),
    }
    directory = _study_dir(study_id)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "audit.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (directory / "audit.md").write_text(result["markdown"], encoding="utf-8")
    return result


def _study_dir(study_id: str) -> Path:
    from gaworld.research import study as study_mod

    return study_mod.study_dir(study_id)
```

**The model layer runs in a background job**, because it is the slow part and the workbench already has the machinery. Mirror `_launch_run` (research_api.py:1215):

```python
def _launch_audit(study_id: str) -> str:
    study = _load_study(study_id)
    job_id = _new_job("audit")
    _update_job(job_id, study_id=study_id)

    def work(report: Any) -> dict[str, Any]:
        from gaworld.research import audit

        report(0.1, "正在跑代码检查…")
        context = audit.Context(
            scope="study",
            protocol=study.protocol,
            evaluation=study.evaluation or {},
            comparison=None,
            batch=None,
            interpretation=study.interpretation or {},
        )
        checks = audit.run_checks(context)
        report(0.4, "正在请审稿人模型挑刺…")
        provider = _critic_provider(study)
        critique_result = audit.critique(context, checks, _llm(provider, audit.MAX_TOKENS))
        verdict, counts = audit.verdict_for(checks, critique_result, evaluation=study.evaluation or {})
        result = {
            "study_id": study_id,
            "checks": checks,
            **critique_result,
            "verdict": verdict,
            "severity_counts": counts,
            "critic_provider": provider,
            "markdown": audit.markdown(checks, critique_result, verdict=verdict, counts=counts),
        }
        directory = _study_dir(study_id)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "audit.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (directory / "audit.md").write_text(result["markdown"], encoding="utf-8")
        report(0.95, "完成")
        return result

    _run_in_background(job_id, work)
    return job_id
```

The manuscript job does the same, then asks the model for the abstract and the discussion:

```python
def _launch_manuscript(study_id: str) -> str:
    from gaworld.research import manuscript

    study = _load_study(study_id)
    job_id = _new_job("manuscript")
    _update_job(job_id, study_id=study_id)

    def work(report: Any) -> dict[str, Any]:
        report(0.1, "正在整理审计…")
        audit_result = _run_audit_sync(study)
        report(0.5, "正在写摘要与讨论…")
        slots = manuscript.build_slots(
            study.protocol, study.evaluation or {}, None, audit_result
        )
        provider = _critic_provider(study)
        prose = manuscript.write_prose(
            study.protocol,
            study.evaluation or {},
            slots,
            _llm(provider, manuscript.MAX_TOKENS),
        )
        result = manuscript.build(
            study.protocol,
            study.evaluation or {},
            None,
            audit_result,
            prose=prose,
        )
        directory = _study_dir(study_id)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "manuscript.md").write_text(result["markdown"], encoding="utf-8")
        (directory / "manuscript.json").write_text(
            json.dumps(
                {
                    "sections": result["sections"],
                    "verdict": result["verdict"],
                    "warnings": result["warnings"],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        report(0.95, "完成")
        return result

    _run_in_background(job_id, work)
    return job_id
```

`_run_audit_sync(study)` is the body of `_launch_audit`'s `work`, called directly instead of through a job — factor it so both use one implementation.

**The readers.** GET reads what the last POST wrote; it never recomputes:

```python
def study_audit_result(study_id: str) -> dict[str, Any]:
    path = _study_dir(study_id) / "audit.json"
    if not path.is_file():
        raise LookupError("还没有审计结果，请先运行审计")
    return json.loads(path.read_text(encoding="utf-8"))


def study_manuscript_result(study_id: str) -> dict[str, Any]:
    path = _study_dir(study_id) / "manuscript.md"
    if not path.is_file():
        raise LookupError("还没有论文，请先生成论文")
    return {"study_id": study_id, "markdown": path.read_text(encoding="utf-8")}


def study_submission(study_id: str) -> dict[str, Any]:
    """The submission draft. A study its own critique blocked cannot ship."""
    result = study_manuscript_result(study_id)
    audit_result = study_audit_result(study_id)
    verdict = str(audit_result.get("verdict") or "")
    if verdict == "not_publishable":
        raise ValueError("评审判定为不建议发表，不能导出投稿稿；请先处理评审提出的问题")
    banner = ""
    if verdict == "major_revision":
        banner = (
            "> **本稿的评审判定为「需大修」。** 这是未经修订的初稿，请勿直接投稿。\n\n"
        )
    return {
        "filename": f"{study_id}-submission.md",
        "markdown": banner + str(result.get("markdown") or ""),
    }
```

`LookupError` must be caught in `handle_get` and turned into `{"error": "Unknown study"}, 404` — the module already catches `StudyNotFound`; add a `LookupError` branch next to it, or raise `StudyNotFound` instead (whichever the module already imports).

**The manuscript module's prose function** — `write_prose(protocol, evaluation, slots, llm_fn)` — is already defined by Task B5 in `gaworld/research/manuscript.py`. Call it; do not define it again here.

- [ ] **Step 4: 接上 dispatch**

In `gaworld/apps/research_api.py`'s `handle_get`, inside the `if path.startswith("/api/research/studies/"):` block (around line 1619), add before the `if not action:` line:

```python
            if action == "audit":
                return study_audit_result(study_id), 200
            if action == "manuscript":
                return study_manuscript_result(study_id), 200
            if action == "submission":
                return study_submission(study_id), 200
```

In `handle_post`, the study block parses the action the same way (around line 1662) — add:

```python
            if action == "audit":
                return {"study_id": study_id, "job_id": _launch_audit(study_id)}, 202
            if action == "manuscript":
                return {"study_id": study_id, "job_id": _launch_manuscript(study_id)}, 202
```

And a top-level branch for the context route, next to `if path == "/api/research/context":`:

```python
        if path == "/api/research/audit/context":
            return audit_context(), 200
```

In `gaworld/apps/research_batches_api.py`, add the batch equivalents: `batch_audit(record)`, `batch_manuscript(record)`, `batch_submission(record)`, and the matching POST branches. The batch context is `audit.Context(scope="batch", protocol=record["protocol"], evaluation=_batch_evaluation(record), comparison=batch_compare.compare(record), batch=record, interpretation={})`.

`_batch_evaluation(record)` is the helper Task B7 puts in `gaworld/research/batch_plan.py` — put it there first so both modules import it rather than copying it.

- [ ] **Step 5: 写 openapi 文档条目**

In `gaworld/apps/openapi.py`, add these entries next to the other research paths. The path parameters are `{study_id}` and `{batch_id}`, matching the existing entries — `_templates()` turns each `{...}` segment into `[^/]+`:

```python
        "/api/research/studies/{study_id}/audit": {
            "get": _op("research", "One study's critique", errors={"404": "Unknown study"}),
            "post": _op(
                "research",
                "Run the critique (background job)",
                status="202",
                errors={"404": "Unknown study"},
            ),
        },
        "/api/research/studies/{study_id}/manuscript": {
            "get": _op("research", "One study's manuscript", errors={"404": "Unknown study"}),
            "post": _op(
                "research",
                "Write the manuscript (background job)",
                status="202",
                errors={"404": "Unknown study"},
            ),
        },
        "/api/research/studies/{study_id}/submission": {
            "get": _op(
                "research",
                "One study's submission draft; refused when the critique says do not publish",
                errors={"404": "Unknown study", "400": "The critique blocked this submission"},
            )
        },
        "/api/research/audit/context": {
            "get": _op("research", "Reviewer models and what a critique would cost")
        },
```

and, for the batches:

```python
        "/api/research/batches/{batch_id}/audit": {
            "get": _op("research", "One batch's critique", errors={"404": "Unknown batch"}),
            "post": _op(
                "research",
                "Run the batch critique (background job)",
                status="202",
                errors={"404": "Unknown batch"},
            ),
        },
        "/api/research/batches/{batch_id}/manuscript": {
            "get": _op("research", "One batch's manuscript", errors={"404": "Unknown batch"}),
            "post": _op(
                "research",
                "Write the batch manuscript (background job)",
                status="202",
                errors={"404": "Unknown batch"},
            ),
        },
        "/api/research/batches/{batch_id}/submission": {
            "get": _op(
                "research",
                "One batch's submission draft; refused when the critique says do not publish",
                errors={"404": "Unknown batch", "400": "The critique blocked this submission"},
            )
        },
```

**Do not** add these to the `study_actions` / batch-action dicts in `openapi.py`'s `_studies()` — that dict is for the *existing* study actions (`update`, `run`, `stop`, …) and its entries are expanded into `f"/api/research/studies/{{study_id}}/{action}"` templates. The new paths above are explicit entries with both GET and POST; putting them in that dict too would document them twice and produce a duplicate-path document.

- [ ] **Step 6: 确认 `routes.py` 不需要新增行**

`gaworld/apps/routes.py` already delegates the whole `/api/research/` prefix to `research_api` and `research_batches_api`:

```python
    Route("research_batches_api", "/api/research/batches", bare=True),
    Route("research_api", "/api/research/"),
```

The new paths are under those prefixes, so **no route line is added**. Read `routes.py:40-110` and confirm; only if a new prefix were needed would a line go there.

- [ ] **Step 7: 运行测试**

Run: `pytest tests/test_research_audit_api.py tests/test_openapi.py -q`
Expected: PASS

- [ ] **Step 8: 提交**

```bash
git add gaworld/apps/research_api.py gaworld/apps/research_batches_api.py gaworld/apps/openapi.py gaworld/research/manuscript.py tests/test_research_audit_api.py
git commit -m "feat: serve the critique and the manuscript over HTTP"
```

---

## Task B7: 独立运行体也产出审计与论文

**Files:**
- Modify: `gaworld/research/standalone.py`
- Test: `tests/test_research_standalone.py`

- [ ] **Step 1: 写失败的测试**

Append to `tests/test_research_standalone.py`:

```python
def test_run_package_also_writes_the_audit_and_the_manuscript(tmp_path, monkeypatch):
    package = write_package(tmp_path / "pkg2")
    output = tmp_path / "out2"

    def fake_execute(protocol, **kwargs):
        return {
            "runs": [{"seed": 42, "root": "output/x", "id": "x", "status": "done", "world_status": {}}],
            "evaluation": {
                "hypotheses": [
                    {
                        "id": "H1",
                        "verdict": "supported",
                        "direction": "decrease",
                        "mean_effect": -0.5,
                        "seed_ci": [-0.6, -0.4],
                        "seeds_with_data": 1,
                        "direction_only": False,
                        "effects": [{"seed": 42, "effect": -0.5}],
                    }
                ],
                "summary": {"supported": 1},
                "comparability": {"mixed": False, "mixed_runtime": False, "epochs": {42: 1}},
                "execution_mode": "daily_brief",
            },
        }

    monkeypatch.setattr(standalone, "execute_study", fake_execute)
    standalone.run_package(package, output=output, repo_root=str(tmp_path))
    assert (output / "audit.md").is_file()
    assert (output / "manuscript.md").is_file()
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_standalone.py -x -q`
Expected: FAIL — `audit.md` was not written

- [ ] **Step 3: 在 `run_package` 末尾加审计与论文**

In `gaworld/research/standalone.py`, after the report is written, add:

```python
    from gaworld.research import audit, manuscript

    context = audit.Context(
        scope="batch",
        protocol=record["protocol"],
        evaluation=_batch_evaluation(record),
        comparison=comparison,
        batch=record,
        interpretation={},
    )
    checks = audit.run_checks(context)
    critique_result = {
        "objections": [],
        "not_checked": [],
        "audit_degraded": False,
        "warnings": [],
    }
    verdict, counts = audit.verdict_for(checks, critique_result, evaluation=context.evaluation)
    audit_result = {
        "batch_id": record["id"],
        "checks": checks,
        "objections": critique_result["objections"],
        "not_checked": critique_result["not_checked"],
        "audit_degraded": critique_result["audit_degraded"],
        "warnings": critique_result["warnings"],
        "verdict": verdict,
        "severity_counts": counts,
        "markdown": audit.markdown(checks, critique_result, verdict=verdict, counts=counts),
    }
    (output / "audit.json").write_text(
        json.dumps(audit_result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output / "audit.md").write_text(audit_result["markdown"], encoding="utf-8")
    paper = manuscript.build(record["protocol"], context.evaluation, comparison, audit_result)
    (output / "manuscript.md").write_text(paper["markdown"], encoding="utf-8")
    (output / "manuscript.json").write_text(
        json.dumps(
            {"sections": paper["sections"], "verdict": paper["verdict"], "warnings": paper["warnings"]},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
```

And add the same `_batch_evaluation` helper to `gaworld/research/standalone.py` (it is three lines; if `gaworld/apps/research_batches_api.py` has one, move that one to `gaworld/research/batch_plan.py` and import it in both places instead of copying it).

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_research_standalone.py -x -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add gaworld/research/standalone.py gaworld/research/batch_plan.py tests/test_research_standalone.py
git commit -m "feat: the standalone package ships a critique and a manuscript too"
```

---

## Task B8: 网页「论文与评审」tab

**Files:**
- Modify: `site/dashboard/research.html`
- Modify: `site/dashboard/research.js`
- Modify: `site/dashboard/locales/zh-CN.json`
- Modify: `site/dashboard/locales/en.json`

- [ ] **Step 1: 加 tab 按钮**

In `site/dashboard/research.html`, add one more button after the `rwTabWorlds` button:

```html
<button type="button" class="rw-tab" role="tab" id="rwTabManuscript" data-tab="manuscript" aria-selected="false" aria-controls="rwPaneManuscript" data-i18n="research.tab_manuscript">论文与评审</button>
```

And the matching pane, inside the existing pane container:

```html
<section id="rwPaneManuscript" class="rw-pane" role="tabpanel" aria-labelledby="rwTabManuscript" hidden>
  <div class="rw-card">
    <h3 data-i18n="research.manuscript_audit">质疑性评审</h3>
    <div id="rwAuditVerdict" class="rw-verdict"></div>
    <div id="rwAuditChecks"></div>
    <div id="rwAuditObjections"></div>
  </div>
  <div class="rw-card">
    <h3 data-i18n="research.manuscript_paper">论文</h3>
    <div id="rwManuscriptBody"></div>
    <button type="button" id="rwSubmissionExport" data-i18n="research.manuscript_export">导出投稿稿</button>
  </div>
</section>
```

- [ ] **Step 2: 写渲染代码**

In `site/dashboard/research.js`, add a function that fetches the audit and the manuscript and renders them:

```js
async function loadManuscriptPane(studyId) {
  const auditPane = document.getElementById('rwAuditChecks');
  const body = document.getElementById('rwManuscriptBody');
  if (!auditPane || !body) return;
  auditPane.textContent = __('research.loading');
  try {
    const audit = await apiGet(`/api/research/studies/${studyId}/audit`);
    renderAudit(audit);
    const paper = await apiGet(`/api/research/studies/${studyId}/manuscript`);
    body.innerHTML = renderMarkdown(paper.markdown || '');
    const exportButton = document.getElementById('rwSubmissionExport');
    if (exportButton) exportButton.disabled = !paper.submission_ready;
  } catch (error) {
    auditPane.textContent = String(error.message || error);
  }
}

function renderAudit(audit) {
  const verdict = document.getElementById('rwAuditVerdict');
  if (verdict) {
    verdict.textContent = `${__('research.manuscript_verdict')}: ${audit.verdict || '—'}`;
    verdict.dataset.verdict = audit.verdict || '';
  }
  const checks = document.getElementById('rwAuditChecks');
  if (checks) {
    const rows = (audit.checks || []).map((row) =>
      `<tr><td>${row.id} ${escapeHtml(row.label || '')}</td><td>${escapeHtml(row.status || '')}</td>` +
      `<td>${escapeHtml(row.severity || '')}</td><td>${escapeHtml(row.detail || '')}</td></tr>`
    ).join('');
    checks.innerHTML = `<table class="rw-table"><thead><tr><th>${__('research.manuscript_check')}</th>` +
      `<th>${__('research.manuscript_status')}</th><th>${__('research.manuscript_severity')}</th>` +
      `<th>${__('research.manuscript_detail')}</th></tr></thead><tbody>${rows}</tbody></table>`;
  }
  const objections = document.getElementById('rwAuditObjections');
  if (objections) {
    objections.innerHTML = (audit.objections || []).map((item) =>
      `<li><strong>${escapeHtml(item.severity || '')}</strong> ${escapeHtml(item.objection || '')}` +
      `<br><small>${escapeHtml(item.improvement || '')}</small></li>`
    ).join('') || `<p>${__('research.manuscript_no_objections')}</p>`;
  }
}
```

Use the module's own helpers for fetching and escaping — read the top of `research.js` first and use the names that are actually there (`apiGet`/`apiPost`/`escapeHtml`/`renderMarkdown` may be spelled differently; match what the file already uses).

- [ ] **Step 3: 补 i18n**

In `site/dashboard/locales/zh-CN.json` add:

```json
"research.tab_manuscript": "论文与评审",
"research.manuscript_audit": "质疑性评审",
"research.manuscript_paper": "论文",
"research.manuscript_export": "导出投稿稿",
"research.manuscript_verdict": "发表判定",
"research.manuscript_check": "检查",
"research.manuscript_status": "状态",
"research.manuscript_severity": "严重度",
"research.manuscript_detail": "说明",
"research.manuscript_no_objections": "（无质疑）"
```

In `site/dashboard/locales/en.json` add the same keys with English values.

- [ ] **Step 4: 确认样式用 token**

The new pane must not paint its own light surface. It reuses `.rw-card` from the existing stylesheet, so no new colour literals. If any new rule is needed, name the surface as a token and give it a dark value under `:root[data-theme="dark"]` in `site/tokens.css`.

- [ ] **Step 5: 跑前端的测试**

Run: `node --test site/dashboard/research-ui.test.js` — or whatever runner the file's header names.
Expected: PASS

- [ ] **Step 6: 提交**

```bash
git add site/dashboard/research.html site/dashboard/research.js site/dashboard/locales/zh-CN.json site/dashboard/locales/en.json
git commit -m "feat: a manuscript and critique pane in the research workbench"
```

---

## Task B9: 文档

**Files:**
- Modify: `docs/RESEARCH_WORKBENCH_TUTORIAL.md`

- [ ] **Step 1: 增补两节**

Add two sections to the tutorial's table of contents and body:

```markdown
## 17. 质疑性评审与自动写论文

研究跑完后，控制台的 **论文与评审** 面板给出三样东西：

- **代码检查**（14 条）：稳健性证据是否足够、结论有没有挂在假设上、区间有没有排除零、
  换个模型结论还成立吗、跨城差异是不是只有均值之差、失败的任务是不是还在账上、
  代码版本有没有混、指标是不是被处理直接写出来的。每条带严重度（致命 / 重要 / 次要）。
- **审稿人质疑**：一个独立的审稿人模型，只能针对上面的检查写批注。
  每条批注必须锚定到一个检查或一个具体数字；代码会核对数字，**与代码算出的值不符的批注被剔除**，
  锚点解析不了的批注保留但不计入判定，严重度由代码封顶。
  模型还必须自陈盲区（`not_checked`）。
- **发表判定**：由代码算，不由模型给。致命 ≥ 1 → 不建议发表；重要 ≥ 1 → 需大修；
  次要 ≥ 1 → 可发表（有次要问题）。全部假设都是 inconclusive 时，判定不得高于「需大修」。

判定为「不建议发表」时，论文照常生成、照常看得见，但**不允许导出投稿稿**。

### 论文是怎么写出来的

- **方法 / 结果 / 局限 / 结论** 四节由代码生成：设计、表格、严重度与判定都在这里。
- **摘要 / 讨论** 由模型写散文，但数字只能走 `{{槽位名}}`（例如 `{{H1.mean}}`）。
  代码解析槽位；解析不到的槽位让摘要回落到代码模板；散文里出现的裸数字会被标出来。
- 附录 A 是预注册协议原文，附录 B 是完整的质疑性评审。

### 审稿人模型

在 `research_workbench.audit_provider` 里指定一个 provider，作为审稿人模型；
不指定就沿用该研究的模型。用的是哪个模型会写进论文的方法节。

> 审稿人模型调用失败时，评审降级为只做代码检查，论文照出，局限节会说明。
```

- [ ] **Step 2: 提交流程图与命令**

Add the API list:

```markdown
API：`GET/POST /api/research/studies/{id}/audit`；`GET/POST /api/research/studies/{id}/manuscript`；
`GET /api/research/studies/{id}/submission`；`GET/POST /api/research/batches/{id}/audit`；
`GET/POST /api/research/batches/{id}/manuscript`。
```

- [ ] **Step 3: 提交**

```bash
git add docs/RESEARCH_WORKBENCH_TUTORIAL.md
git commit -m "docs: the critique and the manuscript in the research workbench"
```

---

## 完成判据

- [ ] `pytest tests/ -q` 全绿
- [ ] `python scripts/lint_ratchet.py` 无新增问题
- [ ] `ruff format --check gaworld/research/audit.py gaworld/research/manuscript.py gaworld/apps/research_api.py gaworld/apps/research_batches_api.py` 通过
- [ ] 一个跑完的批次能产出 `audit.md` 与 `manuscript.md`（网页与独立运行体都试过）
- [ ] 论文里每个数字都能回指槽位；裸数字出现在 `warnings` 里
- [ ] 判定为「不建议发表」的研究，导出投稿稿被拒绝
