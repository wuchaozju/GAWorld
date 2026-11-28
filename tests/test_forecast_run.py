"""Tests for the forecast orchestrator and the run store (gaworld.forecast.run).

What we defend:

* a run record is written and read back, and the store lists it;
* a run id is a filename: anything that is not a plain id is refused, so a
  run id can never escape the run directory;
* deleting a run removes it;
* a run reads all three tracks side by side — the mechanism frequency, the
  residents' rate and the shock track's effects — and never averages them
  into one number;
* a run's artifacts live together: the report, the raw readings and the run
  record itself.

No LLM is reached and no simulation is run: the three tracks are injected
as fakes.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from gaworld.forecast import run as fcrun


def _fake_worlds(seeds: int = 8) -> list[dict[str, object]]:
    """Every seed's pair of worlds: one quiet world grows the event.

    The quiet world of the first seed hits the event on its own; the other
    quiet worlds do not. The shocked worlds never count — the event was
    injected into them, so they say nothing about the city.
    """
    worlds: list[dict[str, object]] = []
    for index in range(1, seeds + 1):
        hit = index == 1
        worlds.append(
            {
                "world_id": f"s{index}-baseline",
                "role": "baseline",
                "status": "done",
                "matched": {"hit": hit, "matches": [], "suspects": []},
            }
        )
        worlds.append(
            {
                "world_id": f"s{index}-shock",
                "role": "shock",
                "status": "done",
                "matched": {"hit": False, "matches": [], "suspects": []},
            }
        )
    return worlds


def _fake_rehearsal() -> dict[str, object]:
    return {"rate": 0.5, "n": 6, "invalid": 0, "forms": {}, "responses": {}, "answers": []}


def _fake_effects() -> list[dict[str, object]]:
    return [
        {
            "metric": "stress",
            "mean": 0.1,
            "ci_low": 0.0,
            "ci_high": 0.2,
            "p": 0.1,
            "q": 0.1,
            "n": 6,
            "per_agent": {},
        }
    ]


def _scenario():
    from gaworld.forecast import scenario as fcs

    return fcs.normalize_scenario(
        {"city": "wuzhen", "event": "cold_wave", "horizon": "1w", "seeds": 8, "residents": 6},
        cities=[{"slug": "wuzhen", "name": "乌镇"}],
    )


class RunStoreTests(unittest.TestCase):
    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                fcrun.save_run({"id": "fc_test_1", "city": "wuzhen"})
                loaded = fcrun.load_run("fc_test_1")
                self.assertEqual(loaded["city"], "wuzhen")
                self.assertEqual([item["id"] for item in fcrun.list_runs()], ["fc_test_1"])
            finally:
                fcrun.set_root(None)

    def test_a_bad_id_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                self.assertIsNone(fcrun.load_run("../etc/passwd"))
                self.assertFalse(fcrun.delete_run("../etc/passwd"))
                with self.assertRaises(KeyError):
                    fcrun.save_run({"id": "../etc/passwd"})
                self.assertEqual(list(Path(tmp).iterdir()), [])
            finally:
                fcrun.set_root(None)

    def test_delete_removes_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                fcrun.save_run({"id": "fc_test_2"})
                self.assertTrue(fcrun.delete_run("fc_test_2"))
                self.assertIsNone(fcrun.load_run("fc_test_2"))
            finally:
                fcrun.set_root(None)


class OrchestratorTests(unittest.TestCase):
    def test_a_run_reads_all_three_tracks(self):
        scenario = _scenario()
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                run = fcrun.run_forecast(
                    scenario,
                    simulate=lambda sc, run_id: _fake_worlds(),
                    rehearse=lambda sc: _fake_rehearsal(),
                    effects=lambda sc, worlds: _fake_effects(),
                )
            finally:
                fcrun.set_root(None)

        self.assertEqual(run["mechanism"]["hits"], 1)
        self.assertEqual(run["verdict"]["key"], "unlikely")
        self.assertEqual(run["agreement"], "divergent")
        self.assertEqual(len(run["impact"]["effects"]), 1)
        self.assertTrue(run["id"].startswith("fc_"))

    def test_the_three_tracks_are_not_averaged_into_one_number(self):
        scenario = _scenario()
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                run = fcrun.run_forecast(
                    scenario,
                    simulate=lambda sc, run_id: _fake_worlds(),
                    rehearse=lambda sc: _fake_rehearsal(),
                    effects=lambda sc, worlds: _fake_effects(),
                )
            finally:
                fcrun.set_root(None)

        # Each track keeps its own number.
        self.assertAlmostEqual(run["mechanism"]["frequency"], 1 / 8, places=6)
        self.assertEqual(run["resident"]["rate"], 0.5)
        self.assertAlmostEqual(run["impact"]["effects"][0]["mean"], 0.1, places=6)
        # The band reads the mechanism track alone; the residents' rate and
        # the effect sizes never leak into it.
        self.assertEqual(run["verdict"]["frequency"], run["mechanism"]["frequency"])
        # The flag only says whether the two tracks point the same way.
        self.assertEqual(run["agreement"], "divergent")

    def test_the_run_keeps_its_own_directory(self):
        scenario = _scenario()
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                run = fcrun.run_forecast(
                    scenario,
                    simulate=lambda sc, run_id: _fake_worlds(),
                    rehearse=lambda sc: _fake_rehearsal(),
                    effects=lambda sc, worlds: _fake_effects(),
                )
                fcrun.save_run(run)

                root = Path(tmp)
                directory = root / run["id"]
                self.assertTrue((directory / "report.md").exists())
                self.assertTrue((directory / "rehearsal.json").exists())
                self.assertTrue((directory / "estimate.json").exists())
                # The run record itself sits beside that directory.
                self.assertTrue(os.path.exists(os.path.join(tmp, f"{run['id']}.json")))
                self.assertFalse((directory / f"{run['id']}.json").exists())
                # And it reads back as the run that was written.
                self.assertEqual(fcrun.load_run(run["id"])["id"], run["id"])
            finally:
                fcrun.set_root(None)
