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

    def test_two_worlds_that_start_alike_are_balanced(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp)
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertAlmostEqual(row["pre_gap"], 0.0, places=6)
            self.assertAlmostEqual(row["did"], row["mean"], places=6)
            self.assertTrue(row["balanced"])

    def test_a_gap_before_the_event_is_reported_and_the_did_cancels_it(self):
        """The model writes the city's own days, and it does not write them
        the same way twice — so the two worlds can already differ before the
        event. That gap is reported, and the DiD removes it."""
        with tempfile.TemporaryDirectory() as tmp:
            baseline = os.path.join(tmp, "baseline.csv")
            shock = os.path.join(tmp, "shock.csv")
            base_rows = []
            shock_rows = []
            for agent, level in zip(("1", "2", "3"), (0.05, 0.10, 0.15), strict=True):
                for step in range(4):
                    base_rows.append((agent, step, "stress", 0.20))
                    # The two worlds already differ by 0.15 before the event.
                    shock_rows.append((agent, step, "stress", 0.35 if step < 2 else 0.35 + level))
            _state_csv(baseline, base_rows)
            _state_csv(shock, shock_rows)
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertAlmostEqual(row["pre_gap"], 0.15, places=6)
            self.assertAlmostEqual(row["mean"], 0.25, places=6)
            self.assertAlmostEqual(row["did"], 0.10, places=6)
            self.assertFalse(row["balanced"])

    def test_a_significant_effect_on_unbalanced_worlds_is_flagged(self):
        """The same ladder the counterfactual module climbs: a significant
        effect on worlds that started apart is flagged, not called."""
        with tempfile.TemporaryDirectory() as tmp:
            baseline = os.path.join(tmp, "baseline.csv")
            shock = os.path.join(tmp, "shock.csv")
            base_rows = []
            shock_rows = []
            for agent in range(1, 13):
                for step in range(4):
                    base_rows.append((str(agent), step, "stress", 0.20))
                    shock_rows.append((str(agent), step, "stress", 0.35 if step < 2 else 0.55))
            _state_csv(baseline, base_rows)
            _state_csv(shock, shock_rows)
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertEqual(row["n"], 12)
            self.assertFalse(row["balanced"])
            self.assertEqual(row["verdict"], "unbalanced")

    def test_pooling_is_over_the_seeds_not_the_residents(self):
        """A seed is one draw of the whole simulation, so the unit of
        replication is the seed — the pooled interval is a t-interval over
        the seeds."""
        rows = [
            {
                "metric": "stress",
                "seed": "s1",
                "n": 6,
                "mean": 0.30,
                "pre_gap": 0.0,
                "did": 0.30,
                "balanced": True,
            },
            {
                "metric": "stress",
                "seed": "s2",
                "n": 6,
                "mean": 0.32,
                "pre_gap": 0.0,
                "did": 0.32,
                "balanced": True,
            },
            {
                "metric": "stress",
                "seed": "s3",
                "n": 6,
                "mean": 0.34,
                "pre_gap": 0.0,
                "did": 0.34,
                "balanced": True,
            },
        ]
        pooled = ffx.pool_effects(rows)
        self.assertEqual(len(pooled), 1)
        row = pooled[0]
        self.assertEqual(row["seeds"], 3)
        self.assertAlmostEqual(row["mean"], 0.32, places=6)
        self.assertLess(row["ci_low"], row["mean"])
        self.assertGreater(row["ci_high"], row["mean"])
        self.assertEqual(row["verdict"], "replicated")
        self.assertEqual(len(row["per_seed"]), 3)

    def test_pooling_keeps_one_unbalanced_seed_unbalanced(self):
        rows = [
            {
                "metric": "stress",
                "seed": "s1",
                "n": 6,
                "mean": 0.10,
                "pre_gap": 0.0,
                "did": 0.10,
                "balanced": True,
            },
            {
                "metric": "stress",
                "seed": "s2",
                "n": 6,
                "mean": 0.20,
                "pre_gap": 0.5,
                "did": -0.3,
                "balanced": False,
            },
        ]
        row = ffx.pool_effects(rows)[0]
        self.assertFalse(row["balanced"])
        self.assertEqual(row["seeds"], 2)


if __name__ == "__main__":
    unittest.main()
