"""Sample residents from a researched cohort distribution.

The research pass answers in *shares* ("60% 25-34 岁"); a resident needs exact
values. This module draws them, deterministically: every random draw comes
from a named sub-stream keyed by ``(seed, cohort id, resident index, stream)``,
so editing one dimension's shares does not reshuffle everybody's income, and
the same seed always produces the same cohort.

Three things are worth stating because each one is a way a generated
population can quietly become nonsense:

**Declared fallbacks, never silent ones.** A dimension with no evidence falls
back to :data:`~gaworld.cohort.schema.FALLBACK_SHARES` (or stays empty for
income / job / housing), and the result reports which dimensions did so. The
panel shows that list; it is not buried here.

**Education and enrolment are repaired, not sampled blindly.** A 19-year-old
"本科毕业" or a 17-year-old 硕士在读 is rejected by
:func:`gaworld.population.education.validate_education`, which is the same
rule the Studio applies when a human edits a resident. Repairs are counted and
reported rather than hidden.

**Narrative comes from the group's own phrase pools.** Each resident draws one
line per pool, so a cohort of 50 does not read as 50 copies of one sentence —
and no model call is made per resident.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from gaworld.cohort.schema import (
    AGE_CEILING,
    FALLBACK_SHARES,
    INCOME_CEILING,
    NARRATIVE_KEYS,
    CohortProfile,
    band_ceiling,
    parse_band,
)
from gaworld.economy.finance import JOB_INDUSTRY_MAP
from gaworld.population.education import ENROLLED_STAGES, validate_education
from gaworld.population.locale import DEFAULT_LOCALE, LocaleProfile, compose_name
from gaworld.population.schema import STATE_VAR_KEYS
from gaworld.population.synth import derive_rng

#: Hard ceiling on one batch. The panel's own limit is lower; this exists so a
#: hand-written API call cannot rewrite a whole city's seed in one request.
MAX_SIZE = 500

#: The education an enrolled stage presupposes, so a repair can keep the
#: enrolment (a 本科在读 student's highest *completed* degree is 高中/中专)
#: instead of discarding it. :func:`validate_education` stays the authority —
#: a candidate is only accepted once that function agrees.
_PREREQUISITE = {"大专": "高中/中专", "本科": "高中/中专", "硕士": "本科", "博士": "本科"}

_NEUTRAL_STATE = {key: (0.55 if key == "emotion" else 0.5) for key in STATE_VAR_KEYS}

_NOT_WORKING = re.compile(r"退休|无业|家庭照料|全职妈妈|全职爸爸")
_JOBLESS = re.compile(r"失业|待业|求职")


@dataclass
class SampledCohort:
    """One batch of residents, ready to be created."""

    residents: list[dict[str, Any]] = field(default_factory=list)
    #: Dimensions that had no evidence and used a declared default (or stayed
    #: empty). Shown by the panel before anything is written.
    fallbacks: list[str] = field(default_factory=list)
    #: How many residents needed an education/enrolment repair.
    repaired: int = 0
    seed: int = 42
    size: int = 0

    def summary(self) -> dict[str, Any]:
        return {
            "size": self.size,
            "seed": self.seed,
            "fallbacks": list(self.fallbacks),
            "repaired": self.repaired,
            "repairs": [
                {"index": item["index"], "notes": item["notes"]}
                for item in self.residents
                if item.get("notes")
            ][:20],
        }


def _rng(seed: int, cohort_id: str, index: int, stream: str) -> np.random.Generator:
    return derive_rng(int(seed), f"cohort::{cohort_id}::{index}::{stream}")


def _pick(shares: Mapping[str, float], rng: np.random.Generator) -> str:
    """One label, weighted. Sorted so an edited panel cannot reshuffle draws."""
    items = sorted(((label, weight) for label, weight in shares.items() if weight > 0), key=lambda kv: kv[0])
    if not items:
        return ""
    total = sum(weight for _, weight in items)
    roll = float(rng.random()) * total
    acc = 0.0
    for label, weight in items:
        acc += weight
        if roll <= acc:
            return label
    return items[-1][0]


def _shares_for(profile: CohortProfile, key: str, fallbacks: list[str]) -> dict[str, float]:
    dim = profile.dimension(key)
    if dim.usable:
        return dim.shares
    if key in FALLBACK_SHARES:
        if key not in fallbacks:
            fallbacks.append(key)
        return FALLBACK_SHARES[key]
    if key not in fallbacks:
        fallbacks.append(key)
    return {}


def _repair_education(education: str, status: str, age: int) -> tuple[str, str, int, list[str]]:
    """Make (education, status, age) pass :func:`validate_education`.

    Tries the sampled triple first, then the prerequisite education for an
    enrolled stage, then dropping the enrolment, then unknown — each at the
    sampled age and, if needed, at the youngest age that works.
    """
    candidates: list[tuple[str, str]] = [(education, status)]
    if status in _PREREQUISITE:
        candidates.append((_PREREQUISITE[status], status))
    candidates.append((education, "非在读"))
    candidates.append(("未知", "非在读"))
    for age_try in range(int(age), AGE_CEILING + 1):
        for edu, stage in candidates:
            try:
                validate_education(edu, stage, age_try)
            except ValueError:
                continue
            notes = []
            if (edu, stage, age_try) != (education, status, int(age)):
                notes.append(f"学籍规则修正：{education}/{status}/{age}岁 → {edu}/{stage}/{age_try}岁")
            return edu, stage, age_try, notes
    return "未知", "非在读", int(age), ["学籍规则无法满足，已置为未知/非在读"]


def _employment(title: str, enrolled: bool, income: float | None) -> str:
    if enrolled:
        return "not_in_labor_force"
    if _JOBLESS.search(title or ""):
        return "unemployed"
    if _NOT_WORKING.search(title or ""):
        return "not_in_labor_force"
    if not title or title == "待补充":
        return ""
    if income is None:
        return "employed"
    return "employed" if income > 0 else "not_in_labor_force"


def _industry(title: str, employment: str) -> str:
    if employment != "employed":
        return ""
    for industry, keywords in JOB_INDUSTRY_MAP.items():
        if any(word in (title or "") for word in keywords):
            return industry
    return ""


def _draw(pool: list[str], rng: np.random.Generator) -> str:
    return pool[int(rng.integers(len(pool)))] if pool else ""


def _income_text(income: float | None) -> str:
    if income is None:
        return "收入水平未检索到证据"
    if income <= 0:
        return "目前没有工资性收入"
    return f"月收入约 {income:,.0f} 元"


def _fallback_personality(state: dict[str, float]) -> str:
    stress = (
        "对压力敏感，容易在节点和账单前后焦虑。"
        if state["stress"] > 0.6
        else "情绪起伏不大，遇事先观察再行动。"
    )
    voice = (
        "外向健谈，习惯用社交排解情绪。" if state["voice_propensity"] > 0.5 else "偏内向，很少主动表达不满。"
    )
    return stress + voice


def _fallback_daily(enrolled: bool, title: str, hours: str) -> str:
    if enrolled:
        return "以课程和作业为主，周末用于社团、兼职或与同学活动。"
    if hours:
        return f"工作日围绕{title}展开，{hours}，周末用于补觉、家务和少量社交。"
    return f"工作日围绕{title}展开，作息相对规律，周末用于家务和少量社交。"


def _one(
    profile: CohortProfile,
    index: int,
    *,
    seed: int,
    cohort_id: str,
    locale: LocaleProfile,
    fallback_residence: str,
    used_names: set[str],
    fallbacks: list[str],
) -> tuple[dict[str, Any], list[str]]:
    notes: list[str] = []

    gender = (
        _pick(_shares_for(profile, "gender", fallbacks), _rng(seed, cohort_id, index, "gender")) or "未知"
    )
    is_male = gender != "女"

    age_label = _pick(_shares_for(profile, "age", fallbacks), _rng(seed, cohort_id, index, "age"))
    age_band = parse_band(age_label, ceiling=float(AGE_CEILING)) if age_label else None
    low, high = age_band or (18.0, 34.0)
    age = round(float(_rng(seed, cohort_id, index, "age_value").uniform(low, high)))
    age = max(16, min(AGE_CEILING, age))

    education = _pick(_shares_for(profile, "education", fallbacks), _rng(seed, cohort_id, index, "education"))
    status = _pick(_shares_for(profile, "student_status", fallbacks), _rng(seed, cohort_id, index, "student"))
    education, status, age, edu_notes = _repair_education(education or "未知", status or "非在读", age)
    notes.extend(edu_notes)
    enrolled = status in ENROLLED_STAGES

    hukou = _pick(_shares_for(profile, "hukou", fallbacks), _rng(seed, cohort_id, index, "hukou")) or "未知"
    marital = (
        _pick(_shares_for(profile, "marital", fallbacks), _rng(seed, cohort_id, index, "marital")) or "未知"
    )
    residence = (
        _pick(_shares_for(profile, "residence", fallbacks), _rng(seed, cohort_id, index, "residence"))
        or fallback_residence
    )

    title = _pick(_shares_for(profile, "job", fallbacks), _rng(seed, cohort_id, index, "job"))
    if not title:
        title = "学生" if enrolled else (profile.group or "待补充")
    hours = _pick(_shares_for(profile, "work_hours", fallbacks), _rng(seed, cohort_id, index, "hours"))
    job_line = f"{title}（{hours}）" if hours else title

    income: float | None = None
    income_label = _pick(
        _shares_for(profile, "income_monthly", fallbacks), _rng(seed, cohort_id, index, "income")
    )
    if income_label:
        ceiling, open_multiple = band_ceiling("income_monthly")
        band = parse_band(income_label, ceiling=ceiling, open_multiple=open_multiple)
        if band:
            drawn = float(_rng(seed, cohort_id, index, "income_value").uniform(band[0], band[1]))
            income = float(min(INCOME_CEILING, max(0.0, round(drawn / 100.0) * 100.0)))

    employment = _employment(title, enrolled, income)
    industry = _industry(title, employment)

    state: dict[str, float] = {}
    state_rng = _rng(seed, cohort_id, index, "state")
    for key in STATE_VAR_KEYS:
        mean = profile.state_means.get(key, _NEUTRAL_STATE[key])
        value = mean + profile.state_sd * float(state_rng.normal())
        state[key] = round(max(0.0, min(1.0, value)), 2)

    narrative_rng = _rng(seed, cohort_id, index, "narrative")
    pools = {key: list(profile.narrative.get(key) or []) for key in NARRATIVE_KEYS}

    personality = _draw(pools["personality"], narrative_rng) or _fallback_personality(state)
    voice = _draw(pools["voice"], narrative_rng)
    if voice:
        personality = personality.rstrip("。") + "；" + voice
    daily_life = _draw(pools["daily_life"], narrative_rng) or _fallback_daily(enrolled, title, hours)
    values = _draw(pools["values"], narrative_rng) or "关注与自身直接相关的公共事务，对不合理的安排会留意。"
    concerns = _draw(pools["concerns"], narrative_rng)
    if concerns:
        values = values.rstrip("。") + "；" + concerns
    social_bits = [
        bit
        for bit in (
            marital if marital != "未知" else "",
            _draw(pools["social_context"], narrative_rng) or "社交圈以同事、同学与同乡为主",
        )
        if bit
    ]
    social_network = "；".join(social_bits) + "。"

    name_rng = _rng(seed, cohort_id, index, "name")
    name = compose_name(locale, is_male, name_rng)
    for _ in range(20):
        if name not in used_names:
            break
        name = compose_name(locale, is_male, name_rng)
    used_names.add(name)

    payload: dict[str, Any] = {
        "name": name,
        "gender": gender,
        "age": age,
        "hukou": hukou,
        "residence": residence,
        "job": job_line,
        "education": education,
        "student_status": status,
        "employment": employment,
        "industry": industry,
        "monthly_income": "" if income is None else f"{income:.0f}",
        "education_income": f"{education}学历，{_income_text(income)}",
        "personality": personality,
        "daily_life": daily_life,
        "values": values,
        "social_network": social_network,
        "state": state,
    }
    return payload, notes


def sample_cohort(
    profile: CohortProfile,
    size: int,
    *,
    seed: int = 42,
    locale: LocaleProfile | None = None,
    fallback_residence: str = "杭州",
) -> SampledCohort:
    """Draw *size* residents from *profile*.

    Deterministic for a given ``(profile, size, seed)``: the same cohort and
    seed always produce the same people, so a panel can preview a batch and
    then write exactly what it showed.
    """
    size = max(1, min(int(size), MAX_SIZE))
    cohort_id = profile.id or profile.group or "cohort"
    locale = locale or DEFAULT_LOCALE
    fallbacks: list[str] = []
    used_names: set[str] = set()
    residents: list[dict[str, Any]] = []
    repaired = 0
    for index in range(size):
        payload, notes = _one(
            profile,
            index,
            seed=seed,
            cohort_id=cohort_id,
            locale=locale,
            fallback_residence=fallback_residence,
            used_names=used_names,
            fallbacks=fallbacks,
        )
        repaired += 1 if notes else 0
        residents.append({"index": index, "payload": payload, "notes": notes})
    return SampledCohort(
        residents=residents, fallbacks=fallbacks, repaired=repaired, seed=int(seed), size=size
    )


__all__ = ["MAX_SIZE", "SampledCohort", "sample_cohort"]
