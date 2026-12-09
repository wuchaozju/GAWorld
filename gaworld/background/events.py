"""User-defined, additive daily indicators for matched background residents."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from gaworld.interview.runner import AskFn

from .interview import StaleInterview, ask_scenarios
from .population import DISTRICTS
from .readout import PAGE_SIZE
from .store import World


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError(f"名称或单位需填写 1 至 {limit} 个字符。")
    return value.strip()


def _int(value: object, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"规则数值须为 {low} 至 {high} 的整数。")
    return value


@dataclass(frozen=True)
class Rule:
    start: int
    end: int
    group: str
    district: int
    change: int

    @classmethod
    def parse(cls, row: dict) -> Rule:
        if not isinstance(row, dict) or row.get("group") not in ("all", "employed", "not_employed"):
            raise ValueError("请选择有效的居民群体。")
        start = _int(row.get("start"), 1, 730)
        return cls(
            start,
            _int(row.get("end"), start, 730),
            row["group"],
            _int(row.get("district"), 0, DISTRICTS),
            _int(row.get("change"), -100_000, 100_000),
        )


@dataclass(frozen=True)
class Indicator:
    metric: str
    unit: str
    baseline: int
    rules: tuple[Rule, ...]

    @classmethod
    def parse(cls, spec: dict) -> Indicator:
        if (
            not isinstance(spec, dict)
            or not isinstance(spec.get("rules"), list)
            or not 1 <= len(spec["rules"]) <= 12
        ):
            raise ValueError("请设置 1 至 12 条事件规则。")
        return cls(
            _text(spec.get("metric"), 40),
            _text(spec.get("unit"), 16),
            _int(spec.get("baseline"), -1_000_000, 1_000_000),
            tuple(Rule.parse(row) for row in spec["rules"]),
        )

    def changes(self, day: int) -> np.ndarray:
        """Daily per-person differences, indexed by day, home district and employment."""
        changes = np.zeros((day, DISTRICTS, 2), dtype=np.int64)
        for rule in self.rules:
            homes = slice(rule.district - 1, rule.district) if rule.district else slice(None)
            jobs = {"all": slice(None), "employed": slice(1, 2), "not_employed": slice(0, 1)}[rule.group]
            changes[rule.start - 1 : rule.end, homes, jobs] += rule.change
        return changes


@dataclass(frozen=True)
class Event:
    title: str
    indicators: tuple[Indicator, ...]

    @classmethod
    def parse(cls, spec: dict) -> Event:
        if not isinstance(spec, dict):
            raise ValueError("请输入场景配置。")
        # Legacy manifests store a single indicator alongside the event title.
        rows = spec.get("indicators", [spec])
        if not isinstance(rows, list) or not 1 <= len(rows) <= 6:
            raise ValueError("每个场景支持 1 至 6 个指标。")
        indicators = tuple(Indicator.parse(row) for row in rows)
        if len({item.metric.casefold() for item in indicators}) != len(indicators):
            raise ValueError("请为每个指标设置不同的名称。")
        return cls(_text(spec.get("title"), 80), indicators)

    def definition(self) -> dict:
        return {
            "title": self.title,
            "indicators": [
                {
                    "metric": i.metric,
                    "unit": i.unit,
                    "baseline": i.baseline,
                    "rules": [asdict(r) for r in i.rules],
                }
                for i in self.indicators
            ],
        }


class EventWorld:
    def __init__(self, path: Path, event: Event):
        self.store = World(path)
        self.event = event

    def advance(self, day: int) -> int:
        # Rules and the roster are immutable. Only the observed horizon needs advancing.
        with self.store.edit() as pop:
            pop.days.extend({"day": d} for d in range(pop.day + 1, day + 1))
            return pop.day

    def view(self, district: int | None, offset: int, resident: int | None, indicator: int = 0) -> dict:
        if not 0 <= indicator < len(self.event.indicators):
            raise ValueError("该场景没有此指标。")
        measure = self.event.indicators[indicator]
        with self.store.read() as pop:
            changes = measure.changes(pop.day)
            sums = changes.sum(axis=0)
            reached = np.any(changes != 0, axis=0)
            home = pop.columns["home"]
            jobs = pop.columns["employed"].astype(np.intp)
            counts = np.bincount(home.astype(np.intp) * 2 + jobs, minlength=DISTRICTS * 2).reshape(
                DISTRICTS, 2
            )
            summary = []
            for item in self.event.indicators:
                totals = sums if item is measure else item.changes(pop.day).sum(axis=0)
                delta = int((counts * totals).sum())
                baseline_total = item.baseline * pop.day * pop.scenario.size
                summary.append(
                    {
                        "metric": item.metric,
                        "unit": item.unit,
                        "baseline": baseline_total,
                        "event": baseline_total + delta,
                        "delta": delta,
                    }
                )
            districts = []
            for i, counts_by_job in enumerate(counts):
                size = int(counts_by_job.sum())
                delta = int(counts_by_job @ sums[i])
                baseline = size * pop.day * measure.baseline
                districts.append(
                    {
                        "id": i + 1,
                        "population": size,
                        "people": int(counts_by_job @ reached[i]),
                        "baseline": baseline,
                        "event": baseline + delta,
                        "delta": delta,
                    }
                )
            person = None
            daily = []
            if resident is not None:
                index = pop.index(resident)
                district = int(home[index]) + 1
                person = {"id": f"bg:{resident}", "home_district": district, "employed": bool(jobs[index])}
                daily = self._daily(measure.baseline, changes[:, district - 1, jobs[index]])
            district = district or max(districts, key=lambda d: (d["people"], d["population"]))["id"]
            members = np.flatnonzero(home == district - 1)
            hit = reached[district - 1, jobs[members]]
            members = np.concatenate((members[hit], members[~hit]))
            if resident is not None:
                offset = int(np.flatnonzero(members == resident - 1)[0]) // PAGE_SIZE * PAGE_SIZE
            return {
                "kind": "event",
                "paired": True,
                "day": pop.day,
                "config": {"size": pop.scenario.size, "seed": pop.scenario.seed},
                "event": {**self.event.definition(), **asdict(measure)},
                "indicator": indicator,
                "summary": summary,
                "district": district,
                "districts": districts,
                "offset": offset,
                "page_size": PAGE_SIZE,
                "member_count": len(members),
                "resident": person,
                "residents": [
                    {"number": int(i) + 1, "delta": int(sums[district - 1, jobs[i]])}
                    for i in members[offset : offset + PAGE_SIZE]
                ],
                "journeys": daily,
                "history": [r for r in pop.interviews if r["resident"] == resident],
                "interviewed": list(dict.fromkeys(f"bg:{r['resident']}" for r in reversed(pop.interviews))),
            }

    @staticmethod
    def _daily(baseline: int, values: np.ndarray) -> list[dict]:
        return [
            {"day": d, "baseline": baseline, "event": baseline + int(v), "delta": int(v)}
            for d, v in enumerate(values, 1)
        ]

    def interview(
        self, number: int, *, ask: AskFn, source: str, question: str, expected_day: int, request_id: str
    ) -> dict:
        with self.store.edit() as pop:
            identity = {
                "resident": number,
                "day": expected_day,
                "source": source,
                "question": question,
                "request_id": request_id,
            }
            for record in pop.interviews:
                if record["request_id"] == request_id:
                    if any(record[k] != v for k, v in identity.items()):
                        raise StaleInterview("请求编号已用于另一轮采访。")
                    return record
            if pop.day != expected_day:
                raise StaleInterview("场景日期已变化，请刷新后重新采访。")
            i = pop.index(number)
            home = int(pop.columns["home"][i])
            employed = int(pop.columns["employed"][i])
            uid = f"bg:{number}"
            personas = {}
            records: dict[str, dict] = {"baseline": {}, "event": {}}
            for measure in self.event.indicators:
                values = measure.baseline + measure.changes(pop.day)[:, home, employed]
                starts = np.r_[0, np.flatnonzero(np.diff(values)) + 1]
                records["event"][measure.metric] = {
                    "单位": measure.unit,
                    "日期区间和每日值": [
                        [int(start) + 1, int(end), int(values[start])]
                        for start, end in zip(starts, np.r_[starts[1:], pop.day], strict=True)
                    ],
                }
                records["baseline"][measure.metric] = {
                    "单位": measure.unit,
                    "日期区间和每日值": [[1, pop.day, measure.baseline]],
                }
            for arm, condition in (("baseline", "未实施事件"), ("event", self.event.title)):
                personas[arm] = (
                    f"你是居民 {uid}，居住在片区 {home + 1}。请用第一人称根据自己的记录作答。"
                    f"场景：{condition}。每组三个数代表起日、末日和区间内每天的指标值。"
                    "记录以外的经历请说不清楚。\n" + json.dumps(records[arm], ensure_ascii=False)
                )
            record = {**identity, "answers": ask_scenarios(uid, personas, question, ask)}
            pop.interviews.append(record)
            return record
