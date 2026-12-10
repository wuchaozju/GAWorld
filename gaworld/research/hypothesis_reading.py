"""Describe one saved hypothesis comparison without assigning a new verdict."""

from __future__ import annotations

from typing import Any

from gaworld.parallel.causal import ALPHA
from gaworld.research.follow_up import recommend, recorded_number
from gaworld.research.measures import direction_only
from gaworld.research.survey import PREFIX as SURVEY_PREFIX


def verdict_labels(en: bool) -> dict:
    return {
        "supported": "Supported in this simulation" if en else "本次仿真支持预测",
        "contradicted": "Opposite to the prediction" if en else "本次仿真的方向与预测相反",
        "inconclusive": "Evidence is inconclusive" if en else "证据不足，暂时无法判断",
        "unmeasured": "No comparable measurements" if en else "缺少可比较的测量",
    }


def _interval(value: Any) -> tuple[float, float] | None:
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return None
    lo, hi = map(recorded_number, value)
    return (lo, hi) if lo is not None and hi is not None and lo <= hi else None


def _interval_text(bounds: tuple[float, float], sized: bool, en: bool) -> str:
    lo, hi = bounds
    extent = f"[{lo:.4g}, {hi:.4g}] " if sized else ""
    if lo <= 0 <= hi:
        return extent + (
            "includes zero, so the data are compatible with no average difference."
            if en
            else "包含 0，两组的平均差有可能为零。"
        )
    if lo > 0:
        return extent + (
            "lies above zero, on the higher-treatment side." if en else "全部高于 0，方向指向处理组较高。"
        )
    return extent + (
        "lies below zero, on the lower-treatment side." if en else "全部低于 0，方向指向处理组较低。"
    )


def _paired_notes(rows: list[dict], mean: float | None, sized: bool, en: bool) -> list[str]:
    paired = [r["paired"] for r in rows if isinstance(r.get("paired"), dict) and r["paired"]]
    if not paired:
        return []
    intervals = [_interval([p.get("ci_low"), p.get("ci_high")]) for p in paired]
    notes = []
    if len(rows) == 1 and intervals[0]:
        n = paired[0].get("n")
        who = (f" for {n} paired residents" if en else f"（{n} 名配对居民）") if n else ""
        prefix = (
            f"Within this run, the paired 95% interval{who} "
            if en
            else f"这次仿真内，居民配对差值的 95% 区间{who}"
        )
        notes.append(prefix + _interval_text(intervals[0], sized, en))
    elif len(rows) > 1:
        crossing = sum(lo <= 0 <= hi for lo, hi in (ci for ci in intervals if ci is not None))
        if crossing:
            notes.append(
                f"In {crossing} runs the paired residents’ interval includes zero."
                if en
                else f"有 {crossing} 次仿真内的居民配对区间包含 0。"
            )
    if mean:
        opposite = sum(
            (hi < 0 if mean > 0 else lo > 0) for lo, hi in (ci for ci in intervals if ci is not None)
        )
        if opposite:
            notes.append(
                f"In {opposite} runs the paired interval points in the opposite direction to the recorded mean difference."
                if en
                else f"有 {opposite} 次居民配对区间指向与上述平均差值相反的方向。"
            )
    if len(paired) < len(rows):
        notes.append(
            f"Paired resident tests are recorded for {len(paired)} of {len(rows)} comparable runs."
            if en
            else f"{len(rows)} 次可比较的重复中，只有 {len(paired)} 次记录了同一居民在两组中的配对检验。"
        )
    else:
        missed = sum(q >= ALPHA for p in paired if (q := recorded_number(p.get("q_value"))) is not None)
        if missed:
            notes.append(
                f"In {missed} runs the resident comparison did not meet the adjusted q < {ALPHA} threshold."
                if en
                else f"有 {missed} 次居民配对检验未达到多重比较校正后的门槛（q < {ALPHA}）。"
            )
    return notes


def _comparison(item: dict, protocol: dict, en: bool) -> tuple[str, bool]:
    metric = item.get("measure") or ""
    measures = {m["id"]: m for m in protocol.get("measures") or [] if isinstance(m, dict) and m.get("id")}
    measure = measures.get(metric, {})
    label = item.get("measure_label") or measure.get("label") or metric
    conditions = {
        c["id"]: c.get("label") or c["id"]
        for c in protocol.get("conditions") or []
        if isinstance(c, dict) and c.get("id")
    }
    treatment, control = [conditions.get(item.get(key), item.get(key)) for key in ("treatment", "control")]
    comparison = []
    if treatment and control:
        comparison.append(
            f"Treatment ({treatment}) vs. control ({control})"
            if en
            else f"处理组「{treatment}」和对照组「{control}」"
        )
    timing = {
        "final": "last recorded value" if en else "末次记录",
        "mean": "average over time" if en else "全程均值",
    }
    when = (
        ("post-run survey" if en else "运行后问卷")
        if metric.startswith(SURVEY_PREFIX)
        else timing.get(item.get("aggregation"))
    )
    if label:
        comparison.append(f"{label} ({when})" if when else label)
    direction = item.get("direction")
    if direction == "increase":
        comparison.append("treatment predicted higher" if en else "预期处理组更高")
    elif direction == "decrease":
        comparison.append("treatment predicted lower" if en else "预期处理组更低")

    grade = item.get("measure_grade") or measure.get("grade")
    sized = not item.get("direction_only") and (
        not direction_only(grade) if grade else item.get("direction_only") is False
    )
    return " · ".join(comparison), sized


def _coverage(rows: list[dict], n: int | None, planned: int, direction: str | None, en: bool) -> list[str]:
    if n is None:
        return []

    coverage = f"{n} runs had values for both groups." if en else f"{n} 次重复同时取得两组数值。"
    if planned:
        coverage = (
            f"{planned} runs planned, {n} with values for both groups."
            if en
            else f"计划重复 {planned} 次，{n} 次同时取得两组数值。"
        )
    if rows and direction in {"increase", "decrease"}:
        sign = 1 if direction == "increase" else -1
        aligned = sum(float(row["effect"]) * sign > 0 for row in rows)
        coverage += (
            f" {aligned} of {len(rows)} recorded differences followed the prediction."
            if en
            else f"可核对的 {len(rows)} 次差值中，{aligned} 次符合预测方向。"
        )
    return [coverage]


def _difference(mean: float, rows: list[dict], n: int | None, sized: bool, en: bool) -> str:
    if mean == 0:
        difference = "The recorded mean difference is zero." if en else "记录中的两组平均差值为 0。"
    else:
        side = ("higher" if mean > 0 else "lower") if en else ("高" if mean > 0 else "低")
        amount = f" by {abs(mean):.4g}" if en else f" {abs(mean):.4g}"
        difference = (
            f"The treatment group averaged {side}{amount if sized else ''}."
            if en
            else f"处理组平均比对照组{side}{amount if sized else ''}。"
        )
    if not sized or not rows or len(rows) != n:
        return difference
    means = []
    for field in ("treatment_value", "control_value"):
        values = [value for row in rows if (value := recorded_number(row.get(field))) is not None]
        if len(values) != len(rows):
            return difference
        means.append(sum(values) / len(values))
    treatment_mean, control_mean = means
    return difference + (
        f" Across these runs the group means were {treatment_mean:.4g} and {control_mean:.4g}, respectively."
        if en
        else f"在这些可比较的重复中，处理组均值为 {treatment_mean:.4g}，对照组为 {control_mean:.4g}。"
    )


def _across_runs(item: dict, n: int | None, missing: bool, mixed: bool, sized: bool, en: bool) -> list[str]:
    notes = []
    bounds = _interval(item.get("seed_ci"))
    if missing:
        notes.append(
            "A comparable difference and its uncertainty cannot be estimated."
            if en
            else "缺少可比较的数据，无法估计差异的方向、大小和范围。"
        )
    elif mixed:
        notes.append(
            "Runs used different simulator versions, modes or models. A pooled estimate would mix unlike runs."
            if en
            else "重复之间的仿真版本、运行模式或模型有变化，无法合并解读平均差和区间。"
        )
    elif n == 1:
        notes.append(
            "Only one run has comparable values. Variation across random starts cannot be estimated."
            if en
            else "只有 1 次重复可比较，无法估计换一个随机起点后结果会波动多少。"
        )
    elif bounds:
        prefix = (
            "The 95% confidence interval for the mean difference across runs "
            if en
            else "不同随机起点下，平均差值的 95% 置信区间"
        )
        notes.append(prefix + _interval_text(bounds, sized, en))
        if bounds[0] <= 0 <= bounds[1] and item.get("verdict") in {"supported", "contradicted"}:
            notes.append(
                "The verdict follows the pre-registered decision rules. Even with that verdict, the interval leaves the direction of the average difference uncertain."
                if en
                else "判定依据事先登记的规则。即使达到了判定门槛，这个区间仍不足以确定平均差的方向。"
            )
        if bounds[0] == bounds[1]:
            notes.append(
                "The recorded interval has zero width. Other sources of uncertainty remain."
                if en
                else "记录中的区间宽度为零，换模型或换人群仍可能得到不同结果。"
            )
    else:
        notes.append(
            "A confidence interval across random starts was not recorded."
            if en
            else "记录中没有跨随机起点的置信区间，无法量化这部分波动。"
        )
    return notes


def explain(item: dict, protocol: dict, evaluation: dict, en: bool) -> dict:
    comparison, sized = _comparison(item, protocol, en)
    rows = [
        row
        for row in item.get("effects") or []
        if isinstance(row, dict) and recorded_number(row.get("effect")) is not None
    ]
    n = item.get("seeds_with_data")
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        n = len(rows) if item.get("effects") is not None else None
    planned = len(set((protocol.get("validity") or {}).get("seeds") or []))
    observations = _coverage(rows, n, planned, item.get("direction"), en)
    comparability = evaluation.get("comparability") or {}
    mixed = comparability.get("mixed") or comparability.get("mixed_runtime")
    missing = item.get("verdict") == "unmeasured" or n == 0
    uncertainty = _across_runs(item, n, missing, mixed, sized, en)
    mean = recorded_number(item.get("mean_effect"))
    if mean is not None and not missing and not mixed:
        observations.insert(0, _difference(mean, rows, n, sized, en))
        threshold, noise = recorded_number(item.get("min_effect")), recorded_number(item.get("noise"))
        if threshold is not None and threshold > 0:
            reached = abs(mean) >= threshold
            if en:
                minimum = (
                    "The difference met the pre-specified minimum"
                    if reached
                    else "The difference fell below the pre-specified minimum"
                )
            else:
                minimum = "差值达到了事先设定的最小幅度" if reached else "差值未达到事先设定的最小幅度"
            observations.append(minimum + (f" ({threshold:.4g})" if sized else "") + ("." if en else "。"))
        if noise is not None:
            if en:
                variation = "exceeded" if abs(mean) > noise else "did not exceed"
                observations.append(
                    f"The difference {variation} the largest fluctuation seen with the placebo event."
                )
            else:
                variation = "超过了" if abs(mean) > noise else "没有超过"
                observations.append(f"差值{variation}安慰剂世界与对照组之间观察到的最大波动。")
        elif "noise" in item:
            uncertainty.append(
                "No placebo comparison was available to estimate background fluctuation."
                if en
                else "缺少可用的安慰剂对照，无法估计仿真自身会产生多大的差异。"
            )

    if not observations:
        observations.append(
            "No group measurements or run counts were recorded in this result."
            if en
            else "这份记录没有提供组间差值或可比较的重复次数。"
        )
    if not missing and not mixed:
        uncertainty.extend(_paired_notes(rows, mean, sized, en))
    if protocol.get("purpose") == "exploratory" or protocol.get("execution_mode") == "daily_brief":
        uncertainty.append(
            "This exploratory run can suggest a direction for a later test."
            if en
            else "这是探索试跑，观察到的方向还需要正式实验检验。"
        )
    limit = ""
    if not sized and not missing:
        limit = (
            "This measure supports a reading of direction only. Its magnitude is not calibrated."
            if en
            else "这个指标只适合看方向，差值大小缺少校准依据。"
        )
    return {
        "follow_up": recommend(item, protocol, evaluation, n, mixed, en),
        "comparison": comparison,
        "observations": observations,
        "uncertainty": uncertainty,
        "limit": limit,
    }
