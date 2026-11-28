"""Time-of-day arithmetic: ``"08:30"`` ↔ minutes, and snapping to a grid.

A simulation day is a list of ``HH:MM`` slots, and four different layers need
to move between that form and minutes-since-midnight: the schedule builder, the
commute model, the cognition prompt (which rounds a stated time to something
plausible) and the run clock.

These five functions were private helpers in ``gaworld/sim/_utils.py``, with a
second copy of ``_time_str_to_minutes`` in ``gaworld/cognition/realism.py``
because importing the first one was not allowed. They are pure arithmetic over
strings, so they live in ``core`` and everyone imports the same copy.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

__all__ = [
    "build_time_grid",
    "minutes_to_time_str",
    "snap_schedule_to_grid",
    "snap_time_to_grid",
    "time_str_to_minutes",
]


def time_str_to_minutes(time_str: str) -> int | None:
    """``"08:30"`` → ``510``. ``None`` for anything not shaped ``HH:MM``."""
    if not re.match(r"^\d{2}:\d{2}$", str(time_str)):
        return None
    hh, mm = time_str.split(":")
    return int(hh) * 60 + int(mm)


def minutes_to_time_str(minutes: int) -> str:
    """Minutes since midnight → ``"HH:MM"``, wrapping past 24h."""
    minutes = int(minutes) % (24 * 60)
    hh = minutes // 60
    mm = minutes % 60
    return f"{hh:02d}:{mm:02d}"


def build_time_grid(step_minutes: int) -> list[str]:
    """Every slot of a day at ``step_minutes`` resolution, midnight first."""
    step = max(1, int(step_minutes))
    return [minutes_to_time_str(m) for m in range(0, 24 * 60, step)]


def snap_time_to_grid(time_str: str, step_minutes: int) -> str | None:
    """Round a ``"HH:MM"`` string to the nearest point of a ``step_minutes`` grid.

    Returns ``None`` for unparseable input so callers can drop the slot.
    Rounding is clamped to the last grid point of the day, so a late time such
    as ``23:50`` on a 30-minute grid snaps back to ``23:30`` rather than
    wrapping around to ``00:00`` and breaking the day's ordering.

    Exact midpoints round up (``08:15`` → ``08:30`` on a 30-minute grid).
    ``round()`` is deliberately avoided here: its banker's rounding would send
    ``08:15`` down and ``08:45`` up on the same grid, which is hard to reason
    about when comparing schedules.
    """
    minutes = time_str_to_minutes(time_str)
    if minutes is None:
        return None
    step = max(1, int(step_minutes))
    last_index = (24 * 60 - 1) // step
    index = min((minutes + step // 2) // step, last_index)
    return minutes_to_time_str(index * step)


def snap_schedule_to_grid(schedule: Sequence[tuple[str, str]], step_minutes: int) -> list[tuple[str, str]]:
    """Align a ``[(time, activity), …]`` schedule onto a fixed time grid.

    Every retained slot lands on a point of :func:`build_time_grid`, which is
    what keeps the master timeline O(1) in agent count instead of growing with
    the union of every agent's LLM-authored times.

    When two activities collapse onto the same grid slot the later one wins,
    matching the "last write at this time" semantics of
    ``apply_schedule_override`` and ``get_activity_for_time``. Slots with an
    unparseable time are dropped.
    """
    if not schedule or not step_minutes:
        return [tuple(slot) for slot in schedule]  # type: ignore[misc]
    snapped: dict[str, str] = {}
    for slot in schedule:
        time_str, activity = slot[0], slot[1]
        grid_time = snap_time_to_grid(time_str, step_minutes)
        if grid_time is None:
            continue
        snapped[grid_time] = activity
    return sorted(snapped.items(), key=lambda item: time_str_to_minutes(item[0]) or 0)
