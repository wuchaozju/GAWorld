"""Read paired wage case files and export cohort and resident comparisons."""

import csv
import json

from gaworld.legal.wage_relief import FILENAME


def priority_pairs(ordinary, priority):
    """One paired outcome per resident. A missing payment date stays unobserved."""
    by_id = {r["id"]: r for r in priority["residents"]}
    pairs = []
    for a in ordinary["residents"]:
        b = by_id[a["id"]]
        row = {"seed": ordinary["seed"], "id": a["id"], "name": a["name"], "days": ordinary["days"]}
        for prefix, r in (("ordinary", a), ("priority", b)):
            for field in ("submitted", "accepted", "first_credit", "fully_paid", "recovered_cents"):
                row[f"{prefix}_{field}"] = r[field]
        pairs.append(row)
    return pairs


def priority_metrics(pairs):
    """Pool resident-seed pairs, keeping zero receipts and cutoff cases in the cohort."""
    both = [p for p in pairs if p["ordinary_submitted"] is not None and p["priority_submitted"] is not None]
    neither = [p for p in pairs if p["ordinary_submitted"] is None and p["priority_submitted"] is None]
    base_applicants = [p for p in pairs if p["ordinary_submitted"] is not None]
    base_nonfilers = [p for p in pairs if p["ordinary_submitted"] is None]

    def summarize(rows):
        result = {"count": len(rows)}
        for arm in ("ordinary", "priority"):
            result[f"{arm}_cents"] = sum(p[f"{arm}_recovered_cents"] for p in rows)
        for field in ("first_credit", "fully_paid"):
            dates = [(p[f"ordinary_{field}"], p[f"priority_{field}"]) for p in rows]
            saved = [a - b for a, b in dates if a is not None and b is not None]
            result[field] = {
                "both_observed": len(saved),
                "mean_days_earlier": sum(saved) / len(saved) if saved else None,
                # Count each day ending without payment, including the last observation day.
                "mean_wait_days_saved_by_cutoff": (
                    sum(
                        (a or p["days"] + 1) - (b or p["days"] + 1)
                        for (a, b), p in zip(dates, rows, strict=True)
                    )
                    / len(rows)
                    if rows
                    else None
                ),
                "earlier": sum(d > 0 for d in saved),
                "later": sum(d < 0 for d in saved),
                "unchanged": saved.count(0),
                "priority_only": sum(a is None and b is not None for a, b in dates),
                "ordinary_only": sum(a is not None and b is None for a, b in dates),
                "neither": sum(a is None and b is None for a, b in dates),
            }
        return result

    return {
        "both_filed": summarize(both),
        "neither_filed": summarize(neither),
        "ordinary_filers": summarize(base_applicants),
        "ordinary_nonfilers": summarize(base_nonfilers),
        "ordinary_only_filed": len(base_applicants) - len(both),
        "priority_only_filed": len(base_nonfilers) - len(neither),
    }


def compare(report, manifest, directories):
    worlds = []
    signatures = []
    for world in report["worlds"]:
        path = directories[world["id"]] / "records" / FILENAME
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        signatures.append(
            (
                data["seed"],
                data["days"],
                data["capacity"],
                data["funding"],
                data["frozen"],
                [(r["id"], r["original_cents"], r["notice"]["paid_cents"]) for r in data["residents"]],
            )
        )
        worlds.append({**data, "id": world["id"], "label": world["label"]})
    spec = manifest["spec"]
    settings = {w["id"]: w["config"]["wage_relief"] for w in spec["worlds"]}
    paired = (
        len(worlds) == len(report["worlds"]) == 2
        and signatures[0] == signatures[1]
        and signatures[0][:2] == (spec["seed"], spec["sim_days"])
        and all(
            (w["direct_link"], w.get("accepted_first", False))
            == (settings[w["id"]]["direct_link"], settings[w["id"]].get("accepted_first", False))
            for w in worlds
        )
    )
    report["wage_relief"] = {"paired": paired, "worlds": worlds}
    if paired and any(w.get("accepted_first") for w in worlds):
        ordinary, priority = sorted(worlds, key=lambda w: w.get("accepted_first", False))
        study = report["wage_relief"]
        study["priority_pairs"] = priority_pairs(ordinary, priority)
        study["priority_metrics"] = priority_metrics(study["priority_pairs"])
    for w in worlds:
        m = w["metrics"]
        report["summary"].append(
            f"{w['label']}：{m['submitted']}/{m['cohort']} 人提交申请，"
            f"实际补发 {m['recovered_cents'] / 100:,.2f} 元，截止仍有 {m['pending']} 人待受理。"
        )


def export(root, report):
    study = report["wage_relief"]
    worlds = study["worlds"]
    with (root / "wage_outcomes.csv").open("w", encoding="utf-8-sig", newline="") as f:
        if worlds:
            writer = csv.DictWriter(f, ["world", *worlds[0]["metrics"]])
            writer.writeheader()
            for w in worlds:
                writer.writerow({"world": w["label"], **w["metrics"]})
    if study.get("priority_pairs"):
        with (root / "wage_priority_pairs.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, study["priority_pairs"][0])
            writer.writeheader()
            writer.writerows(study["priority_pairs"])
    lines = [f"# {report['name']}", "", *report["summary"], ""]
    if study["paired"]:
        lines.extend(
            [
                "| 世界 | 申请 / 入组 | 实收补发（元） | 提交至受理（天） | 待受理 | 尚无到账 |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for w in worlds:
            m = w["metrics"]
            wait = "—" if m["queue_wait"] is None else f"{m['queue_wait']:.2f}"
            lines.append(
                f"| {w['label'].replace('|', '｜')} | {m['submitted']}/{m['cohort']} | "
                f"{m['recovered_cents'] / 100:.2f} | {wait} | {m['pending']} | {m['no_credit']} |"
            )
        lines.extend(
            [
                "",
                "申请率分母包含全体初始欠薪居民。实收取原工资义务的补发回执，涵盖未申请者。"
                "等待均值仅计已发生事件者，截止日仍在等待的居民单列。",
            ]
        )
        if "priority_metrics" in study:
            stats = study["priority_metrics"]
            filers, nonfilers = stats["both_filed"], stats["neither_filed"]
            first = filers["first_credit"]
            days = first["mean_days_earlier"]
            delta = "—" if days is None else f"{days:.2f}"
            lines.extend(
                [
                    "",
                    f"两组均申请 {filers['count']} 人。其中 {first['both_observed']} 人两组均有补发，"
                    f"首次到账平均提前 {delta} 天。仅优先组有到账 {first['priority_only']} 人，"
                    f"仅原顺序组有到账 {first['ordinary_only']} 人。",
                    f"两组均未申请 {nonfilers['count']} 人，截止时在优先组共少收 "
                    f"{(nonfilers['ordinary_cents'] - nonfilers['priority_cents']) / 100:,.2f} 元。",
                ]
            )
    else:
        lines.append("两组尚无完整、可配对的观测。")
    (root / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
