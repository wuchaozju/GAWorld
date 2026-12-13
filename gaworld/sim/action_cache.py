"""Versioned, resident-local action repertoires and per-activity location preferences."""

from __future__ import annotations

import hashlib
from collections import Counter, OrderedDict
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

from gaworld.behavior.activities import is_sleep_activity
from gaworld.core.text import stable_json_marker
from gaworld.llm import providers
from gaworld.logging_setup import get_logger
from gaworld.sim import _action
from gaworld.sim._cache_keys import check_hit, primary_reply, route_key
from gaworld.sim._memory_recall import is_fallback_only_action_list
from gaworld.sim._schedule import schedule_items
from gaworld.world.location import COMMUTE_ACTIVITIES
from gaworld.worlds.paths import atomic_write_json, read_json_file

_LOG = get_logger("gaworld.sim.action_cache")
_VERSION = 1  # bump when changing candidate or location prompting
_LIMIT = 256  # per resident and per task
_ACTIONS = "action_space"
_BIAS = "location_bias"


def _digest(*parts: Any) -> str:
    return hashlib.sha256(stable_json_marker(parts).encode("utf-8")).hexdigest()


def _namespace(agent: dict, task: str) -> str:
    route = route_key(providers.LLM_ROUTER, agent["id"], task, persistent=True)
    return _digest(_VERSION, agent["id"], agent.get("employment"), _action.action_profile(agent), route)


class _Book:
    """A single resident has only one writer, including in day-routine workers."""

    def __init__(self, path: Path | None):
        self.path = path
        self.counts: dict[str, Counter] = {_ACTIONS: Counter(), _BIAS: Counter()}
        self.rows: dict[str, OrderedDict] = {_ACTIONS: OrderedDict(), _BIAS: OrderedDict()}
        try:
            raw = read_json_file(str(path)) if path is not None else {}
        except UnicodeDecodeError:
            raw = {}
        if isinstance(raw, dict) and raw.get("version") == _VERSION:
            for task, rows in self.rows.items():
                saved = raw.get(task)
                if isinstance(saved, dict):
                    rows.update(list(saved.items())[-_LIMIT:])

    def get(self, task: str, key: str, valid: Callable[[Any], bool]) -> Any:
        rows = self.rows[task]
        if key in rows and not valid(rows[key]):
            del rows[key]
            self.counts[task]["rejected"] += 1
        if key in rows:
            check_hit()
            rows.move_to_end(key)
            self.counts[task]["hits"] += 1
            return deepcopy(rows[key])
        self.counts[task]["misses"] += 1
        return None

    def put(self, task: str, key: str, value: Any) -> None:
        rows = self.rows[task]
        rows[key] = deepcopy(value)
        if len(rows) > _LIMIT:
            rows.popitem(last=False)
            self.counts[task]["evictions"] += 1

    def flush(self) -> None:
        if self.path is not None:
            try:
                atomic_write_json(str(self.path), {"version": _VERSION, **self.rows})
            except OSError as exc:
                _LOG.warning("Could not save action cache for %s: %s", self.path.name, exc)


class ActionCache:
    """The cache lives on SimContext, never on the checkpointed resident."""

    def __init__(self, config: dict):
        options = config["cognition_cache"]
        self.candidates = bool(options.get(_ACTIONS))
        self.locations = bool(options.get(_BIAS))
        self.directory = (
            Path(config["memory_dir"]) if config.get("stateful") and config.get("memory_dir") else None
        )
        self.books: dict[int, _Book] = {}

    def _book(self, agent: dict) -> _Book:
        aid = int(agent["id"])
        if aid not in self.books:
            path = self.directory / f"agent_{aid}_action_cache.json" if self.directory else None
            self.books[aid] = _Book(path)
        return self.books[aid]

    def snapshot(self) -> dict:
        result = {}
        for task, enabled in ((_ACTIONS, self.candidates), (_BIAS, self.locations)):
            if not enabled:
                continue
            counts: Counter = Counter()
            for book in self.books.values():
                counts.update(book.counts[task])
            result[task] = {
                key: counts[key] for key in ("hits", "misses", "rejected", "evictions", "requests")
            }
            result[task]["hit_rate"] = counts["hits"] / max(1, counts["hits"] + counts["misses"])
        return result

    def ensure(self, agent: dict, space: dict, activities: list[str]) -> None:
        book = self._book(agent)
        namespace = _digest(_namespace(agent, "actions"), _action.wider_repertoire_hint(agent))
        if isinstance(space, _action.DeferredActions) and space.namespace != namespace:
            for key in space:
                space[key] = []
            space.bias.clear()
            space.namespace = namespace
        missing = {}
        for name in dict.fromkeys(activities):
            key = _digest(namespace, name)
            saved = book.get(
                _ACTIONS,
                key,
                lambda value, activity=name: (
                    isinstance(value, list)
                    and all(isinstance(s, str) and s.strip() for s in value)
                    and not is_fallback_only_action_list(activity, value)
                ),
            )
            if saved is not None:
                space[name] = saved
            else:
                missing[name] = key
        if not missing:
            return

        counts = book.counts[_ACTIONS]
        primary = True

        def request(*args: Any, **kwargs: Any) -> str:
            nonlocal primary
            router = providers.LLM_ROUTER
            before = router.last_call
            counts["requests"] += 1
            response = providers.call_llm(*args, **kwargs)
            primary &= primary_reply(router, before)
            return response

        chunk = _action._activities_per_call()
        names = list(missing)
        for start in range(0, len(names), chunk):
            primary = True
            group = names[start : start + chunk]
            generated = _action._llm_generate_actions_batch(agent, group, reusable=True, request=request)
            for name in group:
                choices = generated[name]
                space[name] = choices
                if primary and not is_fallback_only_action_list(name, choices):
                    book.put(_ACTIONS, missing[name], choices)
                else:
                    counts["rejected"] += 1
        book.flush()

    def bias(
        self, agent: dict, location: str, city_map: str, space: dict, activity: str, schedule: list
    ) -> dict:
        if not city_map or not location or is_fallback_only_action_list(activity, space.get(activity, [])):
            return {}
        book = self._book(agent)
        namespace = _digest(_namespace(agent, "location_actions"), location, city_map)
        key = _digest(namespace, activity, space[activity])
        saved = book.get(_BIAS, key, lambda value: _action.valid_preference(value, space[activity]))
        if saved is not None:
            return {activity: saved}

        # Ask for the current activity first. Prefetch only other missing,
        # scheduled activities, never the resident's accumulated history.
        missing = {activity: space[activity]}
        keys = {activity: key}
        for _, name in schedule_items(schedule):
            if (
                name in missing
                or is_fallback_only_action_list(name, space.get(name, []))
                or is_sleep_activity(name)
                or name in COMMUTE_ACTIVITIES
            ):
                continue
            other = _digest(namespace, name, space[name])
            if other not in book.rows[_BIAS]:
                missing[name] = space[name]
                keys[name] = other
        router = providers.LLM_ROUTER
        before = router.last_call
        counts = book.counts[_BIAS]
        counts["requests"] += 1
        answer = _action._llm_generate_location_bias(agent, location, city_map, missing, reusable=True)
        if primary_reply(router, before):
            for name, value in answer.items():
                book.put(_BIAS, keys[name], value)
            counts["rejected"] += len(missing) - len(answer)
            book.flush()
        else:
            counts["rejected"] += len(missing)
        return {activity: answer[activity]} if activity in answer else {}


def prepare_daily_actions(agent: dict, space: dict, schedule: list, cache: ActionCache | None) -> bool:
    """Return whether the caller needs to save the legacy action file."""
    if cache is not None and cache.candidates:
        for _, name in schedule:
            space.setdefault(name, [])
        cache.ensure(
            agent,
            space,
            [name for _, name in schedule if not is_sleep_activity(name) and name not in COMMUTE_ACTIVITIES],
        )
        return False
    updated = False
    for _, activity in schedule:
        updated = _action.ensure_action_space_for_activity(agent, space, activity) or updated
    return updated
