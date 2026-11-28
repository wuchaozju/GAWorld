"""EventBus — drop-in superset of the legacy :class:`gaworld.hooks.HookBus`.

Three hook semantics turn extensions from observers into participants:

- ``emit``    (observe): notify-only; return values ignored. 100% compatible
  with HookBus — handlers keep the ``fn(context_dict)`` signature and the
  ``CONFIG["extensions"]["hooks"]`` loading format.
- ``collect`` (contribute): each handler returns 0..n contributions which the
  kernel merges into one list (e.g. perception snippets, interrupt candidates).
- ``filter``  (pipeline): a value flows through handlers, each may rewrite it
  (e.g. plan prompt, selected action). Returning ``None`` keeps the previous
  value, so a buggy handler cannot blank the pipeline.

Handlers run in (priority desc, registration order) order. Like HookBus, the
bus is a trust boundary: handler exceptions are caught and logged, and only
raise when ``strict`` is set.
"""

from __future__ import annotations

import importlib
from collections import defaultdict
from typing import Any, Callable

from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.kernel.bus")


def load_callable(path: str | None) -> Callable | None:
    """Resolve a ``"package.module:function"`` string, or ``None``.

    Lives here rather than in the legacy :mod:`gaworld.hooks` so the kernel
    imports nothing but the logging setup: the compat shim depends on the
    kernel, never the other way round (enforced by
    ``tests/test_architecture.py``).
    """
    if not path:
        return None
    text = str(path).strip()
    if ":" not in text:
        return None
    module_name, fn_name = (part.strip() for part in text.split(":", 1))
    if not module_name or not fn_name:
        return None
    try:
        module = importlib.import_module(module_name)
        fn = getattr(module, fn_name, None)
    except (ImportError, AttributeError, ValueError) as exc:
        # ImportError: module not found / not on path; AttributeError: package without `module`.
        _LOG.warning("Failed to load extension %s:%s — %s", module_name, fn_name, exc)
        return None
    return fn if callable(fn) else None


class EventBus:
    """Priority-ordered hook dispatcher with observe/collect/filter semantics."""

    def __init__(self, config: dict | None = None):
        cfg = config or {}
        self.strict = bool(cfg.get("strict", False))
        # event -> list of (priority, seq, fn); sorted lazily at dispatch.
        self._handlers: dict[str, list[tuple[int, int, Callable, bool]]] = defaultdict(list)
        self._seq = 0
        # Merged into every dispatch context (e.g. {"sim": SimContext}).
        self.base_context: dict[str, Any] = {}
        hook_map = cfg.get("hooks", {})
        if isinstance(hook_map, dict):
            for event, paths in hook_map.items():
                if isinstance(paths, str):
                    paths = [paths]
                if not isinstance(paths, list):
                    continue
                for path in paths:
                    fn = load_callable(path)
                    if fn:
                        self.on(event, fn)

    # -- registration ----------------------------------------------------

    def on(self, event: str, fn: Callable, *, priority: int = 0, critical: bool = False) -> None:
        """Register an observer, or a critical state-changing participant.

        Critical handlers propagate their original errors immediately. This
        is for participants whose failure makes continued execution invalid;
        ordinary third-party observers retain the warning-only boundary.
        """
        if not callable(fn):
            return
        self._seq += 1
        self._handlers[str(event)].append((int(priority), self._seq, fn, bool(critical)))

    # HookBus-compatible alias.
    register = on

    def _ordered(self, event: str) -> list[tuple[Callable, bool]]:
        entries = self._handlers.get(str(event), [])
        return [(fn, critical) for _, _, fn, critical in sorted(entries, key=lambda e: (-e[0], e[1]))]

    def _handle_error(self, event: str, fn: Callable, exc: Exception, errors: list[str]) -> None:
        _LOG.warning(
            "hook %s.%s in event %s raised: %s",
            getattr(fn, "__module__", "?"),
            getattr(fn, "__name__", repr(fn)),
            event,
            exc,
        )
        errors.append(f"{getattr(fn, '__module__', '?')}.{getattr(fn, '__name__', repr(fn))}: {exc}")

    def _finish(self, event: str, errors: list[str]) -> None:
        if errors and self.strict:
            raise RuntimeError(f"Hook event `{event}` failed: " + "; ".join(errors))

    # -- dispatch ---------------------------------------------------------

    def emit(self, event: str, **context) -> list[str]:
        """Observe semantics: notify handlers, ignore return values."""
        ctx = {**self.base_context, **context}
        errors: list[str] = []
        for fn, critical in self._ordered(event):
            try:
                fn(ctx)
            except Exception as exc:  # noqa: BLE001 — extension trust boundary
                if critical:
                    raise
                self._handle_error(event, fn, exc, errors)
        self._finish(event, errors)
        return errors

    def collect(self, event: str, **context) -> list[Any]:
        """Contribute semantics: merge every handler's contribution(s)."""
        ctx = {**self.base_context, **context}
        errors: list[str] = []
        merged: list[Any] = []
        for fn, critical in self._ordered(event):
            try:
                out = fn(ctx)
            except Exception as exc:  # noqa: BLE001 — extension trust boundary
                if critical:
                    raise
                self._handle_error(event, fn, exc, errors)
                continue
            if out is None:
                continue
            if isinstance(out, (list, tuple)):
                merged.extend(out)
            else:
                merged.append(out)
        self._finish(event, errors)
        return merged

    def filter(self, event: str, value: Any, **context) -> Any:
        """Pipeline semantics: value flows through handlers, each may rewrite.

        Handlers have signature ``fn(value, context_dict)``. Returning ``None``
        keeps the previous value.
        """
        ctx = {**self.base_context, **context}
        errors: list[str] = []
        for fn, critical in self._ordered(event):
            try:
                out = fn(value, ctx)
            except Exception as exc:  # noqa: BLE001 — extension trust boundary
                if critical:
                    raise
                self._handle_error(event, fn, exc, errors)
                continue
            if out is not None:
                value = out
        self._finish(event, errors)
        return value
