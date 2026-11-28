"""Lifecycle hook dispatcher (HookBus).

Canonical home: :mod:`gaworld.hooks`.
Legacy callers should use the ``extensibility`` shim at the project root.
"""

from __future__ import annotations

from collections import defaultdict

from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.hooks")


class HookBus:
    """Simple lifecycle hook dispatcher loaded from CONFIG."""

    def __init__(self, config=None):
        cfg = config or {}
        self.strict = bool(cfg.get("strict", False))
        self._hooks = defaultdict(list)
        hook_map = cfg.get("hooks", {})
        if isinstance(hook_map, dict):
            for phase, paths in hook_map.items():
                if isinstance(paths, str):
                    paths = [paths]
                if not isinstance(paths, list):
                    continue
                for path in paths:
                    fn = self._load_callable(path)
                    if fn:
                        self.register(phase, fn)

    def register(self, phase, fn):
        if not callable(fn):
            return
        self._hooks[str(phase)].append(fn)

    def emit(self, phase, **context):
        errors = []
        for fn in self._hooks.get(str(phase), []):
            try:
                fn(context)
            except Exception as exc:  # pragma: no cover - best effort extension safety
                # User extensions can raise anything; treat the bus as a trust boundary.
                _LOG.warning(
                    "hook %s.%s in phase %s raised: %s",
                    fn.__module__,
                    fn.__name__,
                    phase,
                    exc,
                )
                errors.append(f"{fn.__module__}.{fn.__name__}: {exc}")
        if errors and self.strict:
            raise RuntimeError(
                f"Hook phase `{phase}` failed: " + "; ".join(errors)
            )
        return errors

    @staticmethod
    def _load_callable(path):
        # The dotted-path loader now lives in the kernel, so the legacy shim
        # depends on the kernel and not the reverse.
        from gaworld.kernel.bus import load_callable

        return load_callable(path)
