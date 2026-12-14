"""Birth and death inside the city's existing households."""

from __future__ import annotations

import random

from gaworld.family import lifecycle, promote
from gaworld.family.narrative import family_brief
from gaworld.family.ties import apply_family_ties


def birth_key(event, household, day):
    # Fast-forward digests generate a fresh queue UUID on every normalization.
    # A household/day identifies that birth even when both parents describe it.
    identity = event.get("id") if event.get("created_by") != "fast_forward_digest" else None
    return f"{household}/event/{identity}" if identity else f"{household}/day/{day}"


def update_stage(child):
    age = child["age"]
    if age < 3:
        job, routine, employment = "婴幼儿", "由家人照料，进食、睡眠、玩耍。", "dependant"
    elif age < 6:
        job, routine, employment = "学龄前儿童", "由家人照料，参加学前活动。", "dependant"
    elif age < 18:
        job, routine, employment = promote.school_level(age), "上课学习，放学回家。", "student"
    elif age == 18 and child.get("family_dependant"):
        enrolled = bool(child.get("school_today"))
        job, routine, employment = (
            ("学生", "按学期安排学习。", "student")
            if enrolled
            else ("待业", "自主安排生活，寻找工作。", "unemployed")
        )
    else:
        return
    child.update(
        job=job, daily_life=routine, work_style=job, employment=employment, family_dependant=age < 18
    )
    child["ext"]["family"]["dependant"] = age < 18


def prepare_child(ctx, parent, record, key, day):
    """Construct a newborn before publishing changes to either side of the family."""
    registry = ctx.resident_registry
    # bear_child mutates the members list. Stage that change on a private copy.
    staging = dict(record, members=list(record.get("members", ())))
    rng = random.Random(f"{ctx.config.get('random_seed', 42)}:{key}")
    change = lifecycle.bear_child(staging, parent, day=day, rng=rng)
    if change is None:
        return None
    child_id = registry.next_id()
    member = change["member"]
    member.update(key=str(child_id), kind="agent", agent_id=child_id, born_in_run=True)
    entry = {
        "key": str(child_id),
        "household_id": record["household_id"],
        "kind": "child",
        "member": member,
        "holders": [parent],
    }
    child = promote.build_agent(entry, child_id)
    family = ctx.agent_ext(child, "family")
    family.update(promote.own_record(entry, child, {}))
    family["household_type"] = change["household_type"]
    child.update(
        born_in_run=True,
        student_status="非在读",
        education="未知",
        personality="",
        values="",
        family_today="",
    )
    update_stage(child)
    child["family"] = family_brief(family)
    child["family_facts"] = lifecycle.family_facts(family)
    apply_family_ties(child, family["members"], current_day=day)
    return child, change


def relatives_of(ctx, agent):
    for relative in ctx.resident_registry.residents.values():
        if relative is agent or (relative.get("resident_lifecycle") or {}).get("death_day") is not None:
            continue
        record = (relative.get("ext") or {}).get("family") or {}
        for member in record.get("members") or []:
            if member.get("kind") == "agent" and member.get("agent_id") == agent["id"]:
                yield relative, record, member


def caregiver(child, residents):
    """Choose one live, co-resident adult to accompany a dependent child."""
    family = (child.get("ext") or {}).get("family") or {}
    candidates = []
    for member in family.get("members", ()):
        person = residents.get(member.get("agent_id"))
        if (
            person is None
            or not member.get("coresident")
            or member.get("deceased")
            or int(person.get("age") or 0) < 18
        ):
            continue
        priority = 0 if member.get("role") in ("father", "mother", "parent") else 1
        candidates.append((priority, int(person["id"]), person))
    return min(candidates, key=lambda item: item[:2])[2] if candidates else None
