"""Unadjusted exposure contrasts. Re-sample intact district pairs."""

from __future__ import annotations

import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean


def contrast(rows, kind):
    arms = defaultdict(lambda: [[], []])
    clusters = set()
    for row in rows:
        if row["change"] is None or row["coverage"] is None:
            continue
        if kind == "direct":
            if row["coverage"] == 0:
                continue
            arm = row["assigned"]
        else:
            if row["assigned"] or row[kind] is None:
                continue
            arm = row[kind]
        arms[row["pair"]][int(arm)].append(row["change"])
        clusters.add(row["district"])
    groups = list(arms.values())

    def diff(sample):
        left, right = ([v for g in sample for v in g[i]] for i in range(2))
        return mean(right) - mean(left) if left and right else None

    estimate = diff(groups)
    interval = None
    if len(groups) >= 2 and estimate is not None:
        rng = random.Random(421)
        draws = sorted(d for _ in range(500) if (d := diff(rng.choices(groups, k=len(groups)))) is not None)
        if len(draws) >= 400:
            interval = [draws[int(0.025 * len(draws))], draws[int(0.975 * len(draws))]]
    return {
        "difference_cents": estimate,
        "interval": interval,
        "clusters": len(clusters),
        "counts": [sum(len(pair[i]) for pair in groups) for i in range(2)],
    }


def analyze(path):
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    rows = data["rows"]
    if len({r["agent_id"] for r in rows}) != len(rows):
        raise ValueError("duplicate resident in network")
    treated = {r["agent_id"] for r in rows if r["assigned"]}
    for row in rows:
        row["friend"] = bool(treated.intersection(row["friends"]))
        row["household"] = bool(treated.intersection(row["family"])) if row["home"] is not None else None
        row["neighborhood"] = bool(row["coverage"]) if row["coverage"] is not None else None
        row["change"] = (
            None
            if None in (row["outcome_cents"], row["baseline_cents"])
            else row["outcome_cents"] - row["baseline_cents"]
        )
    return {
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "day": data["day"],
        "generation_id": data["generation_id"],
        "assigned": len(treated),
        "received": sum(r["received_cents"] > 0 for r in rows),
        "clusters": len({r["district"] for r in rows if r["coverage"] is not None}),
        "missing": sum(r["change"] is None for r in rows),
        "unassigned_district": sum(r["coverage"] is None for r in rows),
        "overlap": sum(bool(r["friend"] and r["household"]) for r in rows),
        "contrasts": {k: contrast(rows, k) for k in ("direct", "friend", "household", "neighborhood")},
        "note": "资产变化的未调整组间差，按街区配对重抽样。朋友与家庭暴露可能重叠，不能单独归因。",
    }
