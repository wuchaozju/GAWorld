"""公共服务实体：学校、医院、诊所与政务窗口。

地点这一半地图已经有了 —— ``education`` / ``medical`` / ``clinic`` /
``government`` 分类的 POI，「学习」「看病」本来就解析到它们。缺的是**服务
属性**：质量、容量、覆盖，以及政府为它出的那笔钱。

三件事决定居民用得好不好：

* **质量** —— 政府按片区摊出来的日常预算换来的。
* **可达性** —— 好学校但太远，通勤长，净收益可能是负的。
* **达标线** —— ``quality >= 0.5`` 才算达标；不达标的效果按比例打折，
  并留下一件具体的不满。
"""

from __future__ import annotations

from typing import Any

#: POI 类别 → 服务种类。
KIND_OF: dict[str, str] = {
    "education": "school",
    "medical": "hospital",
    "clinic": "clinic",
    "government": "office",
}

#: 服务种类 → 哪一笔预算养它。
BUDGET_OF: dict[str, str] = {
    "school": "education_budget_daily",
    "hospital": "health_budget_daily",
    "clinic": "health_budget_daily",
    "office": "security_budget_daily",
}

#: 质量低于这条线算不达标。
SERVICE_FLOOR = 0.5

#: 每天每元预算能换多少质量（按片区人口折算前）。
QUALITY_PER_UNIT = 0.0002

#: 通勤超过这个分钟数，服务的净收益归零。
COMMUTE_LIMIT_MINUTES = 90.0

#: 通勤在这个范围内不影响效果：再近的路也得去。
COMFORT_MINUTES = 20

#: 一次有效的学校服务把技能推进多少。
LEARNING_STEP = 0.02


def profile_for(node: dict[str, Any], owner: str = "government") -> dict[str, Any] | None:
    """The service profile of a POI, or ``None`` if it is not a service."""
    category = str((node or {}).get("category") or "").lower()
    kind = KIND_OF.get(category)
    if kind is None:
        return None
    return {
        "id": str(node.get("id") or ""),
        "name": str(node.get("name") or ""),
        "kind": kind,
        "owner": str(owner or "government"),
        "quality": 0.0,
        "slots": 120,
        "coverage": str(node.get("district") or ""),
        "fee": 0.0,
    }


def allocate(
    profiles: dict[str, dict[str, Any]],
    budgets: dict[str, Any],
    population: dict[str, int],
) -> None:
    """Spread the day's service budgets over the services they cover.

    A private service is not lifted by the government's money: the
    government only holds those to a standard.
    """
    for profile in (profiles or {}).values():
        budget_key = BUDGET_OF.get(str(profile.get("kind") or ""))
        if budget_key is None:
            continue
        try:
            budget = float((budgets or {}).get(budget_key, 0.0) or 0.0)
        except (TypeError, ValueError):
            budget = 0.0
        if budget <= 0 or str(profile.get("owner") or "government") != "government":
            continue
        covered = int((population or {}).get(str(profile.get("coverage") or ""), 0) or 0)
        if covered <= 0:
            # Nobody lives there: the money has nobody to reach.
            continue
        lift = budget / covered * QUALITY_PER_UNIT
        profile["quality"] = round(min(1.0, float(profile.get("quality") or 0.0) + lift), 4)


def reach_of(travel_minutes: int) -> float:
    """How much of the service a resident can still get out of the trip.

    A short commute costs nothing — they would go anyway. A long one eats
    into the benefit, and past the limit there is nothing left to gain.
    """
    try:
        minutes = int(travel_minutes or 0)
    except (TypeError, ValueError):
        minutes = 0
    if minutes <= COMFORT_MINUTES:
        return 1.0
    span = max(1.0, COMMUTE_LIMIT_MINUTES - COMFORT_MINUTES)
    return round(max(0.0, 1.0 - (minutes - COMFORT_MINUTES) / span), 4)


def deliver(
    profile: dict[str, Any],
    agent: dict[str, Any],
    travel_minutes: int = 0,
) -> dict[str, Any]:
    """Settle one resident's use of a service.

    Returns ``served`` / ``effect`` / ``grievance``. A service that is too
    far away costs more than it gives, so the effect is zero and the
    resident has a grievance about the distance instead.
    """
    quality = float((profile or {}).get("quality") or 0.0)
    name = str((profile or {}).get("name") or "那个地方")
    reach = reach_of(travel_minutes)
    if reach <= 0:
        return {
            "served": True,
            "effect": 0.0,
            "grievance": f"去{name}太远了，来回要 {int(travel_minutes or 0)} 分钟",
        }
    if quality >= SERVICE_FLOOR:
        return {"served": True, "effect": reach, "grievance": ""}
    effect = round(max(0.0, quality / SERVICE_FLOOR) * reach, 4)
    return {
        "served": True,
        "effect": effect,
        "grievance": f"{name}的服务质量太差了",
    }


def learning_gain(current: float, effect: float) -> float:
    """The skill a resident walks away with.

    The service does not teach; it makes the resident's own learning
    faster. A poor school slows it down.
    """
    value = float(current or 0.0) + LEARNING_STEP * max(0.0, float(effect or 0.0))
    return round(min(1.0, value), 4)


def recovery_factor(effect: float) -> float:
    """How much faster a resident recovers when the clinic is any good.

    A resident who has not used a clinic gets the ordinary rate: this is
    about the quality of the care they actually received, not a penalty
    for living somewhere without one.
    """
    value = max(0.0, min(1.0, float(effect or 0.0)))
    if value <= 0:
        return 1.0
    return round(1.0 + 0.5 * value, 4)


__all__ = [
    "BUDGET_OF",
    "COMMUTE_LIMIT_MINUTES",
    "KIND_OF",
    "SERVICE_FLOOR",
    "allocate",
    "deliver",
    "learning_gain",
    "profile_for",
    "recovery_factor",
]
