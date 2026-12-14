"""Unit-aligned held-out and simulation summaries over complete primary diary-days."""

from __future__ import annotations

import json
import math
import random
from collections import Counter, defaultdict
from datetime import date
from itertools import pairwise
from pathlib import Path
from statistics import fmean

from .contracts import ACTIVITIES, HBEError

MIN_HOUSES = 3
DRAWS = 500


def _day(person: str, house: str | None, group: str, number: int | str, weekday: int, weight: float) -> dict:
    return {
        "person": person,
        "house": house or person,
        "stratum": group,
        "day": number,
        "weekday": weekday,
        "weight": weight,
        "spans": [],
        "minutes": Counter(),
    }


def _finish(days: list[dict]) -> list[dict]:
    for d in days:
        spans: list[tuple[int, int, str, bool]] = []
        cursor = 0
        for lo, hi, activity, censored in sorted(d["spans"]):
            if lo != cursor or hi <= lo or activity not in ACTIVITIES:
                raise HBEError("DATA_INVALID", "noncontiguous or unknown primary episode")
            cursor = hi
            d["minutes"][activity] += (hi - lo) / 60
            if spans and spans[-1][2] == activity:
                lo = spans.pop()[0]
            spans.append((lo, hi, activity, censored))
        if cursor != 86400:
            raise HBEError("DATA_INVALID", "incomplete primary diary-day")
        d["spans"] = spans
    return days


def observed_days(rows: list[dict]) -> list[dict]:
    days = {}
    for row in rows:
        person, day = row["respondent_id"], row["diary_date"]
        key = person, day
        if key not in days:
            days[key] = _day(
                person,
                row["group_id"],
                row["stratum"],
                day,
                date.fromisoformat(day).weekday(),
                row["weight"],
            )
        days[key]["spans"].append((row["start_min"] * 60, row["end_min"] * 60, row["activity_code"], False))
    return _finish(list(days.values()))


def simulated_days(state: dict, episodes: Path | None, *, complete_days: int | None = None) -> list[dict]:
    agents = [agent for key, agent in state.items() if key.startswith("agent:")]
    count = state["meta:simulation"]["days"] if complete_days is None else complete_days
    days = {
        (a["agent_id"], i): _day(a["agent_id"], a["household_id"], a["occupation"], i, i % 7, 1.0)
        for a in agents
        for i in range(count)
    }
    if episodes is None:
        for (_, i), d in days.items():
            occupation = "work_or_study" if d["stratum"] == "worker" and i % 7 < 5 else "housework"
            blocks = [
                (360, "sleep"),
                (390, "personal_care"),
                (420, "meal"),
                (720, occupation),
                (750, "meal"),
                (1020, occupation),
                (1080, "leisure"),
                (1110, "meal"),
                (1320, "leisure"),
                (1440, "sleep"),
            ]
            start = 0
            for end, activity in blocks:
                d["spans"].append((start, end * 60, activity, False))
                start = end * 60
    else:
        with episodes.open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                if not row["primary"]:
                    continue
                start, end = row["start_s"], row["end_s"]
                if complete_days is not None:
                    end = min(end, count * 86400)
                while start < end:
                    i, lo = divmod(start, 86400)
                    stop = min((i + 1) * 86400, end)
                    days[row["agent_id"], i]["spans"].append(
                        (lo, stop - i * 86400, row["activity"], row["status"] == "ongoing" and stop == end)
                    )
                    start = stop
    return _finish(list(days.values()))


def activity_summary(days: list[dict]) -> dict:
    total = sum(d["weight"] for d in days)
    result = {}
    for code in sorted(ACTIVITIES):
        participants = [d for d in days if d["minutes"].get(code, 0) > 0]
        participating = sum(d["weight"] for d in participants)
        minutes = sum(d["weight"] * d["minutes"][code] for d in participants)
        result[code] = {
            "all_days": len(days),
            "participant_days": len(participants),
            "all_day_weight": total,
            "participant_day_weight": participating,
            "mean_min_all_days": minutes / total if total else None,
            "mean_min_participant_days": minutes / participating if participating else None,
            "participation_rate": participating / total if total else None,
            "time_share": minutes / (1440 * total) if total else None,
        }
    return result


def _durations(days: list[dict]) -> tuple[dict, Counter, Counter]:
    # Interior runs only: local-day endpoints cannot establish complete durations.
    values: dict[str, Counter] = defaultdict(Counter)
    boundary: Counter[str] = Counter()
    censored: Counter[str] = Counter()
    for day in days:
        for lo, hi, code, right in day["spans"]:
            if right:
                censored[code] += 1
            if lo == 0 or hi == 86400 or right:
                boundary[code] += 1
            else:
                values[code][(hi - lo) / 60] += day["weight"]
    return values, boundary, censored


def _quantile(weights: Counter, fraction: float) -> float | None:
    target = sum(weights.values()) * fraction
    seen = 0.0
    for minute, weight in sorted(weights.items()):
        seen += weight
        if seen >= target:
            return minute
    return None


def _distance(a: Counter, b: Counter) -> float | None:
    if not a or not b:
        return None
    left, right = sum(a.values()), sum(b.values())
    cumulative = distance = 0.0
    for lo, hi in pairwise(sorted(a.keys() | b.keys())):
        cumulative += a[lo] / left - b[lo] / right
        distance += abs(cumulative) * (hi - lo)
    return distance


def duration_comparison(sim: list[dict], obs: list[dict]) -> dict:
    a, boundary, censored = _durations(sim)
    b, ref_boundary, _ = _durations(obs)
    return {
        code: {
            "wasserstein_min": _distance(a[code], b[code]),
            "sim_p50_p90_min": [_quantile(a[code], q) for q in (0.5, 0.9)],
            "ref_p50_p90_min": [_quantile(b[code], q) for q in (0.5, 0.9)],
            "sim_excluded_boundary_or_censored": boundary[code],
            "sim_right_censored": censored[code],
            "ref_excluded_boundary": ref_boundary[code],
        }
        for code in sorted(ACTIVITIES)
    }


def sequence(days: list[dict]) -> dict:
    transitions: Counter[str] = Counter()
    weight = sum(d["weight"] for d in days)
    for d in days:
        for a, b in pairwise(d["spans"]):
            transitions[a[2] + ">" + b[2]] += d["weight"]
    total = sum(transitions.values())
    return {
        "chain_length": sum(d["weight"] * len(d["spans"]) for d in days) / weight if weight else None,
        "transition_share": {key: v / total for key, v in sorted(transitions.items())} if total else {},
        "weighted_transitions": total,
    }


def _clock_mean(days: list[dict], activity: str, morning_sleep: bool) -> dict:
    values = []
    for day in days:
        for lo, hi, code, _ in day["spans"]:
            if code == activity and (not morning_sleep or (lo == 0 and hi < 86400)):
                values.append(((hi if morning_sleep else lo) / 60, day["weight"]))
                break
    return {
        "mean_min_after_midnight": sum(t * w for t, w in values) / sum(w for _, w in values)
        if values
        else None,
        "observed_days": len(values),
    }


def regularity(days: list[dict]) -> dict:
    by_person = defaultdict(list)
    for d in days:
        by_person[d["person"]].append(d)
    changes = []
    for group in by_person.values():
        for a, b in pairwise(sorted(group, key=lambda d: d["day"])):
            since = (
                (date.fromisoformat(b["day"]) - date.fromisoformat(a["day"])).days
                if isinstance(a["day"], str)
                else b["day"] - a["day"]
            )
            if since == 1:
                changes.append((abs(a["minutes"]["sleep"] - b["minutes"]["sleep"]), b["weight"]))
    sleeps = {
        key: activity_summary([d for d in days if (d["weekday"] >= 5) == weekend])["sleep"][
            "mean_min_all_days"
        ]
        for key, weekend in (("weekday", False), ("weekend", True))
    }
    return {
        "weighted_mean_abs_consecutive_sleep_change_min": sum(v * w for v, w in changes)
        / sum(w for _, w in changes)
        if changes
        else None,
        "consecutive_day_pairs": len(changes),
        "sleep_min_by_day_type": sleeps,
        "first_commute_start": _clock_mean(days, "commute", False),
        "morning_sleep_end": _clock_mean(days, "sleep", True),
    }


def _percentiles(samples: list[float]) -> list[float]:
    ordered = sorted(samples)
    return [ordered[math.floor(0.025 * (len(ordered) - 1))], ordered[math.ceil(0.975 * (len(ordered) - 1))]]


def paired_interval(differences: list[float]) -> list[float] | None:
    if len(differences) < 2:
        return None
    rng = random.Random(20261130)
    return _percentiles([fmean(rng.choices(differences, k=len(differences))) for _ in range(DRAWS)])


def household_cells(days: list[dict]) -> list[list[float]]:
    result: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for day in days:
        sums = result[day["house"]]
        sums[0] += day["minutes"]["sleep"] * day["weight"]
        sums[1] += day["weight"]
    return list(result.values())


def hierarchical_interval(sim_by_seed: list[list[dict]], reference: list[dict]) -> list[float] | None:
    """Sample seeds then households within each draw. Preserve each household's repeat days."""
    refs = household_cells(reference)
    sims = [household_cells(days) for days in sim_by_seed]
    if len(sims) < 2 or len(refs) < MIN_HOUSES or any(len(s) < MIN_HOUSES for s in sims):
        return None
    rng = random.Random(20261130)

    def draw(cells: list[list[float]]) -> float:
        selected = rng.choices(cells, k=len(cells))
        return sum(x for x, _ in selected) / sum(w for _, w in selected)

    return _percentiles(
        [fmean(draw(c) for c in rng.choices(sims, k=len(sims))) - draw(refs) for _ in range(DRAWS)]
    )


def comparisons(sim: list[dict], reference: list[dict]) -> dict:
    a, b = activity_summary(sim), activity_summary(reference)
    return {
        code: {
            "simulation": a[code],
            "reference": b[code],
            **{
                "difference_" + key: (
                    a[code][key] - b[code][key]
                    if a[code][key] is not None and b[code][key] is not None
                    else None
                )
                for key in (
                    "mean_min_all_days",
                    "mean_min_participant_days",
                    "participation_rate",
                    "time_share",
                )
            },
        }
        for code in sorted(ACTIVITIES)
    }
