"""Choose a next step from the recorded comparison, and prepare an editable follow-up."""

from __future__ import annotations

import math
from typing import Any

from gaworld.research.protocol import MAX_SEEDS, Protocol
from gaworld.research.survey import PREFIX


def recorded_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (float, int, str)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def quality_issues(item: dict, evaluation: dict) -> list[dict]:
    metric = item.get("measure") or ""
    conditions = {item.get("control"), item.get("treatment")}
    found = []
    for issue in (evaluation.get("quality") or {}).get("issues") or []:
        if issue.get("condition") and issue["condition"] not in conditions:
            continue
        if issue.get("measure") and issue["measure"] != metric:
            continue
        if issue.get("scope") == "survey" and not metric.startswith(PREFIX):
            continue
        # Historical records used prose alone for metric and survey scope.
        text = str(issue.get("issue") or "")
        if not issue.get("measure"):
            if text.startswith("指标 ") and (not metric or f"（{metric}）" not in text):
                continue
            if "个回答无法计分" in text and not text.startswith(metric + "："):
                continue
        if "问卷" in text and not metric.startswith(PREFIX) and not issue.get("measure"):
            continue
        found.append(issue)
    return found


def recommend(
    item: dict, protocol: dict, evaluation: dict, n: int | None, mixed: bool, en: bool
) -> dict | None:
    if item.get("verdict") not in {"unmeasured", "inconclusive"}:
        return None
    labels = {
        "data": "Check this hypothesis’s data" if en else "检查这条假设的数据",
        "repeat": "Increase repetitions" if en else "增加重复次数",
        "design": "Adjust this hypothesis’s design" if en else "调整这条假设的方案",
    }
    seeds = list(dict.fromkeys((protocol.get("validity") or {}).get("seeds") or []))
    issues = quality_issues(item, evaluation)
    kind = "data"
    declared = any(h.get("id") == item.get("id") for h in protocol.get("hypotheses") or [])
    rows = [row for row in item.get("effects") or [] if isinstance(row, dict)]
    usable = [row for row in rows if recorded_number(row.get("effect")) is not None]
    if mixed:
        reason = (
            "The runs used different versions, modes or models. Check which settings produced these values before comparing them."
            if en
            else "这些重复使用了不同的仿真版本、模式或模型。先核对运行设置，再比较这些数值。"
        )
    elif (
        item.get("verdict") == "unmeasured"
        or n == 0
        or (n is not None and n < len(seeds))
        or (rows and set(seeds) - {row.get("seed") for row in usable})
    ):
        reason = (
            "Some runs lack a comparable pair. Check which run or condition is missing a measurement."
            if en
            else "有重复缺少可比较的两组数据。先查是哪次运行、哪一组没有取得测量值。"
        )
    elif issues:
        reason = (
            "A quality check flagged the conditions or measure used here. Inspect the affected records first."
            if en
            else "数据质量检查标出了这条假设用到的条件或指标。先核对下面列出的记录。"
        )
    elif not declared or not seeds or n is None or len(usable) != n:
        reason = (
            "The saved record lacks details needed to choose a revision. Check the available measurements and scoring record."
            if en
            else "保存的记录不够完整，先核对现有测量和原始判定理由，再决定如何修订。"
        )
    elif protocol.get("purpose") == "exploratory" or protocol.get("execution_mode") == "daily_brief":
        kind = "design"
        reason = (
            "This was an exploratory run. Use a new draft to review the comparison and outcome before planning a formal test."
            if en
            else "这次是探索试跑。先在修订草稿中核对比较条件和指标，再为正式检验制定方案。"
        )
    else:
        mean = recorded_number(item.get("mean_effect"))
        threshold, noise = recorded_number(item.get("min_effect")), recorded_number(item.get("noise"))
        effects = [v for row in rows if (v := recorded_number(row.get("effect"))) is not None]
        varies = any(v > 0 for v in effects) and any(v < 0 for v in effects)
        below_minimum = mean is not None and threshold is not None and abs(mean) < threshold
        within_noise = mean is not None and noise is not None and abs(mean) <= noise
        if len(seeds) >= MAX_SEEDS:
            kind = "design"
            reason = (
                "This protocol already uses all repetition slots available here. Review what the two conditions change and when the outcome is measured."
                if en
                else "这份方案已用满此处可设置的重复次数。可以复查两组的差别，以及指标能否在选定时段捕捉到变化。"
            )
        elif n > 1 and not varies and (below_minimum or within_noise):
            kind = "design"
            if below_minimum:
                reason = (
                    "The mean difference fell below the pre-registered minimum. Check whether the conditions and measurement window capture the intended change."
                    if en
                    else "平均差未达到事先登记的最小幅度。先核对两组是否形成了预期对比，以及选定时段能否测到变化。"
                )
            else:
                reason = (
                    "The difference stayed within the fluctuation seen with the placebo event. Review the comparison and outcome before planning another study."
                    if en
                    else "两组的差异仍在安慰剂对照的波动范围内。再做实验前，先核对处理条件和观测指标。"
                )
        elif n == 1 or varies or not all(row.get("paired") for row in rows):
            kind = "repeat"
            if n == 1:
                reason = (
                    "Only one random start produced a comparison. Set the total number of independent runs in advance to check whether the result repeats."
                    if en
                    else "只有一个随机起点可供比较。先定好下一次实验的总重复次数，再看更换起点后结果是否一致。"
                )
            elif varies:
                reason = (
                    "Some runs had a higher treatment value and others a lower one. Set the number of independent repeats in advance to check how stable the direction is."
                    if en
                    else "有的重复中处理组更高，有的更低。先固定方案和总重复次数，再检验方向是否稳定。"
                )
            else:
                reason = (
                    "Check stability across random starts. Keep the conditions fixed and set the total number of runs before the new study."
                    if en
                    else "需要检验换随机起点后结果是否稳定。保持条件一致，在新实验开始前定好总重复次数。"
                )
        else:
            kind = "design"
            reason = (
                "Paired resident measurements are available. Review the chosen comparison, sample and measurement window before another study."
                if en
                else "已有同一批居民在两组中的配对记录。下一次实验前，先核对比较条件、样本和测量时段。"
            )
    advice = {"kind": kind, "label": labels[kind], "reason": reason}
    if kind == "repeat":
        advice["counts"] = list(range(len(seeds) + 1, MAX_SEEDS + 1))
    if kind == "data":
        advice["issues"] = issues
    return advice


def revise(protocol: Protocol, evaluation: dict, request: Any) -> tuple[Protocol, dict]:
    """Apply only the selected change before the normal revision preflight and save."""
    if not isinstance(request, dict):
        raise ValueError("后续操作必须是对象")
    hid, kind = request.get("hypothesis_id"), request.get("kind")
    hypothesis = next((h for h in protocol.hypotheses if h.get("id") == hid), None)
    if not hypothesis or not any(
        h.get("id") == hid and h.get("verdict") in {"unmeasured", "inconclusive"}
        for h in evaluation.get("hypotheses") or []
    ):
        raise ValueError("没有找到对应的待复核假设")
    if kind == "repeat":
        seeds = list(dict.fromkeys(protocol.seeds))
        count = request.get("repetitions")
        if type(count) is not int or not len(seeds) < count <= MAX_SEEDS:
            raise ValueError(f"总重复次数必须大于当前次数且不超过 {MAX_SEEDS}")
        first = max(seeds, default=41) + 1
        protocol.validity["seeds"] = seeds + list(range(first, first + count - len(seeds)))
    elif kind == "design":
        from gaworld.research.editing import protocol_edit

        changes = request.get("changes")
        if (
            not isinstance(changes, dict)
            or not changes
            or set(changes) - {"statement", "measure", "treatment", "control", "direction", "aggregation"}
        ):
            raise ValueError("请核对要修改的假设字段")
        hypothesis.update(changes)
        protocol = protocol_edit(protocol.to_dict(), {})
    else:
        raise ValueError("无法识别后续操作")
    return protocol, {"kind": kind, "hypothesis_id": hid}
