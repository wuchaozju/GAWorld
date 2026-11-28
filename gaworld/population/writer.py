"""Serialise a generated population into the files the simulator already reads.

The whole point of this format-matching exercise is that ``build_agent`` in
``generative_city_sim.py`` needs *no* changes: it wants one CSV row plus one
``## Profile NN｜Name`` Markdown block per agent, and that is exactly what
comes out of here.

Two details are easy to get wrong and both are load-bearing:

* the state CSV is read with ``encoding="utf-8-sig"``, so it must carry a BOM;
* ``parse_profile`` (``gaworld/sim/agents_loader.py``) extracts fields with
  regexes against the ``**基础信息**：…，NN岁，…居住…，`` shape, so the
  punctuation in the profile template is part of the contract.
"""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from pathlib import Path
from typing import Any

from gaworld.population.education import ENROLLED_STAGES, education_line
from gaworld.population.network import (
    CHILD_MAX_AGE,
    ELDER_MIN_AGE,
    HouseholdRecord,
    WorkplaceRecord,
)
from gaworld.population.schema import CSV_COLUMNS, STATE_VAR_KEYS, PopulationSpec
from gaworld.population.synth import Person

#: Phrase pools for the narrative sections. Generated profiles are templated
#: rather than LLM-authored: 500 LLM calls to write biographies would cost more
#: than the simulation they seed, and the fields ``parse_profile`` actually
#: reads are structural anyway.
_PERSONALITY = {
    "low_stress": "性格平和，情绪起伏不大，遇事偏向先观察再行动。",
    "high_stress": "对压力敏感，容易在工作节点和账单周期前后出现焦虑。",
    "outgoing": "外向健谈，习惯用社交排解情绪，朋友圈活跃。",
    "reserved": "偏内向，倾向独处消化情绪，很少主动表达不满。",
}
_DAILY = {
    "employed": "工作日节奏规律，通勤与工作占据主要时段；周末用于补觉、家务和少量社交。",
    "gig": "接单时间不固定，收入随单量波动，作息随平台高峰调整。",
    "student": "以学校课程和课后作业为主，周末有兴趣班或与同学活动。",
    "retired": "作息规律早起，日常以买菜、散步、社区活动和照看家人为主。",
    "unemployed": "白天时间较空，主要用于找工作、临时兼职和处理家事。",
    "homemaker": "以家庭照料为主，日常围绕采买、做饭和接送家人展开。",
}
_VALUES = {
    "high_voice": "关注公共事务，遇到不合理的情况会通过投诉或社交平台发声。",
    "low_voice": "对公共事务关注有限，除非直接影响到自己的生活才会去了解。",
}


def _region_daily(person: Person, traits: dict[str, Any] | None) -> str:
    """The local half of a resident's daily-life line.

    The routine itself is structural (a student's day differs from a
    gig worker's), but *where* it happens is not: the same schedule in a
    fishing town and a software park does not involve the same food, the same
    commute or the same local habit. The dossier supplies those, and each
    resident draws a different one — deterministically by id, so a rerun
    reproduces the same town.

    Habits are split in two because a habit is not universal: "骑电动车上下班"
    belongs to somebody who works, and putting it on an eight-year-old makes
    the profile quietly absurd. General habits go to everyone, work habits only
    to the ones who work.
    """
    if not traits:
        return ""
    general = [str(h).strip() for h in (traits.get("habits") or []) if str(h).strip()]
    work = [str(h).strip() for h in (traits.get("work_habits") or []) if str(h).strip()]
    if not general and not work:
        return ""
    working = person.employment == "employed" and person.age >= 18
    pool = work if (working and work) else general
    if not pool:
        pool = general or work
    index = (person.id - 1) % len(pool)
    bits = [pool[index]]
    food = [str(f).strip() for f in (traits.get("diet") or []) if str(f).strip()]
    if food:
        pick = food[index % len(food)]
        if pick and pick not in bits[0]:
            bits.append(f"饮食以{pick}为主")
    commuting = [str(c).strip() for c in (traits.get("commuting") or []) if str(c).strip()]
    if commuting and working:
        pick = commuting[person.id % len(commuting)]
        if pick:
            bits.append(f"出行靠{pick}")
    return "；".join(bits) + "。"


def _culture_daily(person: Person, traits: dict[str, Any] | None) -> str:
    """The cultural half of a resident's daily-life line.

    Rituals are the part of a culture that happens on a *schedule* — a Sunday
    mass, a Friday market run, a Lunar New Year visit to the elders — so they
    read naturally as part of a day.  The other cultural dimensions are
    traits and belong on the values line instead.

    Work culture is the exception: "本地盛行加班" describes a *working*
    resident's rhythm and means nothing on a schoolchild, so it is only shown
    to the ones who work.
    """
    if not traits:
        return ""
    working = person.employment == "employed" and person.age >= 18
    work = [str(w).strip() for w in (traits.get("culture_work") or []) if str(w).strip()]
    rituals = [str(r).strip() for r in (traits.get("culture_rituals") or []) if str(r).strip()]
    index = (person.id - 1) % max(len(rituals), 1)
    bits: list[str] = []
    if working and work:
        bits.append(work[index % len(work)])
    if rituals:
        bits.append(rituals[index % len(rituals)])
    return "；".join(bits)


def _short_clause(text: str, *, limit: int = 18) -> str:
    """The first clause of a dossier line, trimmed to a phrase.

    The dossier writes one line per trait, and a line can carry two thoughts
    ("宗族观念强，婚丧讲究老规矩").  Dropped into a sentence, the second one
    breaks it: "受宗族观念强，婚丧讲究老规矩影响，……" reads as two clauses
    fighting over the same "影响".  So only the head of the line is used.
    """
    head = str(text or "").split("，")[0].strip()
    return head[:limit]


def _region_values(traits: dict[str, Any] | None) -> str:
    """The local half of a resident's values line.

    Public attitudes are not uniform across China: a 侨乡 town where everyone
    has been abroad behaves differently from a 宗族 village. When the dossier
    says so, that shows up here — and only here, because the values clause is
    the one section of the profile that is pure prose and carries no parsing
    contract.

    The culture dossier adds the manners, the generational expectations and the
    local identity on top of the region's folk traits.  Each becomes its own
    short clause rather than being mashed into one sentence: "日常相处讲究
    先问吃饭没" and "本地认同是侨乡认同强" read; a single blended clause does
    not.
    """
    if not traits:
        return ""
    folk = [str(c).strip() for c in (traits.get("culture") or []) if str(c).strip()]
    etiquette = [str(c).strip() for c in (traits.get("culture_etiquette") or []) if str(c).strip()]
    identity = [str(c).strip() for c in (traits.get("culture_identity") or []) if str(c).strip()]
    generation = [str(c).strip() for c in (traits.get("culture_gender") or []) if str(c).strip()]
    clauses: list[str] = []
    if folk:
        # The folk trait is quoted whole: it is the region's own sentence and
        # the region test pins its exact wording.  The clauses added below are
        # new, so they may be trimmed to a phrase.
        clauses.append(f"受{folk[0]}影响")
    if etiquette:
        clauses.append(f"日常相处讲究{_short_clause(etiquette[0])}")
    if generation:
        clauses.append(f"观念上{_short_clause(generation[0])}")
    if identity:
        clauses.append(f"本地认同是{_short_clause(identity[0])}")
    if not clauses:
        return ""
    return "，".join(clauses) + "，公共事务上的态度也带着本地色彩。"


def _household_description(
    person: Person,
    household: HouseholdRecord,
    by_id: dict[int, Person],
) -> str:
    """Say who *this* resident lives with — from their own seat.

    A household *type* names the unit ("core family", "three generations
    under one roof"), not the person inside it. Stamping the type onto every
    member produced cards like a fourteen-year-old student reading "与配偶及
    子女同住" — a sentence no fourteen-year-old can be the subject of, and
    the fastest way to make a whole population look fabricated.

    So the wording follows the resident's role in the household, and the
    type only settles the *shape* of the family around them: a lone parent
    says so, a child names the generation above them, a spouse says who is
    under the same roof.
    """
    members = [by_id[i] for i in household.member_ids if i in by_id]
    children = [m for m in members if m.age <= CHILD_MAX_AGE]
    elders = [m for m in members if m.age >= ELDER_MIN_AGE]
    role = person.household_role or "head"

    if role == "child":
        if elders:
            return "与父母及祖辈同住"
        if household.type == "single_parent":
            return "与单亲家长同住"
        return "与父母同住"
    if role == "spouse":
        if children and elders:
            return "与配偶、子女及父母同住"
        if children:
            return "与配偶及子女同住"
        if elders:
            return "与配偶及父母同住"
        return "与配偶同住"
    if role == "grandparent":
        return "与子女及孙辈同住" if children else "与子女同住"
    if role == "roommate":
        return "与室友合租"
    # ``head``: the one adult the household rests on.
    if children and elders:
        return "与子女及父母同住"
    if children:
        return "单亲家庭，与子女同住"
    if elders:
        return "与父母同住"
    return "独居"


def _profile_block(
    person: Person,
    household: HouseholdRecord | None,
    traits: dict[str, Any] | None = None,
    by_id: dict[int, Person] | None = None,
) -> str:
    """One ``## Profile NN｜Name`` block matching the existing corpus format."""
    state = person.state
    personality_bits = [
        _PERSONALITY["high_stress"] if state["stress"] > 0.6 else _PERSONALITY["low_stress"],
        _PERSONALITY["outgoing"] if state["voice_propensity"] > 0.5 else _PERSONALITY["reserved"],
    ]
    if person.student_status in ENROLLED_STAGES or person.age < 18:
        daily_key = "student"
    elif person.employment == "employed":
        daily_key = "gig" if person.is_gig else "employed"
    elif person.age >= 65:
        daily_key = "retired"
    elif person.employment == "unemployed":
        daily_key = "unemployed"
    else:
        daily_key = "homemaker"

    if person.income_monthly > 0:
        income_text = f"月收入约 {person.income_monthly:,.0f} 元"
    else:
        income_text = "目前没有工资性收入"

    if household is not None:
        household_label = _household_description(person, household, by_id or {})
        social_text = (
            f"{household_label}（{len(household.member_ids)} 人户）；"
            f"当前在模拟内共有 {len(person.relationships)} 条社会关系。"
        )
    else:
        social_text = f"当前在模拟内共有 {len(person.relationships)} 条社会关系。"

    values_text = _VALUES["high_voice"] if state["voice_propensity"] > 0.5 else _VALUES["low_voice"]
    local_values = _region_values(traits)
    if local_values:
        values_text = values_text + local_values

    daily_text = _DAILY[daily_key]
    local_daily = _region_daily(person, traits)
    cultural_daily = _culture_daily(person, traits)
    if local_daily and cultural_daily:
        local_daily = local_daily.rstrip("。") + "；" + cultural_daily + "。"
    elif cultural_daily:
        local_daily = cultural_daily + "。"
    if local_daily:
        daily_text = daily_text + local_daily

    return (
        f"\n## Profile {person.id:02d}｜{person.name}\n"
        f"**基础信息**：{person.gender}，{person.age}岁，{person.hukou}户籍，"
        f"居住于{person.residence}。\n\n"
        f"**教育与收入背景**：{person.education}学历，{income_text}。\n\n"
        f"{education_line(person.education, person.student_status)}\n\n"
        f"**职业与工作节奏**：{person.job}\n\n"
        f"**性格与情绪特征**：{''.join(personality_bits)}\n\n"
        f"**日常生活与生活习惯**：{daily_text}\n\n"
        f"**社交网络情况**：{social_text}\n\n"
        f"**价值观与公共事务态度**：{values_text}\n\n"
        f"**研究增强变量初始化**：\n"
        f"- policy_sensitivity：{state['policy_sensitivity']:.2f}\n"
        f"- platform_dependence：{state['platform_dependence']:.2f}\n"
        f"- risk_preference：{state['risk_preference']:.2f}\n"
        f"- voice_propensity：{state['voice_propensity']:.2f}\n"
        f"- mobility_intent：{state['mobility_intent']:.2f}\n\n"
        f"**核心状态变量**：emotion {state['emotion']:.2f}｜stress {state['stress']:.2f}｜"
        f"econ_security {state['econ_security']:.2f}｜city_identity {state['city_identity']:.2f}\n"
        f"\n---\n"
    )


def render_state_csv(people: list[Person]) -> str:
    """Rows in the exact column order of ``data/hangzhou_agents_state_init.csv``."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for person in people:
        writer.writerow(
            [
                person.id,
                person.name,
                person.gender,
                person.age,
                person.hukou,
                person.residence,
                person.education,
                person.student_status,
                person.job,
                person.employment,
                person.industry,
                f"{person.income_monthly:.0f}",
                *[f"{person.state[key]:.2f}" for key in STATE_VAR_KEYS],
            ]
        )
    return buffer.getvalue()


def render_profiles_markdown(
    spec: PopulationSpec,
    people: list[Person],
    households: list[HouseholdRecord],
    traits: dict[str, Any] | None = None,
) -> str:
    """Render the profiles file.

    ``traits`` is the region's local texture (habits, food, commuting, customs)
    as plain data — see :meth:`gaworld.city.region.RegionProfile.traits`.
    It is passed in rather than imported so this module stays independent of
    the city layer, and omitted entirely for a city with no dossier.
    """
    household_by_id = {h.id: h for h in households}
    by_id = {p.id: p for p in people}
    header = (
        f"# {spec.name} 生成式智能体 Profiles（{len(people)}人）\n\n"
        f"> 由 `gaworld.population` 依据参数化人口规格自动生成"
        f"（preset={spec.preset}，seed={spec.seed}）。所有人物均为虚构。\n"
        f"> 结构与 `data/hangzhou_profiles_with_names.md` 一致，可直接被 `build_agent` 读取。\n\n"
        f"---\n"
    )
    blocks = [
        _profile_block(person, household_by_id.get(person.household_id), traits, by_id) for person in people
    ]
    return header + "".join(blocks)


def build_manifest(
    spec: PopulationSpec,
    people: list[Person],
    households: list[HouseholdRecord],
    workplaces: list[WorkplaceRecord],
    report: dict[str, Any],
    findings: list[Any],
) -> dict[str, Any]:
    """Reproducibility record: spec, seeds, fit quality, validation outcome."""
    return {
        "generator": "gaworld.population",
        "schema_version": "1.1",
        "spec": spec.to_dict(),
        "counts": {
            "people": len(people),
            "households": len(households),
            "workplaces": len(workplaces),
            "household_types": dict(Counter(h.type for h in households)),
        },
        "report": report,
        "findings": [f.to_dict() for f in findings],
    }


def write_population(
    output_dir: Path | str,
    spec: PopulationSpec,
    people: list[Person],
    households: list[HouseholdRecord],
    workplaces: list[WorkplaceRecord],
    report: dict[str, Any],
    findings: list[Any],
    traits: dict[str, Any] | None = None,
) -> dict[str, Path]:
    """Write CSV + Markdown + manifest; return the paths actually written."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)

    csv_path = directory / f"{spec.name}_state_init.csv"
    md_path = directory / f"{spec.name}_profiles.md"
    manifest_path = directory / f"{spec.name}_manifest.json"

    # utf-8-sig: the simulator reads the state CSV with a BOM-aware codec.
    csv_path.write_text(render_state_csv(people), encoding="utf-8-sig")
    md_path.write_text(render_profiles_markdown(spec, people, households, traits), encoding="utf-8")
    manifest_path.write_text(
        json.dumps(
            build_manifest(spec, people, households, workplaces, report, findings),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"state_csv": csv_path, "profiles_md": md_path, "manifest": manifest_path}


__all__ = [
    "build_manifest",
    "render_profiles_markdown",
    "render_state_csv",
    "write_population",
]
