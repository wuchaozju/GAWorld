"""Paired municipal counter outcomes, from the very same records as the timelines."""

import json

from gaworld.public_sector.civic_window import FILENAME, recorded_periods


def outcomes(rows):
    done = sum(row["status"] == "completed" for row in rows)
    minutes = sum(row["minutes"] for row in rows)
    return {
        "need": len(rows),
        "completed": done,
        "not_arrived": sum(not row["visits"] for row in rows),
        "left_queue": sum(row["status"] == "left_queue" for row in rows),
        "visits": sum(row["visits"] for row in rows),
        "total_minutes": minutes,
        "rate": done / len(rows) if rows else None,
        "minutes_per_completion": minutes / done if done else None,
    }


def compare_civic_windows(report, directories, *, required_days=None):
    worlds, signatures = [], []
    for world in report["worlds"]:
        directory = directories.get(world["id"])
        if directory is None or not (directory / "records" / FILENAME).is_file():
            continue
        study = json.loads((directory / "records" / FILENAME).read_text(encoding="utf-8"))
        rows = study["residents"]
        signature = [
            (r["id"], r["name"], r["shift"], r["free"], r["until"], r["trip"], r["patience"]) for r in rows
        ]
        signatures.append((study["seed"], study["start_day"], study["through"], signature))
        worlds.append(
            {
                "id": world["id"],
                "label": world["label"],
                "opening": study["opening"],
                "periods": recorded_periods(study),
                "evening_rebooking": study.get("evening_rebooking", False),
                "daily_rebooking_limit": study.get("daily_rebooking_limit"),
                "days": study["through"] - study["start_day"] + 1,
                **outcomes(rows),
                "residents": rows,
                "shifts": {
                    shift: outcomes([r for r in rows if r["shift"] == shift])
                    for shift in ("day", "evening", "flex")
                },
            }
        )
    if not worlds:
        return
    paired = (
        len(worlds) == len(report["worlds"])
        and len(worlds) >= 2
        and worlds[0]["days"] > 0
        and (required_days is None or worlds[0]["days"] == required_days)
        and bool(worlds[0]["need"])
        and all(s == signatures[0] for s in signatures[1:])
    )
    report["civic_window"] = {"paired": paired, "worlds": worlds}
    for world in worlds:
        report["summary"].append(
            f"{world['label']}：有办事需求 {world['need']} 人，办成 {world['completed']} 人，"
            f"从未到场 {world['not_arrived']} 人，共耗费 {world['total_minutes']} 居民分钟。"
        )


def write_counter_summary(root, report):
    """Export actual counter measures for the focused scenario."""
    import csv

    study = report.get("civic_window", {})
    fields = [
        "id",
        "label",
        "opening",
        "periods",
        "evening_rebooking",
        "daily_rebooking_limit",
        "days",
        "need",
        "completed",
        "not_arrived",
        "left_queue",
        "visits",
        "total_minutes",
        "rate",
        "minutes_per_completion",
    ]
    with (root / "civic_outcomes.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(study.get("worlds", []))
    lines = [
        f"# {report['name']}",
        "",
        f"模拟种子 {report['seed']}。每个窗口每天开放八小时，每件办理二十分钟。",
        "",
        "| 世界 | 有需求 | 已办结 | 从未到场 | 离队未办结 | 总耗时（居民分钟） |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for w in study.get("worlds", []):
        label = w["label"].replace("|", r"\|").replace("\n", " ")
        lines.append(
            f"| {label} | {w['need']} | {w['completed']} | {w['not_arrived']} | {w['left_queue']} | {w['total_minutes']} |"
        )
    if not study.get("paired"):
        lines.extend(["", "尚无可配对的完整观测。"])
    lines.extend(
        [
            "",
            "班次、可出门时段、单程路时和等候上限为实验设定。个人时间线可在工作台查看，或读取同目录的 report.json。",
            "",
        ]
    )
    (root / "divergence_summary.md").write_text("\n".join(lines), encoding="utf-8")


def compare_seeds(reference, reports):
    """Equal seed weights, retaining within-seed pairing across schedules and shifts."""
    from statistics import mean

    def design(study):
        return [
            (
                w["id"],
                recorded_periods(w),
                w.get("evening_rebooking", False),
                w.get("daily_rebooking_limit"),
                w["days"],
                [(r["id"], r["name"]) for r in w["residents"]],
            )
            for w in study["worlds"]
        ]

    if not reference or not reference["paired"]:
        return None
    expected = design(reference)
    rows = []
    seeds = []
    excluded = []
    for report in reports:
        seed = report["seed"]
        study = report.get("civic_window")
        if not study or not study["paired"] or design(study) != expected:
            excluded.append(seed)
            continue
        values = []
        for w in study["worlds"]:
            day = w["shifts"]["day"]["rate"]
            evening = w["shifts"]["evening"]["rate"]
            if day is None or evening is None:
                break
            values.append(
                {
                    "seed": seed,
                    "id": w["id"],
                    "label": w["label"],
                    "day": day,
                    "evening": evening,
                    "floor": min(day, evening),
                    "overall": w["rate"],
                }
            )
        if len(values) == len(expected):
            seeds.append(seed)
            rows.extend(values)
        else:
            excluded.append(seed)
    averages = []
    if rows:
        for w in reference["worlds"]:
            matched = [r for r in rows if r["id"] == w["id"]]
            averages.append(
                {
                    "id": w["id"],
                    "label": w["label"],
                    **{key: mean(r[key] for r in matched) for key in ("day", "evening", "floor", "overall")},
                }
            )
    return {"seeds": seeds, "excluded": excluded, "rows": rows, "averages": averages}
