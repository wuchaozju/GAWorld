"""Regression cases for exact-tick treatment windows after restoration."""

import numpy as np
import pytest

from gaworld.parallel.causal import estimate_effects, event_step


def branch(*events):
    return {
        "id": "notice",
        "config": {"resume_from_checkpoint": "test:day_0182"},
        "events": [{"day": day, "time": clock} for day, clock in events],
    }


@pytest.mark.parametrize(
    "day,clock,expected", [(183, "00:00", 0), (183, "09:00", 3), (184, "03:00", 9), (184, "21:00", 15)]
)
def test_relative_steps(day, clock, expected):
    assert event_step(branch((day, clock)), 8.0, 16) == expected


@pytest.mark.parametrize(
    "day,clock", [(182, "21:00"), (185, "00:00"), (183, "06:30"), (183, "24:00"), (184, "09:60")]
)
def test_invalid_resumed_events_are_never_clipped(day, clock):
    with pytest.raises(ValueError):
        event_step(branch((183, "03:00"), (day, clock)), 8, 16)


def test_no_notice_and_bad_reference():
    assert event_step(branch(), 8, 16) is None
    world = branch((183, "03:00"))
    world["config"]["resume_from_checkpoint"] = "unresolved"
    with pytest.raises(ValueError):
        event_step(world, 8, 16)


def test_report_uses_post_window_not_terminal_row():
    spec = {"worlds": [{"id": "base"}, branch((183, "18:00"), (183, "09:00"))]}

    def panel(values):
        return {"agents": ["1", "2", "3"], "values": {"stress": np.tile(values, (3, 1))}}

    panels = {"base": panel(np.zeros(16)), "notice": panel([0.0] * 3 + [0.25] * 12 + [0.9])}
    report = estimate_effects(spec, panels, baseline_id="base", steps=16, steps_per_day=8)
    row = report["estimates"][0]
    assert report["event_steps"]["notice"] == row["event_step"] == 3
    assert row["ate"] == pytest.approx(0.3)
    assert row["pre_gap"] == pytest.approx(0.0)


@pytest.mark.parametrize("per_day", [None, 0, 1.5, float("nan")])
def test_reject_unknown_resumed_clock(per_day):
    with pytest.raises(ValueError):
        event_step(branch((183, "09:00")), per_day, 16)
