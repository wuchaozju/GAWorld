"""Text shaping that several layers need: clip a string, collapse whitespace.

These two functions used to live in ``gaworld/sim/_schedule.py`` and
``gaworld/sim/_utils.py``. Nothing about them is simulation-specific — they are
``re.sub`` and a slice — but the private address meant every package that
wanted to trim a value into a prompt had to import a sim internal, which the
architecture contract in ``tests/test_architecture.py`` forbids.

The sim modules keep their old private names as aliases so the ~20 in-sim call
sites did not have to move; new code should import from here.
"""

from __future__ import annotations

import json
import re
from typing import Any

__all__ = ["compact_text", "sanitize_extra_text", "stable_json_marker"]


def compact_text(text: Any, max_chars: int = 120) -> str:
    """Collapse whitespace and clip to ``max_chars``, backing off to a word edge.

    The trailing ``...`` is added only when something was actually dropped, so a
    short string survives unchanged — callers use the result verbatim in prompts
    and a gratuitous ellipsis reads as truncation that did not happen.
    """
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    clipped = cleaned[:max_chars]
    if " " in clipped:
        clipped = clipped.rsplit(" ", 1)[0]
    return clipped.rstrip("，,；;。.") + "..."


def sanitize_extra_text(text: Any, max_chars: int = 2000) -> str:
    """Collapse runs of whitespace and clip to ``max_chars``, with no ellipsis.

    Used where the value is stored rather than shown — memory snippets and RAG
    background notes — so the marker would become part of what the agent
    remembers.
    """
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars]
    return cleaned


def stable_json_marker(value: Any) -> str:
    """A stable textual marker for a value: the same value always reads the same.

    Used to tell "this state was already written" from "this state changed" —
    a comparison, not a serialisation, so the key order is fixed and a value
    that cannot be encoded falls back to its ``repr``.
    """
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return repr(value)
