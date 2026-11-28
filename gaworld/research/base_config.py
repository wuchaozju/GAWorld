"""The configuration and the repo root a research run inherits.

Both used to be private helpers on the dashboard's research module
(``gaworld/apps/research_api.py``), which meant
``gaworld/research/organization_intelligence`` had to reach into an HTTP
module just to ask "what config would this run use?". That question is a
domain question: the answer depends on the caller's current world, not on
HTTP.

The answer is deliberately late-bound — the same reason
``parallel_worlds_api`` is: tests move the repo root, and a config read at
import time would freeze the wrong world.
"""

from __future__ import annotations

from typing import Any

from gaworld.logging_setup import get_logger

__all__ = ["base_config", "providers", "repo_root"]

_LOG = get_logger("gaworld.research.base_config")


def repo_root() -> str:
    """The repository root the worlds resolve against."""
    from gaworld.worlds import paths as world_paths

    try:
        return str(world_paths.REPO_ROOT)
    except Exception:  # outside the dashboard the package root is the repo
        from gaworld.research import workbench

        return str(workbench.PROJECT_ROOT)


def base_config() -> dict[str, Any]:
    """The config the worlds inherit — dashboard overrides included, like a
    hand-built parallel worlds experiment.

    The returned dict is fresh on every call and mutable: callers such as
    ``organization_intelligence`` deep-copy it before changing anything, and
    that habit is worth keeping.
    """
    from gaworld.worlds import paths as world_paths

    try:
        config = world_paths.effective_config()
        return config if isinstance(config, dict) else {}
    except Exception:
        _LOG.warning("could not read the effective config; worlds run on defaults", exc_info=True)
        return {}


def providers() -> list[dict[str, Any]]:
    """Configured LLM backends, so the panel's model picker is real.

    An unreadable registry degrades the picker to "按配置路由" rather than
    breaking the whole panel.
    """
    from gaworld.llm.providers import available_providers

    try:
        return list(available_providers())
    except Exception:
        _LOG.warning("could not read the LLM provider registry", exc_info=True)
        return []
