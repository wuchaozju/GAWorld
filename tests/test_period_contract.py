"""The day-boundary contract, and the one place a digest is settled.

Two pipelines advance the world — the tick loop and the coarse (fast-forward)
one — and before :mod:`gaworld.sim.period` existed they handed plugins
*different* key sets at the same hook. The coarse path passed
``period_days`` / ``coarse`` / ``period_end``; the tick path passed none of
them, so every handler had to guess with ``hook_ctx.get("period_days") or 1``.
Nothing failed, because the guess always landed on the right default — which
is exactly why the divergence survived.

These tests pin the two things that were duplicated:

* **the boundary** — same keys, same meaning, whichever pipeline fires the
  hook (see ``TestHookParity``);
* **settlement** — one function applies a digest to an agent, and its stages
  are switchable rather than reimplemented per caller
  (see ``TestSettleDigest``).

The E2E parity test runs two real one-day simulations against the mock LLM.
That is slower than a unit test on purpose: the claim is about what the two
*actual* pipelines emit, and a hand-built bus would only prove the helper
works on itself.
"""

from __future__ import annotations

import importlib
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start, settle_digest


def _has_dep(name: str) -> bool:
    try:
        importlib.import_module(name)
        return True
    except ImportError:
        return False


_REQUIRED = ("networkx", "matplotlib", "matplotlib.pyplot")
_MISSING = [m for m in _REQUIRED if not _has_dep(m)]
_PY_OK = sys.version_info >= (3, 11)


# ---------------------------------------------------------------------------
# The boundary object
# ---------------------------------------------------------------------------


class TestDayBoundary(unittest.TestCase):
    def test_an_intra_day_step_ran_its_ticks(self):
        boundary = DayBoundary.intra_day(7, ["08:00", "08:30"])
        self.assertEqual(boundary.span_days, 1)
        self.assertFalse(boundary.coarse)
        self.assertTrue(boundary.period_end)
        self.assertEqual(boundary.day, 7)
        self.assertEqual(boundary.timeline, ("08:00", "08:30"))

    def test_a_coarse_chunk_spans_days_without_ticks(self):
        boundary = DayBoundary.coarse_chunk(chunk_end=30, chunk_days=30, period_end=True)
        self.assertEqual((boundary.start_day, boundary.end_day), (1, 30))
        self.assertEqual(boundary.span_days, 30)
        self.assertTrue(boundary.coarse)
        self.assertEqual(boundary.timeline, ())

    def test_a_chunk_shorter_than_its_end_starts_later(self):
        boundary = DayBoundary.coarse_chunk(chunk_end=395, chunk_days=30, period_end=False)
        self.assertEqual((boundary.start_day, boundary.end_day), (366, 395))
        self.assertEqual(boundary.span_days, 30)
        self.assertFalse(boundary.period_end)

    def test_opening_reports_the_first_day_but_keeps_the_span(self):
        """``on_day_start`` is told where the chunk begins, ``on_day_end`` where it ends.

        The coarse pipeline has always done this; the point of the class is
        that it is now visible instead of being a difference between two
        hand-written ``emit`` calls.
        """
        boundary = DayBoundary.coarse_chunk(chunk_end=30, chunk_days=30, period_end=True)
        opening = boundary.opening()
        self.assertEqual(opening.day, 1)
        self.assertEqual(opening.end_day, 30)
        self.assertEqual(opening.span_days, boundary.span_days)
        self.assertTrue(opening.coarse)

    def test_hook_kwargs_carry_the_four_fields(self):
        kwargs = DayBoundary.intra_day(3, ["09:00"]).hook_kwargs()
        self.assertEqual(set(kwargs), {"day", "period_days", "coarse", "period_end", "timeline"})
        self.assertEqual(kwargs["day"], 3)
        self.assertEqual(kwargs["period_days"], 1)
        # A list, not a tuple: handlers index and iterate it like the old
        # ``timeline`` kwarg.
        self.assertIsInstance(kwargs["timeline"], list)

    def test_an_inverted_span_is_rejected(self):
        with self.assertRaises(ValueError):
            DayBoundary(start_day=10, end_day=3, coarse=True, period_end=True)

    def test_as_of_must_fall_inside_the_span(self):
        with self.assertRaises(ValueError):
            DayBoundary(start_day=1, end_day=10, coarse=True, period_end=True, as_of=20)


class _RecordingBus:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def emit(self, event: str, **context) -> list[str]:
        self.calls.append((event, dict(context)))
        return []


class TestEmitUsesTheBoundary(unittest.TestCase):
    """The helpers own the boundary keys, so a caller cannot forget one."""

    def test_start_and_end_both_get_the_boundary_fields(self):
        bus = _RecordingBus()
        boundary = DayBoundary.coarse_chunk(chunk_end=30, chunk_days=30, period_end=True)
        emit_day_start(bus, boundary.opening(), config={"a": 1})
        emit_day_end(bus, boundary, config={"a": 1})

        (start_event, start), (end_event, end) = bus.calls
        self.assertEqual((start_event, end_event), ("on_day_start", "on_day_end"))
        self.assertEqual(start["period_days"], 30)
        self.assertEqual(end["period_days"], 30)
        self.assertEqual(start["day"], 1)
        self.assertEqual(end["day"], 30)
        self.assertTrue(start["coarse"] and end["coarse"])
        # Caller context rides along untouched.
        self.assertEqual(start["config"], {"a": 1})

    def test_a_caller_cannot_override_day_or_span(self):
        """Boundary fields win over a same-named kwarg, so a stale local can't lie."""
        bus = _RecordingBus()
        emit_day_end(bus, DayBoundary.intra_day(5), day=99, period_days=42)
        _, payload = bus.calls[0]
        self.assertEqual(payload["day"], 5)
        self.assertEqual(payload["period_days"], 1)


# ---------------------------------------------------------------------------
# Settlement
# ---------------------------------------------------------------------------


class TestSettleDigest(unittest.TestCase):
    """One digest onto one agent, with each stage switchable."""

    def setUp(self) -> None:
        # Memory writes land in the run tree, so give each test its own cwd.
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self._cwd)

    def _agent(self) -> dict:
        return {
            "id": 11,
            "name": "测试居民",
            "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5},
            "memory": [],
            "relationships": {},
        }

    def test_state_deltas_are_clamped_and_whitelisted(self):
        agent = self._agent()
        settled = settle_digest(
            agent,
            {"state_changes": {"emotion": 9.0, "stress": -9.0, "not_a_state_key": 1.0}},
            boundary=DayBoundary.coarse_period(_Period(30)),
            unit="day",
            config={"long_run": {"max_state_delta": 0.1}},
            jitter=False,
            decay=False,
        )
        # Clamped to the cap...
        self.assertAlmostEqual(agent["state"]["emotion"], 0.6, places=6)
        self.assertAlmostEqual(agent["state"]["stress"], 0.4, places=6)
        # ...and a key outside the whitelist never lands.
        self.assertNotIn("not_a_state_key", agent["state"])
        self.assertEqual(set(settled.state_applied), {"emotion", "stress"})

    def test_the_delta_cap_widens_with_the_unit(self):
        """A year may move further than a day; that scale lives in one place."""
        agent = self._agent()
        settle_digest(
            agent,
            {"state_changes": {"emotion": 1.0}},
            boundary=DayBoundary.coarse_period(_Period(365, unit="year")),
            unit="year",
            config={"long_run": {"max_state_delta": 0.1}},
            jitter=False,
            decay=False,
        )
        self.assertGreater(agent["state"]["emotion"], 0.6)

    def test_memory_lines_are_written_and_reported(self):
        agent = self._agent()
        settled = settle_digest(
            agent,
            {"memories": ["换了工作", "  ", "搬到了城东"]},
            boundary=DayBoundary.coarse_period(_Period(30)),
            unit="month",
            config={"long_run": {}},
            jitter=False,
            decay=False,
            memory_time="test",
        )
        self.assertEqual(agent["memory"], ["换了工作", "搬到了城东"])
        self.assertEqual(settled.memory_lines, ["换了工作", "搬到了城东"])

    def test_no_realism_config_means_no_social_and_no_decay(self):
        """``realism_cfg=None`` is how a caller opts out — not a silent half-run."""
        agent = self._agent()
        agent["relationships"] = {"12": {"closeness": 0.5, "trust": 0.5}}
        settle_digest(
            agent,
            {
                "social": [{"neighbor": 12, "signal": "positive"}],
                "relationships": [{"neighbor": 12, "closeness_delta": -0.5}],
            },
            boundary=DayBoundary.coarse_period(_Period(30)),
            unit="month",
            config={"long_run": {}},
            realism_cfg=None,
            jitter=False,
        )
        self.assertEqual(agent["relationships"]["12"]["closeness"], 0.5)

    def test_decay_false_leaves_the_circle_alone(self):
        agent = self._agent()
        agent["relationships"] = {"12": {"closeness": 0.5, "trust": 0.5, "last_day": 1, "role": "friend"}}
        settle_digest(
            agent,
            {},
            boundary=DayBoundary.coarse_period(_Period(60)),
            unit="month",
            config={"long_run": {}},
            realism_cfg={},
            jitter=False,
            decay=False,
        )
        self.assertEqual(agent["relationships"]["12"]["closeness"], 0.5)

    def test_jitter_stays_a_no_op_with_randomness_off(self):
        agent = self._agent()
        settled = settle_digest(
            agent,
            {},
            boundary=DayBoundary.coarse_period(_Period(30)),
            unit="month",
            config={"long_run": {"randomness": 0.0}},
            jitter=True,
            decay=False,
        )
        self.assertEqual(settled.jitter_applied, {})
        self.assertEqual(agent["state"]["emotion"], 0.5)

    def test_state_history_gets_one_sample_per_step(self):
        agent = self._agent()
        history = {11: {"emotion": [], "stress": []}}
        settle_digest(
            agent,
            {},
            boundary=DayBoundary.coarse_period(_Period(30)),
            unit="month",
            config={"long_run": {}},
            jitter=False,
            decay=False,
            state_history=history,
        )
        self.assertEqual(history[11]["emotion"], [0.5])
        self.assertEqual(history[11]["stress"], [0.5])


class _Period:
    """Minimal stand-in for ``gaworld.sim.longrun.Period``."""

    def __init__(self, days: int, *, unit: str = "month", end_day: int | None = None):
        self.unit = unit
        self.days = days
        self.end_day = days if end_day is None else end_day


# ---------------------------------------------------------------------------
# Parity: the two pipelines emit the same hook contract
# ---------------------------------------------------------------------------

_BOUNDARY_KEYS = {"day", "period_days", "coarse", "period_end", "timeline"}


@unittest.skipIf(_MISSING, f"missing runtime deps: {_MISSING}")
@unittest.skipUnless(_PY_OK, "requires Python 3.11+ (datetime.UTC)")
class TestHookParity(unittest.TestCase):
    """One tick-mode day and one coarse day must hand plugins the same keys."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        data_src = os.path.join(repo_root, "data")
        if os.path.isdir(data_src):
            shutil.copytree(data_src, os.path.join(self.tmp.name, "data"))
        self._cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self._cwd)

    def _run(self, *, fast_forward: bool) -> list[tuple[str, dict]]:
        from gaworld.settings import CONFIG

        originals: dict[str, object] = {}
        for key in (
            "agent_ids",
            "sim_days",
            "stateful",
            "simulate_realtime",
            "seconds_per_day",
            "news",
            "human_realism",
            "intervention",
            "external_environment_service",
            "distributed",
            "visualization",
            "life_events",
            "external_rag",
            "long_run",
        ):
            if key in CONFIG:
                originals[key] = CONFIG[key]
        self.addCleanup(lambda: CONFIG.update(originals))

        CONFIG["agent_ids"] = [4]
        CONFIG["sim_days"] = 1
        CONFIG["stateful"] = False
        CONFIG["simulate_realtime"] = False
        CONFIG["seconds_per_day"] = 1
        CONFIG["long_run"] = {
            "enabled": fast_forward,
            "brief_llm": True,
            "max_state_delta": 0.15,
            "unit": "day",
        }
        for key, sub in (
            ("news", "enabled"),
            ("intervention", "enabled"),
            ("external_environment_service", "enabled"),
            ("distributed", "enabled"),
            ("visualization", "enabled"),
            ("life_events", "enabled"),
        ):
            if isinstance(CONFIG.get(key), dict):
                CONFIG[key] = dict(CONFIG[key])
                CONFIG[key][sub] = False
        if isinstance(CONFIG.get("external_rag"), dict):
            CONFIG["external_rag"] = dict(CONFIG["external_rag"])
            CONFIG["external_rag"]["bootstrap"] = dict(CONFIG["external_rag"].get("bootstrap", {}))
            CONFIG["external_rag"]["bootstrap"]["enabled"] = False

        import generative_city_sim as sim

        _globals = (
            "AGENT_IDS",
            "SIM_DAYS",
            "STATEFUL",
            "SIMULATE_REALTIME",
            "SECONDS_PER_DAY",
            "NEWS_ENABLED",
            "INTERVENTION_ENABLED",
            "HUMAN_REALISM_ENABLED",
            "VISUALIZATION_ENABLED",
            "LIFE_EVENTS_ENABLED",
            "LONG_RUN_ENABLED",
            "LONG_RUN_UNIT",
        )
        saved = {name: getattr(sim, name) for name in _globals if hasattr(sim, name)}
        self.addCleanup(lambda: [setattr(sim, k, v) for k, v in saved.items()])

        sim.AGENT_IDS = [4]
        sim.SIM_DAYS = 1
        sim.STATEFUL = False
        sim.SIMULATE_REALTIME = False
        sim.SECONDS_PER_DAY = 1
        sim.NEWS_ENABLED = False
        sim.INTERVENTION_ENABLED = False
        sim.HUMAN_REALISM_ENABLED = False
        sim.VISUALIZATION_ENABLED = False
        sim.LIFE_EVENTS_ENABLED = False
        sim.LONG_RUN_ENABLED = fast_forward
        sim.LONG_RUN_UNIT = "day"

        from gaworld.kernel.bus import EventBus
        from tests.fixtures.mock_llm import install

        recorded: list[tuple[str, dict]] = []
        original_emit = EventBus.emit

        def spy(bus_self, event, **context):
            if event in ("on_day_start", "on_day_end"):
                recorded.append((event, dict(context)))
            return original_emit(bus_self, event, **context)

        with patch.object(EventBus, "emit", spy), install():
            sim.run_simulation()
        self.assertTrue(recorded, "no day-boundary hook fired at all")
        return recorded

    def test_both_pipelines_emit_the_same_boundary_keys(self):
        tick = self._run(fast_forward=False)
        coarse = self._run(fast_forward=True)

        def by_event(calls, event):
            return [payload for name, payload in calls if name == event]

        for event in ("on_day_start", "on_day_end"):
            tick_payloads, coarse_payloads = by_event(tick, event), by_event(coarse, event)
            self.assertTrue(tick_payloads, f"tick run emitted no {event}")
            self.assertTrue(coarse_payloads, f"coarse run emitted no {event}")

            tick_keys = set(tick_payloads[0])
            coarse_keys = set(coarse_payloads[0])
            self.assertEqual(
                tick_keys,
                coarse_keys,
                f"{event}: the two pipelines hand plugins different keys "
                f"(tick only: {sorted(tick_keys - coarse_keys)}, "
                f"coarse only: {sorted(coarse_keys - tick_keys)})",
            )
            self.assertLessEqual(_BOUNDARY_KEYS, tick_keys, f"{event} lost a boundary field")

    def test_the_pipelines_disagree_only_about_coarse(self):
        """Same keys, and the one field that *should* differ does."""
        tick = self._run(fast_forward=False)
        coarse = self._run(fast_forward=True)

        tick_end = next(p for name, p in tick if name == "on_day_end")
        coarse_end = next(p for name, p in coarse if name == "on_day_end")

        self.assertFalse(tick_end["coarse"])
        self.assertTrue(coarse_end["coarse"])
        self.assertEqual(tick_end["period_days"], 1)
        self.assertEqual(coarse_end["period_days"], 1)  # unit="day" fast-forward
        self.assertTrue(tick_end["timeline"], "a tick-mode day has a timeline")
        self.assertEqual(coarse_end["timeline"], [], "a coarse step ran no ticks")


if __name__ == "__main__":
    unittest.main()
