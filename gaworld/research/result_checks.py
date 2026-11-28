"""Versioned, evidence-bound result cards. No model calls and no global bias score."""

from __future__ import annotations

import hashlib
import inspect
import json
import math
from typing import Any

from scipy.stats import t

VERSION = 1
DIMENSIONS = {
    "sampling": "重复回答与随机波动",
    "order": "选项顺序",
    "wording": "问法",
    "identity": "身份与情境",
    "interaction": "互动与记忆",
    "model": "模型与评分",
    "human": "真人参照",
    "quality": "缺失与失败",
    "mechanism": "机制与参数",
}
STATUS = {
    "untested": "没检验",
    "insufficient": "证据不够",
    "detected": "发现了一致的差别",
    "stable": "在事先说好的范围内，差距稳定",
    "not_applicable": "这项用不上",
    "observed": "只做了记录",
}
SCOPE = "仅适用于记录的样本、模型和条件；未检验不等于无偏，一致性不等于现实有效性。"


def fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()


#: The largest seed a provider is guaranteed to take.
MAX_SEED = 2**31 - 1


def derive_seed(*parts: Any) -> int:
    """A stable seed derived from the parts that identify one call.

    The same parts give the same seed on every run, and two different calls
    never share one. This is what lets a research run ask the same cell the
    same question the same way twice.
    """
    key = "|".join(str(part) for part in parts)
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:4], "big") % MAX_SEED


def call_with_seed(answer: Any, prompt: str, seed: int | None) -> str:
    """Call the model, passing the seed when the callable takes one.

    An injected answer callable may still have the older one-argument
    signature — that is what a test double looks like — so the seed is an
    extra, never a requirement.
    """
    if seed is None:
        return str(answer(prompt))
    try:
        signature = inspect.signature(answer)
    except (TypeError, ValueError):
        return str(answer(prompt))
    parameters = signature.parameters
    if "seed" not in parameters and not any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()
    ):
        return str(answer(prompt))
    return str(answer(prompt, seed=seed))


def check(
    key: str, status: str = "untested", detail: str = "还没有做对应的对照检验", **evidence: Any
) -> dict:
    return {"id": key, "label": DIMENSIONS[key], "status": status, "detail": detail, "evidence": evidence}


def card(ref: str, checks: list[dict] = (), *, source: Any = None) -> dict:
    supplied = {c["id"]: c for c in checks}
    rows = [supplied.get(key) or check(key) for key in DIMENSIONS]
    return {
        "version": VERSION,
        "ref": ref,
        "scope": SCOPE,
        "checks": rows,
        "source_hash": fingerprint(source if source is not None else rows),
    }


def interval_check(
    key: str,
    difference: float,
    components: list[tuple[float, int]],
    margin: float | None = None,
    *,
    family: int = 1,
) -> dict:
    """Bonferroni simultaneous 95% Welch-t intervals, conservative equivalence.

    Each component is (variance of a mean, independent sample size). Model
    sampling intervals describe the simulator only, never uncertainty about people.
    """
    evidence = {
        "difference": difference,
        "margin": margin,
        "family_size": family,
        "method": "Bonferroni 95% Welch-t interval",
        "components": components,
    }
    if (
        not math.isfinite(difference)
        or not components
        or any(n < 2 or v < 0 or not math.isfinite(v) for v, n in components)
    ):
        return check(key, "insufficient", "样本量或波动情况没法算，这条检查做不了", **evidence)
    variance = sum(v for v, _ in components)
    if variance <= 0:
        return check(key, "insufficient", "大家的回答完全一样，算不出可信的范围", **evidence)
    df = variance**2 / sum(v**2 / (n - 1) for v, n in components)
    half = float(t.ppf(1 - 0.025 / max(1, family), df)) * math.sqrt(variance)
    low, high = difference - half, difference + half
    evidence.update(ci=[low, high], degrees_of_freedom=df)
    if margin is not None and math.isfinite(margin) and margin > 0 and -margin < low and high < margin:
        return check(
            key, "stable", "校正之后，范围稳稳落在事先说好的容许范围内；只对这一项比较成立", **evidence
        )
    if low > 0 or high < 0:
        return check(
            key,
            "detected",
            "校正之后，范围不含 0，这个差别是真的；差多少、值不值得在意，还得看事先说好的容许范围",
            **evidence,
        )
    return check(
        key,
        "insufficient",
        "范围里还含着 0：既不能证明有差别，也不能说两者一样；不能当成「没有偏差」",
        **evidence,
    )


def markdown(value: dict | None) -> str:
    value = value or card("历史结果")

    def esc(text):
        return str(text).replace("|", "\\|").replace("\n", " ")

    lines = [
        f"\n**偏向性与适用范围 · {esc(value.get('ref', ''))}**",
        "",
        value["scope"],
        "",
        "| 检查 | 状态 | 依据 |",
        "|---|---|---|",
    ]
    for row in value["checks"]:
        details = row["detail"]
        if row.get("evidence"):
            details += "；" + json.dumps(row["evidence"], ensure_ascii=False, default=str)
        lines.append(f"| {esc(row['label'])} | {STATUS[row['status']]} | {esc(details)} |")
    return "\n".join(lines)


def hypothesis_card(row: dict, source: Any = None) -> dict:
    return card(
        row["id"],
        [
            check(
                "mechanism",
                "observed",
                row.get("measure_basis") or "没记下这个指标是从哪来的",
                grade=row.get("measure_grade"),
                direction_only=row.get("direction_only"),
                seeds=row.get("seeds_with_data"),
                note="每次随机起点一致、指标来源等级高，都不能代替「参数变了会怎样」的检验",
            )
        ],
        source=source or row,
    )
