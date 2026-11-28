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

#: ``build_prompt`` / ``write_prose`` — the model's two sections — arrive with
#: the prose task; they are not part of the code's own four sections yet.
__all__ = [
    "build",
    "build_prompt",
    "build_slots",
    "checks_view",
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
#: A slot name has to survive :data:`TOKEN`, which is ASCII only, so a city
#: or a provider that is not ASCII is folded to a slug before it is used.
_SLUG = re.compile(r"[^A-Za-z0-9_-]+")


def _slug(value: Any) -> str:
    """A token-safe name for a city or a provider."""
    text = _SLUG.sub("-", str(value or "")).strip("-")
    return text or "current"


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
    # A group in a batch comparison is one (provider, city, hypothesis, model,
    # mode, epoch) cell; the city is part of its identity, so it is part of
    # the slot name — otherwise two cities of one provider share one slot and
    # one of them loses its numbers.
    for group in (comparison or {}).get("groups") or []:
        key = f"batch.{_slug(group.get('provider'))}.{_slug(group.get('city'))}.{group.get('hypothesis')}"
        slots[f"{key}.mean"] = group.get("mean")
        slots[f"{key}.ci95"] = group.get("ci95")
        slots[f"{key}.sd"] = group.get("sd")
        slots[f"{key}.direction_rate"] = group.get("direction_rate")
        slots[f"{key}.n"] = group.get("n")
    # A contrast is one (kind, hypothesis, left, right) pair.
    for row in (comparison or {}).get("contrasts") or []:
        key = (
            f"contrast.{row.get('kind')}.{row.get('hypothesis')}"
            f".{_slug(row.get('left'))}.{_slug(row.get('right'))}"
        )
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


def unbound_numbers(text: str | tuple[str, list[str]], slots: dict[str, Any]) -> list[str]:
    """Numbers in the prose that no slot produced.

    *text* is the resolved prose. A ``(text, unknown)`` pair straight out of
    :func:`resolve_tokens` is accepted as well, so a caller may hand the
    result over without unpacking it first.
    """
    if isinstance(text, tuple):
        text = text[0]
    allowed = set(ALLOWED_LITERALS)
    for value in slots.values():
        if value is None:
            continue
        formatted = _format(value)
        allowed.add(formatted)
        # A list slot formats to "[-0.7000, -0.1500]": the numbers inside it
        # are the slot's own, so they are bound too.
        allowed.update(match.group(0) for match in NUMBER.finditer(formatted))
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
    protocol: dict[str, Any],
    evaluation: dict[str, Any],
    comparison: dict[str, Any] | None,
    audit: dict[str, Any] | None,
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
    lines = [
        "## 3 结果",
        "",
        "### 3.1 逐假设",
        "",
        "| 假设 | 指标 | 判定 | 方向 | 效应 | 种子 95% 区间 | 种子数 |",
        "|---|---|---|---|---|---|---|",
    ]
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
        lines += [
            "",
            "### 3.2 跨模型与跨城市比较",
            "",
            "| 类型 | 左 | 右 | 差值 | 区间 | 说明 |",
            "|---|---|---|---|---|---|",
        ]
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


def checks_view(audit_result: dict[str, Any]) -> dict[str, Any]:
    """The critique as the manuscript reads it: its check rows, not the card.

    The critique is stored with the whole check card under ``checks`` — the
    card carries its version and the code's own severity counts — while the
    manuscript's limitations section walks the rows themselves. One view, two
    readers: the study's HTTP layer and the standalone package both come
    through here, so a study and a batch are read the same way.
    """
    checks = audit_result.get("checks")
    rows = checks.get("checks") if isinstance(checks, dict) else checks
    return {**audit_result, "checks": rows or []}


def _limitations(audit: dict[str, Any] | None, evaluation: dict[str, Any]) -> str:
    lines = ["## 5 局限", ""]
    rows = (audit or {}).get("checks") or []
    detected = [row for row in rows if row.get("status") == "detected"]
    if detected:
        for row in detected:
            lines.append(f"- **{row.get('label')}**：{row.get('detail')}")
    elif audit:
        lines.append("- 代码检查未发现结构性问题。")
    else:
        lines.append("- 本次没有评审记录：结构性问题尚未被检查过。")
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
        # The label catalogue belongs to the audit module, so it is imported
        # here and not at the top: this module stays usable (and testable) on
        # its own. A catalogue that is not there yet costs the Chinese label,
        # not the manuscript.
        from gaworld.research import audit as audit_module

        labels = getattr(audit_module, "VERDICT_LABELS", {})
        lines.append(f"- 评审判定：**{labels.get(verdict, verdict)}**（{verdict}）。")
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

写作要求（说人话）：
- 读者是社会科学研究者，不是统计或工程专家。遇到统计或工程说法（平均差值 / ATE、95% 区间、p 值、q 值、种子、安慰剂或对照事件、噪声底线……），先换成生活里的说法，再在括号里留一次术语，例如「这个差有多大可能只是巧合的范围（95% 区间）」。
- 先说结论，再说数字。一句话只说一件事，用短句。
- 可以直接对读者说话：中文用「我们」「你」，英文用 we / you；不要写成公文。
- 不用感叹号，不用营销词（强大、革命性、智能、颠覆）。
- 上面写过的限定一条都不能省，也不要为了好懂而删掉：这是代理人仿真、不是真人研究；只能看方向的指标只说方向、不说大小；未检验或证据不足不能说成无偏。

输出语言：{language}。

可用槽位（数字只能从这里取，值不要自己写）：
{table}
"""

_ABSTRACT_TEMPLATE = (
    "本研究是一项代理人仿真。研究在 {conditions} 条件下比较 {hypotheses}，"
    "共 {seeds} 个种子、{agents} 位居民。按代码判定，{supported}。本摘要由代码模板生成。"
)


def _abstract_template(protocol: dict[str, Any], evaluation: dict[str, Any]) -> str:
    """The abstract the code writes when the model did not write a usable one."""
    conditions = (
        "、".join(str(c.get("label") or c.get("id")) for c in protocol.get("conditions") or []) or "—"
    )
    hypotheses = (
        "、".join(str(h.get("statement") or h.get("id")) for h in protocol.get("hypotheses") or []) or "—"
    )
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
    """The writer's prompt: the slot names, never the slot values."""
    table = "\n".join(f"- {key}" for key in sorted(slots))
    return _PROMPT.replace("{{槽位名}}", "槽位名").format(table=table, language=language)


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
    except Exception:
        # The prose is optional; the paper is not. A model that fails, or
        # answers with something that is not JSON, leaves the code's own
        # sections untouched.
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
