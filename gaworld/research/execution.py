"""Run one study to a verdict. No server, no record, no progress bar.

The dashboard's ``_run_study`` used to hold the whole sequence: build the
seed runner, run the protocol, judge the hypotheses. All of that is
server-independent. What the server owns is the *record* (the study file,
its stage, who may read it) and the *job* (progress, stop, pause) — so
those stay behind and the sequence moved here.

An exported experiment package calls the same function with its own paths
and gets the same numbers.
"""

from __future__ import annotations

from typing import Any

from gaworld.research.backends import run_protocol
from gaworld.research.evaluate import evaluate
from gaworld.research.protocol import Protocol

__all__ = ["execute_study"]

#: "not given" — distinct from None, which is a real answer here.
_UNSET: Any = object()


def execute_study(
    protocol: Protocol,
    *,
    seed_runner: Any,
    active: dict[str, Any],
    survey: Any = None,
    report: Any = None,
    name: str = "",
    stop: Any = _UNSET,
    pause: Any = _UNSET,
) -> dict[str, Any]:
    """Run every seed of *protocol* and judge the hypotheses.

    *seed_runner* is injected the way the dashboard already injects it, so
    a test can hand in a fake and an exported package can hand in the real
    one. *active* is the caller's handle: it carries the stop and pause
    events, and the runner writes its live handle back into it so the
    caller can stop a run in flight.

    *stop* and *pause* default to the ones on *active*. They are separate
    arguments because the dashboard resolves a stop event of its own when
    the study is not registered as active, and that event must reach the
    runner — not the one that happens to be on the dict.

    Returns ``{"runs": [...], "evaluation": {...}}``. Nothing is written to
    disk here — the record is the caller's.
    """
    runs = run_protocol(
        protocol,
        run_seed=seed_runner,
        run_survey=survey,
        report=report,
        stop=active.get("stop") if stop is _UNSET else stop,
        pause=active.get("pause") if pause is _UNSET else pause,
        name=name or protocol.title,
    )
    return {"runs": runs, "evaluation": evaluate(protocol, runs)}
