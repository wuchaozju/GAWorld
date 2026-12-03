"""City-specific academic calendars and versioned program requirements."""

from __future__ import annotations

import itertools
from calendar import monthrange
from datetime import date, timedelta
from hashlib import sha256

from gaworld.core.clock import time_str_to_minutes

STAGES = {"学前", "小学", "初中", "普高", "中职", "大专", "本科", "硕士", "博士"}
STATUS = {"普高": "高中/中专", "中职": "高中/中专"}
DEGREES = {
    "小学": "小学及以下",
    "普高": "高中/中专",
    "中职": "高中/中专",
    "硕士": "硕士及以上",
    "博士": "硕士及以上",
}


def rank(seed, *parts):
    return sha256(repr((seed, *parts)).encode()).hexdigest()


def six_months_after(value):
    month = value.month + 5
    year = value.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(value.day, monthrange(year, month)[1]))


def calendar_terms(terms, year):
    """Return real date pairs, including terms that finish the following year."""
    for opening, closing in terms:
        start = date.fromisoformat(f"{year}-{opening}")
        finish = date.fromisoformat(f"{year + (closing < opening)}-{closing}")
        yield start, finish


def teaching_days(start, end):
    if end < start:
        return 0
    weeks, extra = divmod((end - start).days + 1, 7)
    return weeks * 5 + sum((start + timedelta(days=i)).weekday() < 5 for i in range(extra))


def default_programs():
    programs = {}
    for key, school, stage, terms in (
        ("preschool", "社区幼儿园", "学前", 6),
        ("primary", "中心小学", "小学", 12),
        ("middle", "初级中学", "初中", 6),
        ("high", "普通高中", "普高", 6),
        ("vocational", "职业学校", "中职", 6),
        ("college", "职业学院", "大专", 6),
        ("nursing", "城市大学", "本科", 8),
        ("accounting", "城市大学", "本科", 8),
        ("masters", "城市大学", "硕士", 6),
        ("doctorate", "城市大学", "博士", 8),
    ):
        entry = {
            "初中": ["小学及以下"],
            "普高": ["初中"],
            "中职": ["初中"],
            "大专": ["高中/中专", "大专", "本科", "硕士及以上"],
            "本科": ["高中/中专", "大专", "本科", "硕士及以上"],
            "硕士": ["本科", "硕士及以上"],
            "博士": ["硕士及以上"],
        }.get(stage, [])
        programs[key] = {
            "entry_degrees": entry,
            "school": school,
            "stage": stage,
            "capacity": 30,
            "terms": terms,
            "name": {"nursing": "护理", "accounting": "会计"}.get(key, stage),
            "department": {
                "nursing": "护理学院",
                "accounting": "商学院",
                "masters": "研究生院",
                "doctorate": "研究生院",
            }.get(key, ""),
            "version": 1,
            "courses": [
                {
                    "id": f"core-{term}",
                    "name": f"第{term}学期课程",
                    "semester": term,
                    "slot": "am",
                    "credits": 4,
                }
                for term in range(1, terms + 1)
            ],
        }
    programs["nursing"]["practice"] = {"provider": "教学医院", "capacity": 8}
    programs["vocational"]["practice"] = {"provider": "实训基地", "capacity": 12}
    for key in ("masters", "doctorate"):
        programs[key].update(mentors={"导师组": 4}, milestones=["开题", "中期评审", "结题"])
    return programs


def validate(cfg):
    if (
        cfg.get("aid_source", "firms") not in ("government", "firms")
        or type(cfg.get("aid_budget_cents", 0)) is not int
        or cfg.get("aid_budget_cents", 0) < 0
    ):
        raise ValueError("education aid requires a finite nonnegative budget and a named source")
    programs = cfg["programs"]
    if not isinstance(programs, dict) or not programs:
        raise ValueError("education.programs requires at least one program")
    spans = sorted(pair for year in (2024, 2025) for pair in calendar_terms(cfg["terms"], year))
    if not spans or any(right[0] <= left[1] for left, right in itertools.pairwise(spans)):
        raise ValueError("education terms must be nonempty and disjoint")
    providers = {}
    for key, p in programs.items():
        if not key or not p.get("school") or p.get("stage") not in STAGES:
            raise ValueError(f"invalid education program {key}")

        def count(value, minimum=0, program_id=key):
            if type(value) is not int or not minimum <= value <= 10**12:
                raise ValueError(f"invalid education quantity in {program_id}")

        count(p.get("class_size", 30), 1)
        count(p["terms"], 1)
        count(p["capacity"])
        for field in ("tuition_cents", "aid_cents", "overlap_cents", "min_credits", "support_capacity"):
            count(p.get(field, 0))
        count(p.get("practice", {}).get("capacity", 0))
        if "practice" in p:
            provider = p["practice"].get("provider")
            if (
                not isinstance(provider, str)
                or not provider
                or providers.setdefault(provider, p["practice"]["capacity"]) != p["practice"]["capacity"]
            ):
                raise ValueError(f"each placement provider requires one shared capacity in {key}")
        for limit in p.get("mentors", {}).values():
            count(limit)
        courses = p.get("courses", [])
        ids = {c["id"] for c in courses}
        if len(ids) != len(courses):
            raise ValueError(f"duplicate course in {key}")
        for course in courses:
            slot = course.get("slot", "am")
            if slot not in ("am", "pm", "practice", "club"):
                minute = time_str_to_minutes(slot)
                if minute is None or int(slot[3:]) > 59 or minute > 1394:
                    raise ValueError(f"invalid class time in {key}")
            if not 0 <= course.get("min_attendance", 0.75) <= 1:
                raise ValueError(f"invalid attendance threshold in {key}")
            count(course.get("credits", 1), 1)
            count(course.get("capacity", p["capacity"]))
            if not set(course.get("requires", [])).issubset(ids) or course["id"] in course.get(
                "requires", []
            ):
                raise ValueError(f"invalid prerequisites in {key}")
    for opts in cfg.get("students", {}).values():
        if any(k not in programs for field in ("choices", "next_choices") for k in opts.get(field, [])):
            raise ValueError("student choices reference an unknown program")
