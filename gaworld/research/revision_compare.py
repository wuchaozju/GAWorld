"""Compare two saved study attempts, per registered hypothesis and without re-scoring."""

from __future__ import annotations

import math

from gaworld.research.follow_up import quality_issues, recorded_number
from gaworld.research.hypothesis_reading import verdict_labels
from gaworld.research.measures import direction_only
from gaworld.research.study_access import StudyNotFound, load_visible_study
from gaworld.research.survey import PREFIX
from gaworld.research.workbench import ResearchError


def _by_id(rows):
    return {r["id"]: r for r in rows or [] if isinstance(r, dict) and r.get("id")}


def _stats(row: dict, evaluation: dict) -> dict:
    if not row:
        return {}
    effects = [
        e
        for e in row.get("effects") or []
        if isinstance(e, dict) and recorded_number(e.get("effect")) is not None
    ]
    n = row.get("seeds_with_data")
    if type(n) is not int or n < 0:
        n = len(effects) if isinstance(row.get("effects"), list) else None
    limits = row.get("seed_ci")
    ci = None
    if isinstance(limits, (tuple, list)) and len(limits) == 2:
        lo, hi = (recorded_number(v) for v in limits)
        if lo is not None and hi is not None and lo <= hi and n != 0 and n != 1:
            ci = [lo, hi]
    paired = sum(bool(e.get("paired")) for e in effects) if row.get("effects") is not None else None
    direction = row.get("direction")
    aligned = None
    consistency = None
    if len(effects) >= 2 and len(effects) == n:
        values = [float(e["effect"]) for e in effects]
        higher, lower = sum(v > 0 for v in values), sum(v < 0 for v in values)
        consistency = max(higher, lower, n - higher - lower) / n
    if effects and direction in {"increase", "decrease"}:
        sign = 1 if direction == "increase" else -1
        aligned = f"{sum(sign * float(e['effect']) > 0 for e in effects)} / {len(effects)}"
    return {
        "verdict": row.get("verdict"),
        "valid": n,
        "paired": paired,
        "ci": ci,
        "mean": recorded_number(row.get("mean_effect")),
        "aligned": aligned,
        "consistency": consistency,
        "grade": row.get("measure_grade"),
        "sized": not row.get("direction_only")
        and (
            not direction_only(row["measure_grade"])
            if row.get("measure_grade")
            else row.get("direction_only") is False
        ),
        "issues": len(quality_issues(row, evaluation))
        if "issues" in (evaluation.get("quality") or {})
        else None,
    }


def snapshot(study: dict) -> dict:
    """Keep only the protocol and aggregate results used by the comparison. Never copy a chain of ancestors."""
    p = study.get("protocol") or {}
    ev = study.get("evaluation") or {}
    rt = study.get("runtime") or {}
    protocol_rows, scores = _by_id(p.get("hypotheses")), _by_id(ev.get("hypotheses"))
    items = {}
    for hid in dict.fromkeys([*protocol_rows, *scores]):
        score = scores.get(hid, {})
        declared = {**score, **protocol_rows.get(hid, {})}
        definition = {
            k: declared.get(k)
            for k in (
                "statement",
                "measure",
                "treatment",
                "control",
                "direction",
                "aggregation",
                "min_effect",
            )
        }
        items[hid] = {"definition": definition, "stats": _stats({**definition, **score}, ev) if score else {}}
    cmp = ev.get("comparability") or {}
    sample = p.get("sample") or {}
    inputs = {
        k: v["sha256"]
        for k, v in (rt.get("input_snapshots") or {}).items()
        if isinstance(v, dict) and v.get("sha256")
    }
    return {
        "id": study.get("id"),
        "title": study.get("title"),
        "attempt": study.get("attempt", 1),
        "stage": study.get("stage"),
        "items": items,
        "seeds": (p.get("validity") or {}).get("seeds"),
        "shared": {
            "days": p.get("sim_days"),
            "mode": p.get("execution_mode") or ("lean_tick" if p.get("fast") else "tick"),
            "purpose": p.get("purpose"),
            "kind": p.get("kind"),
            "provider": p.get("sim_provider"),
            "sample": {k: v for k, v in sample.items() if k != "seed_identity"},
            "sample_source": (sample.get("seed_identity") or {}).get("sha256"),
            "placebo": (p.get("validity") or {}).get("placebo"),
            "call_budget": p.get("call_budget"),
            "http_budget": p.get("http_budget"),
            "parallel": p.get("max_parallel"),
        },
        "runtime": {
            "city": rt.get("actual_city"),
            "residents": sorted(rt.get("actual_agent_ids") or []),
            "population": (rt.get("seed_identity") or {}).get("sha256"),
            "inputs": inputs,
            "model": rt.get("actual_model"),
            "provider": rt.get("actual_provider"),
            "epochs": sorted({str(v) for v in (cmp.get("epochs") or {}).values() if v is not None}),
            "identities": sorted([list(v) for v in cmp.get("runtime_identities") or []]),
            "mixed": bool(cmp.get("mixed") or cmp.get("mixed_runtime")),
        },
        "conditions": _by_id(p.get("conditions")),
        "measures": _by_id(p.get("measures")),
        "survey": p.get("survey") or {},
    }


def _show(value, en):
    if value is None or value == "":
        return "Not recorded" if en else "未记录"
    if isinstance(value, list):
        if not value:
            return "None" if en else "无"
        if all(isinstance(v, dict) and "day" in v for v in value):
            return " / ".join(
                ("Day " + str(v["day"]) if en else f"第 {v['day']} 天")
                + " "
                + " ".join(str(v[k]) for k in ("time", "name", "description") if v.get(k))
                for v in value
            )
        preview = ", ".join(_show(v, en) for v in value[:12])
        return (
            preview
            if len(value) <= 12
            else preview + (f" … ({len(value)} in total)" if en else f" …（共 {len(value)} 项）")
        )
    if isinstance(value, dict):
        return " / ".join(f"{k} = {_show(v, en)}" for k, v in sorted(value.items())) or (
            "None" if en else "无"
        )
    if isinstance(value, bool):
        return ("yes" if value else "no") if en else ("是" if value else "否")
    if isinstance(value, str):
        zh = {
            "increase": "升高",
            "decrease": "降低",
            "final": "末次记录",
            "mean": "全程均值",
            "tick": "完整日内仿真",
            "lean_tick": "精简日内仿真",
            "daily_brief": "按天简报",
            "exploratory": "探索试跑",
            "confirmatory": "正式检验",
        }
        return value if en else zh.get(value, value)
    return str(value)


def _changes(old: dict, new: dict, before: dict, after: dict, en: bool) -> tuple[list[str], bool]:
    changes = []
    different = False

    def compare(label, left, right, material=True):
        nonlocal different
        if left == right:
            return
        different |= material
        changes.append(f"{label} · {_show(left, en)} → {_show(right, en)}")

    def compare_residents(label, left, right):
        nonlocal different
        if not left or not right:
            compare(label, left, right)
            return
        added = sorted(set(right) - set(left))
        removed = sorted(set(left) - set(right))
        if added or removed:
            different = True
            delta = []
            if added:
                delta.append(("added " if en else "新增 ") + _show(added, en))
            if removed:
                delta.append(("removed " if en else "移除 ") + _show(removed, en))
            changes.append(f"{label} · {len(left)} → {len(right)} ({', '.join(delta)})")

    if old["seeds"] != new["seeds"]:

        def seeds(values):
            if values is None:
                return None
            ids = ", ".join(map(str, values))
            return f"{len(values)} runs ({ids})" if en else f"{len(values)} 次（{ids}）"

        compare("Planned repeats" if en else "计划重复", seeds(old["seeds"]), seeds(new["seeds"]), False)

    def named(version, key, value):
        registry = (
            version["measures"]
            if key == "measure"
            else version["conditions"]
            if key in ("control", "treatment")
            else {}
        )
        name = registry.get(value, {}).get("label")
        return f"{name} ({value})" if name and name != value else value

    for key, zh, english in (
        ("statement", "预测", "Prediction"),
        ("direction", "预期方向", "Predicted direction"),
        ("measure", "指标", "Measure"),
        ("aggregation", "观测时段", "Measurement window"),
        ("treatment", "处理组", "Treatment"),
        ("control", "对照组", "Control"),
        ("min_effect", "预设最小差值", "Pre-registered minimum difference"),
    ):
        compare(
            english if en else zh,
            named(old, key, before.get(key)),
            named(new, key, after.get(key)),
            before.get(key) != after.get(key),
        )
    for key, zh, english in (
        ("days", "仿真天数", "Simulation days"),
        ("mode", "运行方式", "Run mode"),
        ("purpose", "研究用途", "Study purpose"),
        ("kind", "研究方法", "Study method"),
        ("sample", "计划样本", "Planned sample"),
        ("sample_source", "计划样本来源", "Planned population source"),
        ("provider", "指定仿真模型服务", "Planned provider"),
        ("placebo", "安慰剂对照", "Placebo control"),
        ("call_budget", "模型调用预算", "Model call budget"),
        ("http_budget", "请求次数上限", "Request limit"),
        ("parallel", "世界并发数", "Concurrent worlds"),
    ):
        left, right = old["shared"].get(key), new["shared"].get(key)
        if key == "sample_source" and left and right and left != right:
            changes.append(
                "The planned population source changed." if en else "计划使用的居民来源文件已更换。"
            )
            different = True
        elif key == "sample" and left != right:
            for field in sorted(set(left) | set(right)):
                label = ("Planned residents" if en else "计划居民") if field == "agent_ids" else field
                if field == "agent_ids":
                    compare_residents(label, left.get(field), right.get(field))
                else:
                    compare(label, left.get(field), right.get(field))
        else:
            compare(english if en else zh, left, right, key not in {"call_budget", "http_budget", "parallel"})

    def relevant(version, h):
        return {h.get("treatment"), h.get("control")} | {
            cid for cid, c in version["conditions"].items() if c.get("role") == "placebo"
        }

    for cid in sorted((relevant(old, before) | relevant(new, after)) - {None}):
        a, b = old["conditions"].get(cid, {}), new["conditions"].get(cid, {})
        for key, label in (
            ("events", "Events" if en else "干预事件"),
            ("config", "Settings" if en else "实验设置"),
            ("role", "Group role" if en else "组别用途"),
        ):
            name = f"{label} ({b.get('label') or a.get('label') or cid})"
            if key == "config":
                left, right = a.get(key) or {}, b.get(key) or {}
                for setting in sorted(set(left) | set(right)):
                    compare(f"{name} · {setting}", left.get(setting), right.get(setting))
            else:
                compare(name, a.get(key), b.get(key))
    if before.get("measure") == after.get("measure"):
        metric = before.get("measure") or ""
        if metric.startswith(PREFIX):
            qid = metric[len(PREFIX) :]
            compare(
                "Survey item" if en else "问卷题目与量表",
                _by_id(old["survey"].get("questions")).get(qid),
                _by_id(new["survey"].get("questions")).get(qid),
            )
            compare(
                "Survey context" if en else "问卷情境",
                old["survey"].get("context"),
                new["survey"].get("context"),
            )
        a, b = old["measures"].get(metric, {}), new["measures"].get(metric, {})
        for key in ("grade", "basis"):
            compare(("Measure calibration" if en else "指标校准依据"), a.get(key), b.get(key))
    if before and after:
        for key, zh, english in (
            ("model", "实际模型", "Model used"),
            ("provider", "实际服务", "Provider used"),
            ("city", "实际城市", "City used"),
            ("residents", "参与居民", "Participating residents"),
            ("epochs", "仿真版本", "Simulator version"),
            ("identities", "运行模式与模型", "Run modes and models"),
        ):
            a, b = old["runtime"][key], new["runtime"][key]
            if key == "residents" and a and b:
                compare_residents(english if en else zh, a, b)
            elif a and b:
                compare(english if en else zh, a, b)
        for key, zh, english in (
            ("population", "居民来源文件有变化", "Population source changed"),
            ("inputs", "运行输入文件有变化", "Run inputs changed"),
        ):
            a, b = old["runtime"][key], new["runtime"][key]
            if a and b and a != b:
                changes.append(english if en else zh)
                different = True
    return changes, different


def _pending(version, en):
    if version["stage"] == "error":
        return "Run interrupted or failed; no recorded verdict" if en else "运行中断或失败，未记录判定"
    if version["stage"] in {"reported", "evaluated"}:
        return "No verdict saved for this hypothesis" if en else "未记录这条假设的判定"
    return "No verdict recorded yet" if en else "尚无统计判定"


def _evidence(old: dict, new: dict, hid: str, different: bool, en: bool) -> tuple[str, str]:
    a, b = old["items"][hid]["stats"], new["items"][hid]["stats"]
    if not a.get("verdict") or not b.get("verdict"):
        return "pending", (
            "A verdict is missing on at least one side." if en else "至少一版尚无统计判定，目前只能核对方案。"
        )
    if different or old["runtime"]["mixed"] or new["runtime"]["mixed"] or a.get("sized") != b.get("sized"):
        return "different", (
            "The comparison, decision rule or run conditions differ. Read each verdict within its own study."
            if en
            else "两版的检验口径、判定门槛或运行条件不同，各自的结论需分别解读。"
        )
    if b.get("valid") in (None, 0) or b["verdict"] == "unmeasured":
        return "insufficient", (
            "The revision has no confirmed usable repeat count. Evidence is still insufficient."
            if en
            else "修订后缺少可核实的有效重复，证据仍不足。"
        )
    if a.get("valid") is None:
        return "unknown", (
            "The source lacks a usable repeat count."
            if en
            else "来源记录缺少有效重复次数，无法判断证据是否更充分。"
        )
    if a.get("valid") == 0:
        return "available", (
            "The revision now has comparable measurements for this hypothesis."
            if en
            else "原研究缺少可比测量，修订后首次取得了可比较的数据。"
        )
    for version in (old, new):
        h = version["items"][hid]["definition"]
        if (
            not all(h.get(key) for key in ("measure", "direction", "aggregation"))
            or any(h.get(group) not in version["conditions"] for group in ("control", "treatment"))
            or h.get("min_effect") is None
        ):
            return "unknown", (
                "The hypothesis or its decision rule is incompletely recorded."
                if en
                else "一版或两版缺少完整的假设定义或判定门槛，无法确认在同一口径下证据是否更充分。"
            )
    if any(
        not version["runtime"].get(key)
        for version in (old, new)
        for key in ("residents", "population", "model", "epochs")
    ):
        return "unknown", (
            "The records do not fully identify the sample, model or simulator version. Compare the observed counts separately."
            if en
            else "记录不足以核对两版的居民样本、模型或仿真版本。可查看下方数字，证据是否更充分仍待确认。"
        )
    signals = []
    reasons = []

    def track(left, right, reason):
        if (
            left is not None
            and right is not None
            and not math.isclose(left, right, rel_tol=1e-8, abs_tol=1e-12)
        ):
            signals.append(1 if right > left else -1)
            reasons.append(reason)

    def transition(left, right):
        return f"{left} → {right}"

    counts = transition(a["valid"], b["valid"])
    track(a["valid"], b["valid"], f"Usable repeats: {counts}." if en else f"有效重复次数为 {counts}。")
    if old["seeds"] and new["seeds"]:
        counts = transition(f"{a['valid']}/{len(old['seeds'])}", f"{b['valid']}/{len(new['seeds'])}")
        track(
            a["valid"] / len(old["seeds"]),
            b["valid"] / len(new["seeds"]),
            f"Completion of planned comparisons: {counts}." if en else f"取得可比数据的比例为 {counts}。",
        )
    if a["paired"] is not None and b["paired"] is not None:
        counts = transition(f"{a['paired']}/{a['valid']}", f"{b['paired']}/{b['valid']}")
        track(
            a["paired"] / a["valid"],
            b["paired"] / b["valid"],
            f"Paired test coverage: {counts}." if en else f"居民配对检验覆盖比例为 {counts}。",
        )
    if a["issues"] is not None and b["issues"] is not None:
        counts = transition(a["issues"], b["issues"])
        track(
            -a["issues"],
            -b["issues"],
            f"Relevant quality flags: {counts}." if en else f"相关数据质量问题数为 {counts}。",
        )
    if a.get("consistency") is not None and b.get("consistency") is not None:
        agreement = transition(f"{a['consistency']:.0%}", f"{b['consistency']:.0%}")
        track(
            a["consistency"],
            b["consistency"],
            f"Share of runs with the most frequent outcome (higher, lower or tied): {agreement}."
            if en
            else f"各次重复中最常见的结果（较高、较低或持平）所占比例为 {agreement}。",
        )
    if a["ci"] and b["ci"]:
        old_excludes = not a["ci"][0] <= 0 <= a["ci"][1]
        new_excludes = not b["ci"][0] <= 0 <= b["ci"][1]
        note = (
            ("The revised interval now excludes zero." if en else "修订后的跨重复区间已排除 0。")
            if new_excludes
            else (
                "The revised interval now includes zero, leaving the direction uncertain."
                if en
                else "修订后的跨重复区间包含 0，平均差的方向较难确定。"
            )
        )
        track(old_excludes, new_excludes, note)
    if a["ci"] and b["ci"] and a["sized"] and b["sized"]:
        left, right = (s["ci"][1] - s["ci"][0] for s in (a, b))
        width = transition(f"{left:.4g}", f"{right:.4g}")
        track(
            -left,
            -right,
            f"Width of the interval across runs: {width}." if en else f"跨重复区间宽度为 {width}。",
        )
    elif bool(a["ci"]) != bool(b["ci"]):
        note = (
            (
                "The revision adds an interval across random starts."
                if en
                else "修订后首次可以估计跨重复区间。"
            )
            if b["ci"]
            else (
                "Only the source has an interval across random starts."
                if en
                else "只有修订前记录了跨重复区间。"
            )
        )
        track(bool(a["ci"]), bool(b["ci"]), note)
    if signals:
        if len(set(signals)) > 1:
            status, lead = (
                "mixed",
                (
                    "Evidence indicators moved in both directions."
                    if en
                    else "部分依据更充分，其他依据有所减弱。"
                ),
            )
        elif signals[0] > 0:
            status, lead = (
                "improved",
                ("The recorded evidence is fuller." if en else "按已记录的指标，证据更充分。"),
            )
        else:
            status, lead = (
                "weaker",
                ("Coverage or precision declined." if en else "证据的覆盖或精度有所下降。"),
            )
        return status, " ".join([lead, *reasons])
    return "similar", (
        "The recorded indicators show no increase in coverage or precision."
        if en
        else "现有记录没有显示证据覆盖或估计精度有所提高。"
    )


def _metrics(old, new, a, b, en):
    missing = "Not recorded" if en else "未记录"

    def cell(key, s, v):
        if not s or s.get(key) is None:
            return missing
        val = s[key]
        if key == "valid" and v["seeds"]:
            return f"{val} / {len(v['seeds'])}"
        if key == "mean":
            if s["sized"]:
                return f"{val:+.4g}"
            if val == 0:
                return "No observed difference" if en else "未观察到差值"
            return (
                ("Treatment higher" if en else "处理组较高")
                if val > 0
                else ("Treatment lower" if en else "处理组较低")
            )
        if key == "ci":
            if s["sized"]:
                return f"[{val[0]:.4g}, {val[1]:.4g}]"
            if val[0] <= 0 <= val[1]:
                return "Includes zero" if en else "包含 0"
            return ("Above zero" if en else "高于 0") if val[0] > 0 else ("Below zero" if en else "低于 0")
        return str(val)

    return [
        {"label": en_label if en else zh, "before": cell(k, a, old), "after": cell(k, b, new)}
        for k, zh, en_label in (
            ("valid", "有效重复 / 计划重复", "Usable / planned repeats"),
            ("aligned", "符合预测方向 / 有差值记录", "Followed prediction / recorded differences"),
            ("mean", "处理组与对照组的平均差", "Mean treatment difference"),
            ("ci", "跨重复平均差的 95% 区间", "95% interval across repeats"),
            ("paired", "有居民配对检验的重复", "Repeats with paired resident tests"),
            ("issues", "相关数据质量问题", "Relevant quality flags"),
        )
    ]


def comparison(study):
    """Return a reader-facing comparison after checking both records in the current workspace."""
    if not study.parent_study_id:
        return None
    en = study.language == "en"
    result = {
        "title": "Compare with source study" if en else "与来源研究对比",
        "rows": [],
        "labels": {
            "design": "Design changes" if en else "方案变化",
            "conclusion": "Verdict" if en else "判定变化",
            "evidence": "Evidence" if en else "证据变化",
            "details": "Compare evidence" if en else "查看两版证据",
            "metric": "Evidence indicator" if en else "证据指标",
            "before": "Source" if en else "修订前",
            "after": "Revision" if en else "修订后",
        },
    }
    try:
        parent = load_visible_study(study.parent_study_id)
    except (StudyNotFound, ResearchError):
        result["notice"] = (
            "The source study is unavailable for comparison." if en else "来源研究当前不可用，无法进行对比。"
        )
        return result
    old = study.revision_baseline or snapshot(parent.to_dict())
    new = snapshot(study.to_dict())
    result["source"] = old["id"]
    source = f"{old['title']} ({old['id']})"
    if study.revision_baseline:
        result["notice"] = (
            f"Compared with {source} as saved when this revision was created (attempt {old['attempt']})."
            if en
            else f"对照修订时保存的《{old['title']}》（{old['id']}，第 {old['attempt']} 次运行记录）。"
        )
    else:
        result["notice"] = (
            f"This older revision uses the current saved source record, {source}."
            if en
            else f"这份早期修订没有保存当时的快照，以下对照来源研究当前记录《{old['title']}》（{old['id']}）。"
        )
    labels = verdict_labels(en)
    for hid in dict.fromkeys([*new["items"], *old["items"]]):
        left, right = old["items"].get(hid, {}), new["items"].get(hid, {})
        a, b = left.get("stats", {}), right.get("stats", {})
        before, after = left.get("definition", {}), right.get("definition", {})
        prev = labels.get(a.get("verdict"), _pending(old, en))
        curr = labels.get(b.get("verdict"), _pending(new, en))
        if not left or not right:
            added = bool(right)
            status = "added" if added else "removed"
            changes = [
                ("New hypothesis" if en else "本版新增假设")
                if added
                else ("Hypothesis removed" if en else "本版移除假设")
            ]
            conclusion = curr if added else prev + (" (source only)" if en else "（来源研究）")
            evidence = (
                "Only one version contains this hypothesis."
                if en
                else "只有一版包含这条假设，无法比较前后证据。"
            )
        else:
            changes, different = _changes(old, new, before, after, en)
            if a.get("grade") and b.get("grade") and a["grade"] != b["grade"]:
                changes.append(
                    ("Recorded measure grade" if en else "实际计分指标的来源等级")
                    + f" · {a['grade']} → {b['grade']}"
                )
                different = True
            if not changes:
                changes = [
                    "No recorded change to this hypothesis’s design."
                    if en
                    else "已记录的假设和实验设置相同。"
                ]
            conclusion = f"{prev} → {curr}"
            if a.get("verdict") and a.get("verdict") == b.get("verdict"):
                conclusion = f"Unchanged · {curr}" if en else f"判定相同 · {curr}"
            status, evidence = _evidence(old, new, hid, different, en)
        result["rows"].append(
            {
                "id": hid,
                "statement": (after or before).get("statement"),
                "changes": changes,
                "conclusion": conclusion,
                "evidence_status": status,
                "evidence": evidence,
                "metrics": _metrics(old, new, a, b, en),
            }
        )
    return result
