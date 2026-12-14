"""Exploratory, pre-thresholded changes, with explicit missing-data handling."""

from __future__ import annotations

import math
from collections import Counter
from statistics import mean

from gaworld.research.society.records import Archives

THRESHOLDS = {
    "stratification": 0.10,
    "polarization": 0.25,
    "leadership": 0.20,
    "cooperation": 0.15,
    "norms": 0.25,
}


def detect(values, baseline_days, threshold):
    if baseline_days < 1 or not 0 < threshold <= 1:
        raise ValueError("invalid baseline or minimum difference")
    baseline = values[:baseline_days]
    if len(values) < baseline_days + 2 or any(v is None or not math.isfinite(v) for v in baseline):
        return {"status": "missing", "threshold": threshold, "series": values}
    level = mean(baseline)
    consecutive = []
    for i in range(baseline_days + 1, len(values)):
        previous, current = values[i - 1 : i + 1]
        if previous is None or current is None:
            continue
        if min(previous, current) - level >= threshold:
            consecutive.append(i)
    return {
        "status": "detected" if consecutive else ("missing" if None in values else "no_signal"),
        "baseline": level,
        "threshold": threshold,
        "series": values,
        "confirmed_indices": consecutive,
    }


def indicators(snapshot, mobility):
    orgs = [o for o in snapshot["organizations"] if o["status"] == "open"]
    assets = {
        r["child_id"]: r["child_assets_cents"] for r in (mobility or {}).get("pairs", []) if r["eligible"]
    }
    nonnegative = sorted(max(0, v) for v in assets.values())
    gini = None
    if len(nonnegative) >= 2:
        total = sum(nonnegative)
        size = len(nonnegative)
        gini = (
            sum((2 * i - size - 1) * v for i, v in enumerate(nonnegative, 1)) / (size * total) if total else 0
        )
    leaders = Counter(o["leader_id"] for o in orgs)
    votes = []
    edges = set()
    norms = []
    active = {o["organization_id"] for o in orgs}
    for org in orgs:
        for p in org.get("proposals", []):
            result = p.get("tally")
            if (
                result
                and p.get("decision_outcome") in ("approved", "rejected")
                and p["policy"]["mode"] == "member_vote"
            ):
                yes, no = result["yes"], result["no"]
                if yes + no >= 2:
                    votes.append(4 * yes * no / (yes + no) ** 2)
        for a in org.get("agreements", []):
            if (
                a["status"] == "executed"
                and a["operation"] == "share"
                and {a["organization_id"], a["target_id"]} <= active
            ):
                edges.add(tuple(sorted((a["organization_id"], a["target_id"]))))
        norms.extend(int(bool(r["norm"])) for r in org.get("norms_daily", []) if r["day"] == snapshot["day"])
    size = len(orgs)
    return {
        "stratification": gini,
        "polarization": mean(votes) if votes else None,
        "leadership": sum((v / size) ** 2 for v in leaders.values()) if size >= 2 else None,
        "cooperation": 2 * len(edges) / (size * (size - 1))
        if size >= 2 and snapshot.get("agreements_observed")
        else None,
        "norms": mean(norms) if norms else None,
    }


def scan(root, baseline_days):
    archive = Archives(root)
    days = list(range(archive.days[0], archive.days[-1] + 1))
    series = {key: [] for key in THRESHOLDS}
    for day in days:
        state = archive.read(day, required=False)
        money = (
            archive.read(day, "mobility", False)
            if (archive.root / f"day-{day}" / "mobility.json").exists()
            else None
        )
        values = indicators(state, money) if state else {}
        for k in series:
            series[k].append(values.get(k))
    results = {k: detect(values, baseline_days, THRESHOLDS[k]) for k, values in series.items()}
    for r in results.values():
        r["confirmed_days"] = [days[i] for i in r.pop("confirmed_indices", [])]
    return archive.wrap(
        {
            "days": days,
            "baseline_days": baseline_days,
            "signals": results,
            "note": "连续两天超过基线的探索性信号，未检验显著性或因果方向。",
        }
    )
