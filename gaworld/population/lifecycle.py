"""World-local resident identities and day-end demographic transitions."""

from __future__ import annotations

import csv
import math
from collections.abc import Iterable
from hashlib import blake2b
from pathlib import Path
from typing import Any
from uuid import uuid4

from gaworld.health.model import age_of
from gaworld.kernel import Plugin

NAMESPACE = "resident_lifecycle"
PRESCHOOL_AGE = 3
DEATH_RULE = "age-health-v1"


def enabled(config: dict) -> bool:
    return bool((config.get(NAMESPACE) or {}).get("enabled"))


def needs_caregiver(agent: dict) -> bool:
    return "birth_day" in (agent.get(NAMESPACE) or {}) and age_of(agent) < PRESCHOOL_AGE


def validate(config: dict) -> None:
    if not enabled(config):
        return
    distributed = config.get("distributed") or {}
    if (config.get("cluster") or {}).get("enabled") or (
        distributed.get("enabled") and distributed.get("local_agent_ids")
    ):
        raise ValueError(
            "resident_lifecycle requires a single world registry; cluster node rosters are separate"
        )
    for name in ("family", "health", "life_events"):
        if not (config.get(name) or {}).get("enabled", True):
            raise ValueError(f"resident_lifecycle requires {name}.enabled")
    cfg = config[NAMESPACE]
    for name, default, lower, upper in (
        ("annual_mortality", 0.0005, 0.0, 1.0),
        ("age_doubling_years", 8.0, 1.0, 200.0),
        ("frailty_multiplier", 2.0, 0.0, 100.0),
    ):
        value = cfg.get(name, default)
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not lower <= value <= upper:
            raise ValueError(f"resident_lifecycle.{name} must be between {lower} and {upper}")


class ResidentRegistry:
    """Keep archived residents and newborns independently of the current action roster."""

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self.queue_run_id = uuid4().hex
        self.seed_max_id = 0
        self.residents: dict[int, dict] = {}
        self.births: dict[str, int] = {}

    def bind(self, agents: Iterable[dict]) -> None:
        residents = {}
        births = {}
        for agent in agents:
            number = int(agent["id"])
            if number in residents:
                raise ValueError(f"duplicate resident ID {number}")
            residents[number] = agent
            key = (agent.get(NAMESPACE) or {}).get("birth_key")
            if key:
                if key in births:
                    raise ValueError(f"duplicate birth registration {key}")
                births[key] = number
        # All members carry the origin, including newly born residents, so an
        # archive consisting entirely of the next generation is still replayable.
        for field, attr in (("world_seed", "seed"), ("queue_run_id", "queue_run_id")):
            saved = {a[NAMESPACE][field] for a in residents.values() if field in a.get(NAMESPACE, {})}
            if len(saved) > 1:
                raise ValueError(f"resident roster contains conflicting {field} values")
            value = next(iter(saved), getattr(self, attr))
            setattr(self, attr, value)
            for agent in residents.values():
                agent.setdefault(NAMESPACE, {})[field] = value
        self.residents = residents
        self.births = births

    def next_id(self) -> int:
        return 1 + max(self.seed_max_id, max(self.residents, default=0))

    def register_birth(self, key: str, child: dict, day: int) -> int:
        if key in self.births:
            return self.births[key]
        number = int(child["id"])
        if number in self.residents:
            raise ValueError(f"resident ID {number} already registered")
        child.setdefault(NAMESPACE, {}).update(
            birth_key=key,
            birth_day=day,
            settled_day=day,
            world_seed=self.seed,
            queue_run_id=self.queue_run_id,
        )
        self.residents[number] = child
        self.births[key] = number
        return number

    def active(self, day: int) -> list[dict]:
        """Residents available at the opening of this simulation day."""
        result = []
        for agent in self.residents.values():
            life = agent.get(NAMESPACE) or {}
            if life.get("birth_day", -1) < day <= life.get("death_day", math.inf) and day < life.get(
                "removed_day", math.inf
            ):
                result.append(agent)
        return result


def daily_mortality(agent: dict, cfg: dict) -> float:
    """Scenario hazard rises with age and lower physical health; annual_mortality is the base risk."""
    base = cfg.get("annual_mortality", 0.0005)
    if base in (0, 1):
        return float(base)
    age = min(200, age_of(agent))
    phys = float((agent.get("state") or {}).get("phys_health", 0.85))
    frailty = 1 + cfg.get("frailty_multiplier", 2.0) * (1 - min(1.0, max(0.0, phys)))
    exposure = 2 ** (max(0, age - 30) / cfg.get("age_doubling_years", 8.0))
    return -math.expm1(math.log1p(-base) * exposure * frailty / 365)


def _retire_social_contacts(registry: ResidentRegistry, deceased: dict) -> None:
    target = str(deceased["id"])
    for peer in registry.residents.values():
        if peer is deceased or "death_day" in (peer.get(NAMESPACE) or {}):
            continue
        for field in ("social_neighbors", "_recent_social_partners"):
            if peer.get(field):
                peer[field] = [number for number in peer[field] if str(number) != target]
        ties = peer.get("relationships") or {}
        for key in (target, deceased["id"]):
            if key in ties:
                peer.setdefault(NAMESPACE, {}).setdefault("archived_ties", {})[target] = ties.pop(key)


class ResidentLifecyclePlugin(Plugin):
    id = NAMESPACE

    def setup(self, ctx: Any) -> None:
        if not enabled(ctx.config):
            return
        self.registry = ctx.resident_registry = ResidentRegistry()
        self.directory = Path((ctx.config.get("records") or {}).get("output_dir", "output/records"))
        ctx.bus.on("agents.built", self._bind, priority=-100, critical=True)
        ctx.bus.on("on_simulation_start", self._start, priority=-105, critical=True)
        ctx.bus.on("resident.birth", self._publish, priority=-100, critical=True)
        ctx.bus.on("on_day_end", self._settle, priority=-80, critical=True)

    def _bind(self, hook: dict) -> None:
        cfg = hook["sim"].config
        self.registry.seed = cfg.get("random_seed", 42)
        seed_file = cfg.get("csv_path")
        if seed_file and Path(seed_file).is_file():
            with Path(seed_file).open(encoding="utf-8-sig", newline="") as stream:
                self.registry.seed_max_id = max((int(row["id"]) for row in csv.DictReader(stream)), default=0)
        self.registry.bind(hook["agents"])

    def _start(self, hook: dict) -> None:
        from gaworld.events.life import prepare_lifecycle_queue

        ctx = hook["sim"]
        completed = int(hook.get("day", 1)) - 1
        ctx.extras["resident_event_delivery"] = prepare_lifecycle_queue(
            ctx.config,
            self.registry.queue_run_id,
            completed,
            restored=bool(hook.get("resident_roster_restored")),
        )
        self._publish({"day": completed})

    def _publish(self, hook: dict) -> None:
        from gaworld.population.lifecycle_report import write_snapshot

        write_snapshot(self.directory, int(hook["day"]), self.registry.residents.values())

    def _settle(self, hook: dict) -> None:
        ctx = hook["sim"]
        end = int(hook["day"])
        start = end - int(hook.get("period_days") or 1) + 1
        cfg = ctx.config[self.id]
        seed = self.registry.seed
        for agent in list(self.registry.residents.values()):
            life = agent.setdefault(NAMESPACE, {})
            if "death_day" in life or "removed_day" in life:
                continue
            first = max(start, life.get("settled_day", start - 1) + 1)
            for day in range(first, end + 1):
                years, agent["_age_days"] = divmod(int(agent.get("_age_days") or 0) + 1, 365)
                life["settled_day"] = day
                if years:
                    agent["age"] = age_of(agent) + years
                    ctx.bus.emit("resident.birthday", agent=agent, day=day)
                risk = daily_mortality(agent, cfg)
                token = f"{DEATH_RULE}:{seed}:{agent['id']}:{day}".encode()
                draw = int.from_bytes(blake2b(token, digest_size=8).digest(), "big")
                if draw < risk * (1 << 64):
                    life.update(death_day=day, death_age=agent.get("age"), death_rule=DEATH_RULE)
                    ctx.bus.emit("resident.death", agent=agent, day=day)
                    _retire_social_contacts(self.registry, agent)
                    break
        self._publish(hook)
