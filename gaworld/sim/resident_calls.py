"""Run independent resident jobs on different backends, then merge in roster order."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from gaworld.core.runner import parallel_map, resolve_max_workers
from gaworld.settings.llm import resident_model_key

R = TypeVar("R")


def map_residents(
    fn: Callable[[dict], R],
    agents: Sequence[dict],
    config: dict[str, Any],
    *,
    task: str,
    label: str,
) -> list[R]:
    """Keep a block of local residents from filling every slot ahead of a remote one."""
    workers = resolve_max_workers(config, key="day_routine_workers")
    llm = config.get("llm") or {}
    routing = llm.get("routing") or {}
    if workers <= 1 or not routing.get("agents"):
        return parallel_map(fn, agents, max_workers=workers, label=label)

    groups: dict[tuple, list[int]] = {}
    for index, agent in enumerate(agents):
        groups.setdefault(resident_model_key(llm, task, agent["id"]), []).append(index)
    if len(groups) < 2:
        return parallel_map(fn, agents, max_workers=workers, label=label)

    def run_group(indices: list[int]) -> list[tuple[int, R]]:
        return [(index, fn(agents[index])) for index in indices]

    batches = parallel_map(run_group, groups.values(), max_workers=workers, label=label)
    results = dict(pair for batch in batches for pair in batch)
    return [results[index] for index in range(len(agents))]
