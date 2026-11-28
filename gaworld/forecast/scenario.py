"""The forecast question, normalized: city, horizon, event, seeds, sample.

The horizon is expressed in *steps*, because a step is what the simulator
actually runs: one day for short horizons, one month for long ones. The
target day is then read off the same ``plan_horizon`` the simulator uses, so
the forecast and the run can never disagree about when the event lands.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from gaworld.forecast.events import EventSpec, resolve_event

#: Preset horizons. ``unit`` decides how long a step is; ``after_steps`` is
#: how many steps of aftermath the shock world is observed for.
HORIZONS: dict[str, dict[str, Any]] = {
    "1w": {"label": "一周后", "unit": "day", "span_steps": 7, "after_steps": 7},
    "1m": {"label": "一个月后", "unit": "month", "span_steps": 1, "after_steps": 2},
    "3m": {"label": "三个月后", "unit": "month", "span_steps": 3, "after_steps": 2},
    "6m": {"label": "半年后", "unit": "month", "span_steps": 6, "after_steps": 2},
    "12m": {"label": "一年后", "unit": "month", "span_steps": 12, "after_steps": 2},
}

#: How many days one step of each unit covers. Used only to plan a horizon
#: that is long enough to hold the requested number of steps.
DAYS_PER_STEP = {"day": 1, "month": 31, "year": 366}

MAX_HORIZON_DAYS = 365
MAX_DAY_GRANULARITY_DAYS = 14
SEED_CHOICES = (3, 5, 8)
RESIDENT_CHOICES = (6, 12, 18, 24)
DEFAULT_SEEDS = 3
DEFAULT_RESIDENTS = 12


@dataclass(frozen=True)
class Scenario:
    """One normalized forecast question."""

    city: str
    city_name: str
    event: EventSpec
    horizon: str
    horizon_label: str
    unit: str
    span_steps: int
    after_steps: int
    total_steps: int
    total_days: int
    event_day: int
    event_step: int
    seeds: int
    residents: int
    seed: int
    provider: str
    agent_ids: tuple[int, ...]
    start_date: str

    @property
    def post_steps(self) -> range:
        """The steps after the event lands — where its effect shows up."""
        return range(self.span_steps, self.total_steps)

    def to_dict(self) -> dict[str, Any]:
        return {
            "city": self.city,
            "city_name": self.city_name,
            "event": self.event.to_dict(),
            "horizon": self.horizon,
            "horizon_label": self.horizon_label,
            "unit": self.unit,
            "span_steps": self.span_steps,
            "after_steps": self.after_steps,
            "total_steps": self.total_steps,
            "total_days": self.total_days,
            "event_day": self.event_day,
            "event_step": self.event_step,
            "seeds": self.seeds,
            "residents": self.residents,
            "seed": self.seed,
            "provider": self.provider,
            "agent_ids": list(self.agent_ids),
            "start_date": self.start_date,
        }


def sim_start_date() -> date:
    """The simulator's first day, read from the same config it reads."""
    from gaworld.core.sim_calendar import parse_sim_start_date
    from gaworld.settings import CONFIG

    calendar = CONFIG.get("calendar") or {}
    return parse_sim_start_date(calendar.get("start_date", "today"))


def plan_steps(unit: str, span_steps: int, after_steps: int, start: date) -> list[Any]:
    """The simulator's own step plan, truncated to the requested steps.

    ``plan_horizon`` clips its last period to the horizon it is given, so the
    plan is built over a horizon one step longer than needed and truncated —
    every period that survives is a full one.
    """
    from gaworld.sim.longrun import plan_horizon

    total_steps = span_steps + after_steps
    guess = (total_steps + 1) * DAYS_PER_STEP.get(unit, 31)
    periods = plan_horizon(1, guess, unit, start_date=start)
    return periods[:total_steps]


def _resolve_horizon(raw: Any) -> tuple[str, str, str, int, int]:
    """``(key, label, unit, span_steps, after_steps)`` for a preset or a custom span."""
    if isinstance(raw, str) and raw.strip():
        key = raw.strip()
        preset = HORIZONS.get(key)
        if preset is None:
            raise ValueError("未知的时间跨度，请用 1w / 1m / 3m / 6m / 12m 或自定义天数")
        return (
            key,
            preset["label"],
            preset["unit"],
            int(preset["span_steps"]),
            int(preset["after_steps"]),
        )

    if isinstance(raw, dict):
        days: Any = raw.get("days")
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise ValueError("自定义跨度需要一个整数天数") from None
        if days < 1:
            raise ValueError("跨度至少是 1 天")
        if days > MAX_HORIZON_DAYS:
            raise ValueError(f"跨度最多 {MAX_HORIZON_DAYS} 天")
        if days <= MAX_DAY_GRANULARITY_DAYS:
            return ("custom", f"{days} 天后", "day", days, 7)
        span_steps = max(1, int(days / 30 + 0.5))
        return ("custom", f"约 {span_steps} 个月后", "month", span_steps, 2)

    raise ValueError("请选择时间跨度")


def _city_entry(cities: list[dict[str, Any]], wanted: str) -> dict[str, Any] | None:
    for item in cities:
        if str(item.get("slug") or item.get("id") or "") == wanted:
            return item
    for item in cities:
        if str(item.get("name") or "") == wanted:
            return item
    return None


def normalize_scenario(
    payload: dict[str, Any],
    *,
    cities: list[dict[str, Any]] | None = None,
    today: str | None = None,
) -> Scenario:
    """Validate a forecast request into a :class:`Scenario`."""
    if not isinstance(payload, dict):
        raise ValueError("预测请求必须是对象")

    if cities is None:
        from gaworld.interview.roster import city_catalogue

        cities = city_catalogue()

    # The default world is a city like any other; its slug is the empty
    # string. So "no city given" is not the same question as "the empty
    # city" — only a missing key is a missing city.
    if "city" not in payload:
        raise ValueError("请选择一个城市")
    wanted = str(payload.get("city") or "").strip()
    entry = _city_entry(cities, wanted)
    if entry is None:
        raise ValueError("请选择一个城市" if not wanted else f"找不到城市「{wanted}」")
    city = str(entry.get("slug") or entry.get("id") or wanted)
    city_name = str(entry.get("name") or city)

    event = resolve_event(str(payload.get("event") or ""), payload.get("custom_event"))

    key, label, unit, span_steps, after_steps = _resolve_horizon(payload.get("horizon"))

    seeds = int(payload.get("seeds") or DEFAULT_SEEDS)
    if seeds not in SEED_CHOICES:
        raise ValueError(f"种子数只能是 {', '.join(str(item) for item in SEED_CHOICES)}")
    residents = int(payload.get("residents") or DEFAULT_RESIDENTS)
    if residents not in RESIDENT_CHOICES:
        raise ValueError(f"居民样本只能是 {', '.join(str(item) for item in RESIDENT_CHOICES)}")
    seed = int(payload.get("seed") or 20261120)

    start = sim_start_date()
    periods = plan_steps(unit, span_steps, after_steps, start)
    if len(periods) < span_steps + after_steps:
        raise ValueError("时间跨度算不出足够的步数")
    event_day = int(periods[span_steps - 1].end_day)
    total_days = int(periods[-1].end_day)

    target = start + timedelta(days=event_day - 1)
    limit = date.fromisoformat(today) if today else date.today()
    if target <= limit:
        raise ValueError("目标时刻必须在未来")

    return Scenario(
        city=city,
        city_name=city_name,
        event=event,
        horizon=key,
        horizon_label=label,
        unit=unit,
        span_steps=span_steps,
        after_steps=after_steps,
        total_steps=span_steps + after_steps,
        total_days=total_days,
        event_day=event_day,
        event_step=span_steps - 1,
        seeds=seeds,
        residents=residents,
        seed=seed,
        provider=str(payload.get("provider") or "").strip(),
        agent_ids=tuple(int(item) for item in (payload.get("agent_ids") or [])),
        start_date=start.isoformat(),
    )


def estimate_calls(scenario: Scenario) -> dict[str, int]:
    """How many model calls a run will make, before it starts.

    One brief per resident per step per world, one environment generation
    per step per world, one appraisal per resident in each shocked world,
    one judgement per world that has near-misses to read, and one
    rehearsal call per resident.
    """
    worlds = scenario.seeds * 2
    briefs = worlds * scenario.total_steps * scenario.residents
    environment = worlds * scenario.total_steps
    appraisal = scenario.seeds * scenario.residents
    judgement = worlds
    rehearsal = scenario.residents
    return {
        "worlds": worlds,
        "steps": scenario.total_steps,
        "residents": scenario.residents,
        "briefs": briefs,
        "environment": environment,
        "appraisal": appraisal,
        "judgement": judgement,
        "rehearsal": rehearsal,
        "total": briefs + environment + appraisal + judgement + rehearsal,
    }


def list_horizons() -> list[dict[str, Any]]:
    """The preset horizons, for the page."""
    return [
        {"key": key, "label": value["label"], "unit": value["unit"], "span_steps": value["span_steps"]}
        for key, value in HORIZONS.items()
    ]


__all__ = [
    "DEFAULT_RESIDENTS",
    "DEFAULT_SEEDS",
    "HORIZONS",
    "MAX_HORIZON_DAYS",
    "RESIDENT_CHOICES",
    "SEED_CHOICES",
    "Scenario",
    "estimate_calls",
    "list_horizons",
    "normalize_scenario",
    "plan_steps",
    "sim_start_date",
]
