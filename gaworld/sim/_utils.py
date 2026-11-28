"""Small helpers that only the simulation needs, plus re-exports of the ones that were not.

What is left here for real is text cleaning aimed at prompts
(``_clean_env_context`` / ``_clean_reflection`` / ``_format_external_env_event``)
and two file/JSON primitives. Everything else moved to the package that owns the
concept, and is re-exported under its old private name so the ~40 in-sim call
sites did not have to move:

* the run calendar → :mod:`gaworld.core.sim_calendar`
* time-of-day arithmetic → :mod:`gaworld.core.clock`
* whitespace shaping → :mod:`gaworld.core.text`
* config list coercion → :mod:`gaworld.settings.overrides`

That is deliberate. ``gaworld/sim/_*`` may not be imported from outside
``gaworld/sim`` (``tests/test_architecture.py``), so a helper that two packages
need cannot stay here — but the cost of touching every internal caller is not
worth paying on the same day as the move.

Originally the "Utils" banner of ``generative_city_sim.py``; behaviour preserved
byte-for-byte through every move.
"""

from __future__ import annotations

import os
import re
import shutil
from typing import Any

#: Time-of-day arithmetic moved to ``gaworld.core.clock`` — the commute model
#: (``gaworld.world.location``) and cognition need it too. Aliased back.
from gaworld.core.clock import (
    build_time_grid as _build_time_grid,
)
from gaworld.core.clock import (
    minutes_to_time_str as _minutes_to_time_str,
)
from gaworld.core.clock import (
    snap_schedule_to_grid,
)
from gaworld.core.clock import (
    snap_time_to_grid as _snap_time_to_grid,
)
from gaworld.core.clock import (
    time_str_to_minutes as _time_str_to_minutes,
)

#: The run calendar moved to ``gaworld.core.sim_calendar`` — family leave,
#: travel windows, the forecast horizon and the dashboard all need it, and none
#: of them may import a sim private module. Aliased back for in-sim callers.
from gaworld.core.sim_calendar import (
    WEEKDAY_ORDER as _WEEKDAY_ORDER,
)
from gaworld.core.sim_calendar import (
    WEEKDAY_ZH as _WEEKDAY_ZH,
)
from gaworld.core.sim_calendar import (
    build_weekend_indexes as _build_weekend_indexes,
)
from gaworld.core.sim_calendar import (
    calendar_from_config,
)
from gaworld.core.sim_calendar import (
    parse_sim_start_date as _parse_sim_start_date,
)
from gaworld.core.sim_calendar import (
    parse_step_minutes as _parse_step_minutes,
)
from gaworld.core.sim_calendar import (
    resolve_day_context as _resolve_day_context,
)
from gaworld.core.sim_calendar import (
    weekday_index as _weekday_to_index,
)

#: Pure whitespace shaping now lives outside the sim package (memory, the info
#: pipeline and the RAG bootstrap all need it); re-exported under the old
#: private name so in-sim call sites stay untouched.
from gaworld.core.text import sanitize_extra_text as _sanitize_extra_text
from gaworld.core.text import stable_json_marker as _stable_json_marker
from gaworld.settings.overrides import coerce_positive_int_list as _coerce_positive_int_list

# ---------------------------------------------------------------------------
# Text-cleaning helpers (used by the env-context summariser and reflection
# post-processor).
# ---------------------------------------------------------------------------

def _clean_env_context(env_text: str, max_chars: int = 80) -> str:
    """Strip static background and intervention text; return dynamic events only.

    The env context string is structured as:
      背景：<static>  当前环境事件：<dynamic>  平台干预推荐：<intervention>

    In simple mode we only want the dynamic part, and skip it entirely when
    it only contains the boilerplate "今日外部环境总体平稳" phrase.
    """
    if not env_text:
        return ""
    # Drop platform intervention section (verbose, repeated, often truncated).
    for marker in ("平台干预推荐：", "\n平台干预推荐"):
        idx = env_text.find(marker)
        if idx != -1:
            env_text = env_text[:idx]
    env_text = env_text.strip()
    # Keep only the part after "当前环境事件：".
    dyn_marker = "当前环境事件："
    idx = env_text.find(dyn_marker)
    if idx != -1:
        env_text = env_text[idx + len(dyn_marker):].strip()
    # Skip uninformative boilerplate.
    if not env_text or "今日外部环境总体平稳" in env_text:
        return ""
    if len(env_text) > max_chars:
        env_text = env_text[:max_chars].rstrip() + "…"
    return env_text


def _clean_reflection(text: str, max_chars: int = 160) -> str:
    """Return a clean Chinese reflection, stripping LLM reasoning leakage.

    Some LLM backends prepend English chain-of-thought ("The user says: …")
    before the actual Chinese answer.  When detected, we try to extract only
    the structured Chinese key-value pairs (感受/教训/后续倾向).
    """
    if not text:
        return text
    # Measure English-character ratio.
    ascii_alpha = sum(1 for c in text if c.isascii() and c.isalpha())
    if ascii_alpha / max(len(text), 1) < 0.10:
        # Looks clean — just truncate.
        return text[:max_chars] + ("…" if len(text) > max_chars else "")
    # Extract structured Chinese parts, skipping polluted 结果 field.
    parts: list[str] = []
    for key in ("感受", "教训", "后续倾向"):
        m = re.search(rf"{key}[：:]\s*([^；\n]+)", text)
        if not m:
            continue
        val = m.group(1).strip()
        val_ascii = sum(1 for c in val if c.isascii() and c.isalpha())
        if val_ascii / max(len(val), 1) < 0.30:
            parts.append(f"{key}：{val}")
    if parts:
        return "；".join(parts)
    # Fallback: truncate original.
    return text[:max_chars] + ("…" if len(text) > max_chars else "")


# ---------------------------------------------------------------------------
# Time / minute conversion helpers — moved to ``gaworld.core.clock``; aliased
# in the import block at the top of this file.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# External-environment event formatter.
# ---------------------------------------------------------------------------

def _format_external_env_event(ev: Any) -> str:
    if not isinstance(ev, dict):
        return str(ev)
    etype = str(ev.get("type", "event"))
    topic = str(ev.get("topic", "")).strip()
    severity = float(ev.get("severity", 0.0))
    description = str(ev.get("description", ev.get("name", ""))).strip()
    topic_part = f"/{topic}" if topic else ""
    return f"{etype}{topic_part}({severity:.2f}) {description}".strip()


# ---------------------------------------------------------------------------
# Weekday / calendar helpers — moved to ``gaworld.core.sim_calendar`` and
# aliased in the import block at the top of this file.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Filesystem / JSON helpers.
# ---------------------------------------------------------------------------

def _clear_dir(path: str | None) -> None:
    if not path or not os.path.exists(path):
        return
    for name in os.listdir(path):
        target = os.path.join(path, name)
        try:
            if os.path.islink(target) or os.path.isfile(target):
                os.remove(target)
            elif os.path.isdir(target):
                shutil.rmtree(target)
        except OSError:
            continue




# ---------------------------------------------------------------------------
# Misc coercion helpers.
# ---------------------------------------------------------------------------

__all__ = [
    "_WEEKDAY_ORDER",
    "_WEEKDAY_ZH",
    "_build_time_grid",
    "_build_weekend_indexes",
    "_clean_env_context",
    "_clean_reflection",
    "_clear_dir",
    "_coerce_positive_int_list",
    "_format_external_env_event",
    "_minutes_to_time_str",
    "_parse_sim_start_date",
    "_parse_step_minutes",
    "_resolve_day_context",
    "_sanitize_extra_text",
    "_snap_time_to_grid",
    "_stable_json_marker",
    "_time_str_to_minutes",
    "_weekday_to_index",
    "calendar_from_config",
    "snap_schedule_to_grid",
]
