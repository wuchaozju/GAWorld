"""Experiment and world specifications, plus the per-world config overrides.

An *experiment* is a set of worlds that share everything except what happens
in them. Sharing is the point: the seed, the cohort, the horizon and the model
are fixed across worlds so any divergence at the end is attributable to the
events, not to sampling noise. What a world is free to change is its event
list and — for policy-shaped questions rather than incident-shaped ones — a
patch on the simulation config.

The override builder is deliberately the *only* place that knows how a world
is isolated on disk. Every path a run writes to (memory, logs, state, vector
db, visualization) is redirected under the world's own directory, because two
worlds sharing a memory dir would silently contaminate each other's history —
the failure mode looks like "the intervention had no effect", which is exactly
the answer the experiment is supposed to produce honestly.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from gaworld.city.config import run_root_overrides
from gaworld.settings.overrides import deep_update
from gaworld.settings.work_technology import technology_config
from gaworld.worldrun.config import RESERVED_CONFIG_KEYS

#: Authoritative definition lives in ``gaworld.worldrun`` (Phase 9): this
#: module re-exports it so PW call sites keep their import path.
_RESERVED_CONFIG_KEYS_SOURCE = "gaworld.worldrun"

_SLUG_RE = re.compile(r"[^0-9A-Za-z一-鿿]+")
_ID_RE = re.compile(r"[^0-9A-Za-z_-]+")
_TIME_RE = re.compile(r"^\d{1,2}:\d{2}$")

#: Roles a world may declare. Only ``placebo`` changes the analysis.
WORLD_ROLES: frozenset[str] = frozenset({"", "baseline", "treatment", "placebo"})


def slugify(text: str, *, fallback: str = "experiment", limit: int = 40) -> str:
    cleaned = _SLUG_RE.sub("_", str(text or "").strip()).strip("_")
    return cleaned[:limit] if cleaned else fallback


def _world_id(text: str, index: int) -> str:
    cleaned = _ID_RE.sub("-", str(text or "").strip()).strip("-").lower()
    return cleaned[:32] if cleaned else f"w{index + 1}"


@dataclass
class WorldSpec:
    """One branch of an experiment: a label, its events, its config patch."""

    id: str
    label: str
    events: list[dict[str, Any]] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    note: str = ""
    #: ``treatment`` / ``placebo`` / ``baseline``, or empty. A placebo world
    #: bounds the noise the counterfactual estimates are judged against.
    role: str = ""
    #: Optional intensity, so worlds can be read as a dose–response series.
    dose: float | None = None
    #: Optional checkpoint directory to seed this world from (§23, additive).
    #: ``None`` keeps the historical fresh-start semantics.
    seed_from_checkpoint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "events": [dict(item) for item in self.events],
            "config": dict(self.config),
            "note": self.note,
            "role": self.role,
            "dose": self.dose,
            "seed_from_checkpoint": self.seed_from_checkpoint,
        }


@dataclass
class ExperimentSpec:
    """A set of worlds plus the settings every world shares."""

    name: str
    worlds: list[WorldSpec]
    baseline_id: str
    sim_days: int | None = None
    agent_ids: list[int] = field(default_factory=list)
    seed: int = 42
    llm_provider: str | None = None
    fast: bool = False
    execution_mode: str = ""
    max_parallel: int = 2
    note: str = ""

    @property
    def slug(self) -> str:
        return slugify(self.name)

    def world(self, world_id: str) -> WorldSpec | None:
        for item in self.worlds:
            if item.id == world_id:
                return item
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "note": self.note,
            "sim_days": self.sim_days,
            "agent_ids": list(self.agent_ids),
            "seed": self.seed,
            "llm_provider": self.llm_provider,
            "fast": self.fast,
            "execution_mode": self.execution_mode,
            "max_parallel": self.max_parallel,
            "baseline_id": self.baseline_id,
            "worlds": [item.to_dict() for item in self.worlds],
        }


def _int_or_none(value: Any, label: str, *, minimum: int | None = None) -> int | None:
    if value in ("", None):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} 必须是整数")
    if minimum is not None and number < minimum:
        raise ValueError(f"{label} 不能小于 {minimum}")
    return number


def normalize_event(raw: Any, *, where: str) -> dict[str, Any]:
    """Coerce one event into the ``policy_events`` shape the simulator reads."""
    if not isinstance(raw, dict):
        raise ValueError(f"{where}：事件必须是对象")
    name = str(raw.get("name", "")).strip()
    if not name:
        raise ValueError(f"{where}：事件缺少名称")
    day = _int_or_none(raw.get("day"), f"{where}·{name} 的 day", minimum=1)
    if day is None:
        raise ValueError(f"{where}·{name}：缺少事件日 day")
    time_value = str(raw.get("time", "10:00")).strip() or "10:00"
    if not _TIME_RE.match(time_value):
        raise ValueError(f"{where}·{name}：时间需要形如 09:30")
    return {
        "day": day,
        "time": time_value,
        "name": name,
        "description": str(raw.get("description", "")).strip(),
    }


def sanitize_world_config(raw: Any, *, where: str) -> dict[str, Any]:
    """Drop reserved keys from a per-world config patch.

    Rejecting rather than silently dropping: a user who typed ``random_seed``
    into a world patch is trying to do something the experiment design cannot
    honour, and a quiet drop would hand them a report that looks fine.
    """
    if raw in (None, "", {}):
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"{where}：config 必须是对象")
    conflicts = sorted(set(raw) & RESERVED_CONFIG_KEYS)
    if conflicts:
        raise ValueError(
            f"{where}：config 不能覆盖实验级设置 {', '.join(conflicts)}（它们是各世界之间的对照基准）"
        )
    if "civic_window" in raw:
        from gaworld.public_sector.civic_window import opening_periods

        opening_periods(raw["civic_window"])
    if "work_technology" in raw:
        technology_config(raw["work_technology"])
    return dict(raw)


def normalize_experiment(payload: Any) -> ExperimentSpec:
    """Validate a browser/CLI payload into an :class:`ExperimentSpec`."""
    if not isinstance(payload, dict):
        raise ValueError("实验定义必须是对象")

    raw_worlds = payload.get("worlds")
    if not isinstance(raw_worlds, list) or len(raw_worlds) < 2:
        raise ValueError("至少需要 2 个平行世界才能比较")
    if len(raw_worlds) > 8:
        raise ValueError("一次最多比较 8 个平行世界")

    worlds: list[WorldSpec] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_worlds):
        if not isinstance(raw, dict):
            raise ValueError(f"第 {index + 1} 个世界必须是对象")
        label = str(raw.get("label", "")).strip() or f"世界 {index + 1}"
        world_id = _world_id(raw.get("id") or label, index)
        if world_id in seen:
            world_id = f"{world_id}-{index + 1}"
        seen.add(world_id)
        where = f"世界「{label}」"
        events = [normalize_event(item, where=where) for item in (raw.get("events") or [])]
        events.sort(key=lambda item: (item["day"], item["time"]))
        role = str(raw.get("role") or "").strip().lower()
        if role not in WORLD_ROLES:
            raise ValueError(f"{where}：role 只能是 treatment / placebo / baseline")
        dose = raw.get("dose")
        if dose in ("", None):
            dose = None
        else:
            try:
                dose = float(dose)
            except (TypeError, ValueError):
                dose = math.nan
            if not math.isfinite(dose):
                raise ValueError(f"{where}：dose 必须是数字")
        worlds.append(
            WorldSpec(
                id=world_id,
                label=label,
                events=events,
                config=sanitize_world_config(raw.get("config"), where=where),
                note=str(raw.get("note", "")).strip(),
                role=role,
                dose=dose,
                seed_from_checkpoint=(
                    str(raw["seed_from_checkpoint"]).strip()
                    if raw.get("seed_from_checkpoint") not in (None, "")
                    else None
                ),
            )
        )

    baseline_id = str(payload.get("baseline_id", "")).strip()
    if baseline_id and baseline_id not in seen:
        raise ValueError(f"基准世界 {baseline_id} 不在世界列表中")
    if not baseline_id:
        declared = [item.id for item in worlds if item.role == "baseline"]
        if declared:
            baseline_id = declared[0]
    if not baseline_id:
        # Default to the first world with no events — that is what "baseline"
        # means here — and fall back to the first world when every world has
        # events (a design where all branches are interventions is legitimate).
        empty = [item.id for item in worlds if not item.events]
        baseline_id = empty[0] if empty else worlds[0].id

    agent_ids: list[int] = []
    for value in payload.get("agent_ids") or []:
        number = _int_or_none(value, "agent_ids 中的元素")
        if number is not None:
            agent_ids.append(number)

    execution_mode = str(payload.get("execution_mode") or "")
    if execution_mode not in ("", "tick", "lean_tick", "daily_brief", "civic_window", "wage_relief"):
        raise ValueError("未知 execution_mode")
    sim_days = _int_or_none(payload.get("sim_days"), "sim_days", minimum=1)
    if execution_mode == "civic_window":
        from gaworld.public_sector.civic_window import FOLLOWUP_DAYS

        sim_days = sim_days or FOLLOWUP_DAYS
        if sim_days > FOLLOWUP_DAYS:
            raise ValueError(f"窗口实验观察期为 1 至 {FOLLOWUP_DAYS} 天")
        if any(set(w.config) != {"civic_window"} or not w.config["civic_window"].get("enabled")
               or w.events or w.seed_from_checkpoint for w in worlds):
            raise ValueError("窗口专项实验只接受已启用的窗口配置，各世界从同一份居民名单开始")
    if execution_mode == "wage_relief":
        from gaworld.legal.wage_relief import DAYS

        sim_days = sim_days or DAYS
        if sim_days > DAYS or len(worlds) != 2:
            raise ValueError("欠薪实验需要两个世界，随访 1 至 14 天")
        flags = []
        for world in worlds:
            option = world.config.get("wage_relief")
            if (set(world.config) != {"wage_relief"} or not isinstance(option, dict)
                    or "direct_link" not in option or set(option) - {"direct_link", "accepted_first"}
                    or any(type(value) is not bool for value in option.values())
                    or world.events or world.seed_from_checkpoint):
                raise ValueError("欠薪实验只支持通知直达入口和已受理优先两项设置")
            flags.append((option["direct_link"], option.get("accepted_first", False)))
        if set(flags) not in ({(False, False), (True, False)}, {(True, False), (True, True)}):
            raise ValueError("请仅比较通知入口，或在两组均有入口时比较已受理优先清偿")
    return ExperimentSpec(
        name=str(payload.get("name", "")).strip() or "平行世界实验",
        note=str(payload.get("note", "")).strip(),
        worlds=worlds,
        baseline_id=baseline_id,
        sim_days=sim_days,
        agent_ids=agent_ids,
        seed=_int_or_none(payload.get("seed"), "seed") or 42,
        llm_provider=(str(payload.get("llm_provider")).strip() or None)
        if payload.get("llm_provider")
        else None,
        fast=bool(payload.get("fast")),
        execution_mode=execution_mode,
        max_parallel=max(1, min(4, _int_or_none(payload.get("max_parallel"), "max_parallel") or 2)),
    )


def world_overrides(
    spec: ExperimentSpec,
    world: WorldSpec,
    world_dir: str,
    *,
    base_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Config overrides that isolate ``world`` on disk and inject its events.

    ``base_config`` supplies the ambient ``policy_events`` (events already
    configured for every run) and the LLM routing table used when the
    experiment forces one provider. It is optional so tests and the CLI can
    build overrides without importing the simulator.
    """
    base_config = base_config or {}
    ambient = [dict(item) for item in base_config.get("policy_events", []) if isinstance(item, dict)]
    # Every runtime path moves under the world, from the one table cities and
    # user worlds use too. `reset` clears several of them (records, diaries,
    # life events, …): one left at its default would point at the shared tree,
    # and forking a world would wipe the operator's live run. That includes the
    # intervention queue, so concurrent worlds don't overwrite one manifest.
    overrides: dict[str, Any] = run_root_overrides(world_dir)
    deep_update(
        overrides,
        {
            "visualization": {
                "enabled": True,
                "site_path": base_config.get("visualization", {}).get("site_path", "site/simviz/index.html"),
            },
            "policy_events": ambient + [dict(item) for item in world.events],
            "stateful": True,
            "random_seed": int(spec.seed),
            "distributed": {"enabled": False},
        },
    )

    if spec.sim_days is not None:
        overrides["sim_days"] = int(spec.sim_days)
    if spec.agent_ids:
        overrides["agent_ids"] = list(spec.agent_ids)

    mode = spec.execution_mode or ("lean_tick" if spec.fast else "tick")
    if mode == "lean_tick":
        # Same trade as ``compare-event --fast``: fewer LLM calls per agent-day
        # so a local model can cover a longer horizon, at the cost of fidelity.
        overrides["fos_fast_mode"] = {
            "deterministic_cognition": True,
            "skip_daily_summary": True,
            "skip_daily_diary": True,
        }
        if "agent_ids" not in overrides:
            from gaworld.settings.overrides import coerce_positive_int_list

            overrides["agent_ids"] = coerce_positive_int_list(base_config.get("agent_ids", [1, 2, 3]))

    if mode == "daily_brief":
        overrides["long_run"] = {"enabled": True, "unit": "day", "brief_llm": True}
        overrides["simulate_realtime"] = False

    if spec.llm_provider:
        routing = base_config.get("llm", {}).get("routing", {})
        task_map = routing.get("tasks", {})
        # Reconciled Dev + §24 semantics, distinguished by entry type:
        # - a plain-string ambient agent entry is a weak default-level
        #   assignment — the forced provider overrides it (Dev: a forked
        #   counterfactual world is pinned uniformly);
        # - a structured dict entry (explicit provider+model pin) is an
        #   operator decision — §24: it is preserved verbatim, never
        #   flattened, so the Phase-4 precedence explicit>agent>task>default
        #   still routes that agent deliberately.
        # An empty ``fallback`` keeps the no-silent-substitution policy.
        forced = (
            {str(key): str(spec.llm_provider) for key in task_map}
            if isinstance(task_map, dict)
            else {}
        )
        ambient_agents = (
            routing.get("agents") if isinstance(routing.get("agents"), dict) else {}
        )
        kept_agents = {
            str(key): (entry if isinstance(entry, dict) else str(spec.llm_provider))
            for key, entry in ambient_agents.items()
        }
        overrides["llm"] = {
            "routing": {
                "default": str(spec.llm_provider),
                "tasks": forced,
                "agents": kept_agents,
                "fallback": [],
            }
        }

    # World-level patch last: it is the thing the experiment is varying, so it
    # wins over the shared defaults above (minus the reserved keys, which
    # `sanitize_world_config` already rejected).
    for key, value in world.config.items():
        if isinstance(value, dict) and isinstance(overrides.get(key), dict):
            merged = dict(overrides[key])
            merged.update(value)
            overrides[key] = merged
        else:
            overrides[key] = value
    # Nested path keys (``economy.output_dir`` …) are not reserved one by one;
    # pin them again so no patch can move a world's output back into the shared tree.
    deep_update(overrides, run_root_overrides(world_dir))
    if mode == "daily_brief":
        deep_update(
            overrides,
            {"long_run": {"enabled": True, "unit": "day", "brief_llm": True}, "simulate_realtime": False},
        )
    if spec.execution_mode in ("tick", "lean_tick"):
        deep_update(overrides, {"long_run": {"enabled": False, "unit": "day"}})
    # Forks are counterfactuals: none of them may post to the real Moltbook
    # under the base population's accounts (N worlds would post N times).
    deep_update(overrides, {"moltbook": {"enabled": False}})
    return overrides


__all__ = [
    "RESERVED_CONFIG_KEYS",
    "WORLD_ROLES",
    "ExperimentSpec",
    "WorldSpec",
    "normalize_event",
    "normalize_experiment",
    "sanitize_world_config",
    "slugify",
    "world_overrides",
]
