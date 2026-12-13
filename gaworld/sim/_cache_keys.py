"""Model identity and admission checks shared by the tick caches."""

from __future__ import annotations

from typing import Any

from gaworld.llm import call_scope, providers, run_state
from gaworld.settings.llm import resolve_llm_target


def route_key(router: providers.LLMRouter, agent_id: Any, task: str, *, persistent: bool = False) -> tuple:
    target = resolve_llm_target(router.routing, task=task, agent_id=agent_id)
    name = target["provider"] or next(iter(router.providers))
    backend = router.providers.get(name)
    # Only generation parameters and endpoint identity. Never hash credentials,
    # mutable usage counters or another resident's routing table.
    fields = (
        "url",
        "base_url",
        "temperature",
        "max_tokens",
        "system",
        "think",
        "thinking",
        "num_ctx",
        "anthropic_version",
        "beta",
    )
    return (
        (type(backend).__module__, type(backend).__qualname__) if persistent else (id(router), id(backend)),
        name,
        target["model"] or getattr(backend, "model", None),
        tuple(getattr(backend, field, None) for field in fields),
    )


def check_hit() -> None:
    ledger = run_state.current_ledger()
    if ledger is not None:
        ledger.check()
    call_scope.check()


def primary_reply(router: providers.LLMRouter, before: dict | None) -> bool:
    # Injected test callbacks can bypass the router entirely. Do not count
    # stale provenance from an unrelated call against their result.
    after = router.last_call
    if after is None or after is before:
        return True
    attempts = after["attempts"]
    return len(attempts) == 1 and attempts[0]["ok"] and attempts[0]["fallback_index"] == 0
