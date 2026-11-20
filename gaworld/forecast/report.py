"""The Markdown export of a finished forecast.

The report leads with what the number is not: an empirical frequency under
these seeds, this model and this setup — not a calibrated probability. A
reader who skips the disclaimer should still find the disclaimer in the
first paragraph.
"""

from __future__ import annotations

from typing import Any

from gaworld.parallel.analysis import metric_label


def _pct(value: Any) -> str:
    try:
        return f"{float(value) * 100:.0f}%"
    except (TypeError, ValueError):
        return "—"


def _number(value: Any, digits: int = 3) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def _metric_cell(metric: Any) -> str:
    """The metric's display name and its key, so either one can be matched.

    The label is what every other surface calls it (``metric_label``); the
    key is what the run record and the analysis tables carry, so a reader
    looking up a metric by its key still finds it in the report.
    """
    key = str(metric or "")
    if not key:
        return "—"
    label = metric_label(key)
    return key if label == key else f"{label}（{key}）"


def export_markdown(run: dict[str, Any]) -> str:
    """The run, as Markdown."""
    event = run.get("event") or {}
    mechanism = run.get("mechanism") or {}
    resident = run.get("resident") or {}
    verdict = run.get("verdict") or {}
    impact = run.get("impact") or {}

    lines = [
        f"# 未来预测 · {run.get('city_name') or run.get('city') or '默认世界'} · {event.get('name') or '—'}",
        "",
        f"- 目标时刻：{run.get('horizon_label') or '—'}",
        f"- 种子组数：{run.get('seeds') or 0}（每组一个不注入、一个注入）",
        f"- 居民样本：{run.get('residents') or 0} 位",
        "",
        "> **这是什么**：在这 "
        f"{run.get('seeds') or 0} "
        "组种子、这套模型、这组设定下的**经验频率**，"
        "**不是**校准过的概率。所有指标只读方向，不作数大小。",
        "",
        "## 结论",
        "",
        f"- 判定：**{verdict.get('label') or '—'}**",
        f"- 机制频率：{_pct(mechanism.get('frequency'))}"
        f"（{mechanism.get('hits') or 0}/{mechanism.get('ok_worlds') or 0} 个不注入的世界自己长出了这个事件）",
        f"- 居民预期：{_pct(resident.get('rate'))}"
        f"（{resident.get('n') or 0} 位有效回答，{resident.get('invalid') or 0} 位无效）",
        f"- 两轨：{ {'consistent': '两轨一致', 'divergent': '两轨分歧', 'unknown': '无法比较'}.get(run.get('agreement') or 'unknown', '无法比较') }",
        "",
    ]

    if event.get("origin") == "exogenous":
        lines += [
            "> **这个事件城市自己长不出来**（外生事件），"
            "上面的机制频率必然是 0；页面只回答「如果发生，会怎样」。",
            "",
        ]

    lines += [
        "## 机制轨：城市自己长出来的事件",
        "",
    ]
    hit_events = mechanism.get("hit_events") or []
    if hit_events:
        for item in hit_events:
            for match in item.get("matches") or []:
                lines.append(
                    f"- 种子 {item.get('world_id')}：第 {item.get('first_day')} 天出现"
                    f"「{match.get('name')}」（{match.get('type')}，严重度 {_number(match.get('severity'), 2)}）"
                )
    else:
        lines.append("- 没有一个不注入的世界自己长出了这个事件。")
    if mechanism.get("suspects"):
        lines.append(f"- 另有 {mechanism['suspects']} 条疑似（描述相近但没有字面命中），不计入命中数。")
    lines.append("")

    lines += ["## 冲击轨：注入之后", ""]
    effects = impact.get("effects") or []
    if effects:
        lines += [
            "| 指标 | 平均变化 | 95% 区间 | p | q | 人数 |",
            "|---|---|---|---|---|---|",
        ]
        for row in effects:
            low = _number(row.get("ci_low"))
            high = _number(row.get("ci_high"))
            interval = f"[{low}, {high}]"
            if row.get("ci_low") is not None and row.get("ci_low") == row.get("ci_high"):
                interval += "（区间退化：所有居民变化相同）"
            lines.append(
                f"| {_metric_cell(row.get('metric'))} "
                f"| {_number(row.get('mean'))} "
                f"| {interval} "
                f"| {_number(row.get('p'))} | {_number(row.get('q'))} | {row.get('n') or 0} |"
            )
    else:
        lines.append("- 没有可比较的状态读数（世界可能没有跑完）。")
    lines.append("")

    lines += ["## 居民轨：他们自己怎么说", ""]
    forms = resident.get("forms") or {}
    if forms:
        lines.append("具体形式：" + "、".join(f"{name}（{count}）" for name, count in forms.items()))
        lines.append("")
    responses = resident.get("responses") or {}
    if responses:
        words = (resident.get("labels") or {}).get("response") or {}
        lines.append(
            "应对方式："
            + "、".join(f"{words.get(name) or name}（{count}）" for name, count in responses.items())
        )
        lines.append("")
    cost = run.get("cost") or {}
    lines += ["## 这次跑了多少", "", f"- 预计模型调用：约 {cost.get('total') or 0} 次", ""]

    lines += [
        "## 机制说明",
        "",
        str(event.get("honest_note") or ""),
        "",
        f"- 事件库机制状态：{'内生（城市可自己长出）' if event.get('origin') == 'endogenous' else '外生（只能注入）'}",
        "",
    ]
    return "\n".join(lines)


__all__ = ["export_markdown"]
