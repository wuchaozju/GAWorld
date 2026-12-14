"""Descriptive comparisons of simulated primary diary-days with published NBS tables."""

from collections import Counter

from .p4_matrix_metrics import activity_summary, simulated_days

NATIONAL = "https://www.stats.gov.cn/sj/zxfb/202410/t20241031_1957216.html"
GROUPED = "https://www.stats.gov.cn/sj/zxfb/202410/t20241031_1957215.html"

# Order: participation (%), minutes per participating day, minutes per resident-day.
METRICS = ("participation_pct", "participant_minutes", "all_minutes")
ACTIVITIES = {"有酬劳动": "work_or_study", "交通出行": "commute", "陪伴照料家人": "care"}
REFERENCES = {
    "全体": ((54.1, 383, 207), (80.5, 62, 50), (28.4, 106, 30)),
    "18–59岁": ((75.6, 392, None), (84.9, 66, None), None),
    "60岁及以上": ((36.3, 330, None), (65.2, 59, None), None),
    "男性": ((60.2, 404, None), (81.9, 63, None), None),
    "女性": ((47.7, 355, None), (79.1, 60, None), None),
}
SEX = {"男": "男性", "男性": "男性", "male": "男性", "女": "女性", "女性": "女性", "female": "女性"}

SCOPE = (
    "全国参照来自2024年第三次全国时间利用调查（6岁及以上）。模拟人群为本次运行的居民。"
    "全体行用于描述与全国总体的距离，各组按本次居民构成计算，未作人口代表性加权。"
    "有酬劳动取带报酬的工作活动，交通取实际行程，家庭照护以 care 主活动近似。"
    "模拟使用执行秒数，调查按15分钟填报。城乡和交叉分布未对照。"
)


def compare_time_use(days, agents, profiles, paid_work):
    groups = {name: [] for name in REFERENCES}
    for d in days:
        aid = d["person"]
        agent = agents[f"agent:{aid}"]
        groups["全体"].append(d)
        age = agent.get("age_years")
        if age is not None and age >= 18:
            groups["18–59岁" if age < 60 else "60岁及以上"].append(d)
        old = profiles.get(f"profile:{aid}", {}).get("legacy_snapshot", {})
        sex = SEX.get(str(old.get("gender") or old.get("sex") or "").strip().lower())
        if sex:
            groups[sex].append(d)

    rows = []
    for group, sample in groups.items():
        counts = Counter(d["weekday"] >= 5 for d in sample)
        weekly = bool(counts[False] and counts[True])
        # Every resident contributes every simulated day with unit population weight.
        # Normalize weekday/weekend separately so partial weeks retain the survey mix.
        weighted = []
        for d in sample:
            weekend = d["weekday"] >= 5
            weight = (2 if weekend else 5) / counts[weekend] if weekly else 1
            weighted.append(d | {"weight": weight})
        totals = activity_summary(weighted)
        for (name, code), ref in zip(ACTIVITIES.items(), REFERENCES[group], strict=True):
            values = totals[code]
            rate = values["participation_rate"]
            sim = [
                100 * rate if rate is not None else None,
                values["mean_min_participant_days"],
                values["mean_min_all_days"],
            ]
            if not paid_work and code == "work_or_study" and sample:
                sim = [0, None, 0]
            reference = ref or (None, None, None)
            gaps = [
                value - target if weekly and value is not None and target is not None else None
                for value, target in zip(sim, reference, strict=True)
            ]
            rows.append(
                {
                    "group": group,
                    "activity": name,
                    "residents": len({d["person"] for d in sample}),
                    "weekday_days": counts[False],
                    "weekend_days": counts[True],
                    "basis": "5:2" if weekly else "observed_days_only" if sample else "empty_group",
                    "simulated": dict(zip(METRICS, sim, strict=True)),
                    "reference": dict(zip(METRICS, reference, strict=True)),
                    "difference": dict(zip(METRICS, gaps, strict=True)),
                }
            )
    return {"scope": SCOPE, "sources": {"全体": NATIONAL, "分组": GROUPED}, "rows": rows}


def from_run(store, directory):
    agents = store.snapshot("agent:")
    state = agents | {"meta:simulation": store.get("meta:simulation")}
    sim = state["meta:simulation"]
    horizon = sim.get("horizon_s", sim["days"] * 86400)
    days = simulated_days(state, directory / "episodes.jsonl", complete_days=horizon // 86400)
    work = store.get("meta:rules")["activities"].get("work_or_study", {})
    paid = work.get("wage_per_hour_minor", 0) > 0 or work.get("reward_minor", 0) > 0
    report = compare_time_use(days, agents, store.snapshot("profile:"), paid)
    if horizon % 86400:
        report["scope"] += " 本次运行末尾不足一天的记录未纳入日均比较。"
    return report


def markdown(report):
    lines = [
        "## 与全国时间利用调查对照",
        "",
        report["scope"],
        "",
        "每格依次为模拟值 / 调查值 / 差值。参与率差值用百分点，时长用分钟。"
        "工作日与周末按 5∶2 加权。缺一种日型时只展示已观察日的模拟值。"
        "缺少样本、参与者或对应调查值时，相应位置显示「—」。",
        "",
        "| 人群 | 活动 | 工作日 / 周末居民日 | 参与率（%） | 参与者日均分钟 | 全体日均分钟 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in report["rows"]:
        if not row["residents"]:
            continue
        cells = []
        for key in METRICS:
            vals = (row[k][key] for k in ("simulated", "reference", "difference"))
            cells.append(" / ".join("—" if v is None else f"{v:.1f}" for v in vals))
        lines.append(
            f"| {row['group']} | {row['activity']} | {row['weekday_days']} / {row['weekend_days']} | "
            + " | ".join(cells)
            + " |"
        )
    absent = sorted({r["group"] for r in report["rows"] if not r["residents"]})
    if absent:
        lines.extend(["", "本次没有可识别样本的分组：" + "、".join(absent) + "。"])
    lines.extend(["", f"数据来源：[全国公报]({NATIONAL}) · [分组公报]({GROUPED})。", ""])
    return "\n".join(lines)
