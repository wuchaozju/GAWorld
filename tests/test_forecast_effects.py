"""The paired effect between the quiet world and the shocked one."""

import csv
import os
import tempfile
import unittest
from pathlib import Path

from gaworld.forecast import effects as ffx


def _state_csv(path, rows):
    """Write a long-format agent_state_history.csv."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["agent_id", "step", "metric", "value"])
        for agent, step, metric, value in rows:
            writer.writerow([agent, step, metric, value])


class EffectsTests(unittest.TestCase):
    def _pair(self, tmp, shock_levels=(0.45, 0.50, 0.55)):
        """Two worlds with the same residents.

        The shocked world rises after the event step; the three residents do
        not rise by the same amount, because a cohort with no spread gives
        the bootstrap nothing to resample.
        """
        baseline = os.path.join(tmp, "baseline.csv")
        shock = os.path.join(tmp, "shock.csv")
        base_rows = []
        shock_rows = []
        for agent, level in zip(("1", "2", "3"), shock_levels, strict=True):
            for step in range(4):
                base_rows.append((agent, step, "stress", 0.20))
                shock_rows.append((agent, step, "stress", 0.20 if step < 2 else level))
        _state_csv(baseline, base_rows)
        _state_csv(shock, shock_rows)
        return baseline, shock

    def test_effect_is_measured_after_the_event_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp)
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertEqual(row["n"], 3)
            self.assertAlmostEqual(row["mean"], 0.30, places=6)
            self.assertLess(row["ci_low"], row["mean"])
            self.assertGreater(row["ci_high"], row["mean"])
            self.assertEqual(len(row["per_agent"]), 3)

    def test_a_uniform_cohort_reports_a_zero_width_interval(self):
        # Every resident moved by the same amount: the bootstrap has no
        # spread to resample and the interval comes back zero-width. That is
        # the honest reading — the report says so instead of widening it.
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp, shock_levels=(0.50, 0.50, 0.50))
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertAlmostEqual(row["mean"], 0.30, places=6)
            self.assertEqual(row["ci_low"], row["ci_high"])
            self.assertGreater(row["p"], 0.05)

    def test_an_event_after_the_last_step_yields_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp)
            rows = ffx.paired_effects(baseline, shock, event_step=9)
            self.assertEqual(rows, [])

    def test_a_metric_only_one_world_reports_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp)
            _state_csv(shock, [("1", 0, "emotion", 0.5)])
            rows = ffx.paired_effects(baseline, shock, event_step=0)
            self.assertNotIn("emotion", {item["metric"] for item in rows})

    def test_missing_files_yield_no_effects(self):
        self.assertEqual(ffx.paired_effects("/no/baseline.csv", "/no/shock.csv", event_step=0), [])


if __name__ == "__main__":
    unittest.main()
