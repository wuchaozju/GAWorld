"""Tests for the 未来预测 HTTP routes (gaworld.apps.forecast_api).

What we defend:

* the tab's one GET carries the event bank, the horizons with their step plans,
  the cities and the limits — everything the page draws itself;
* every horizon's plan adds up (the span plus the aftermath);
* :mod:`gaworld.apps.research_api` really forwards the forecast paths;
* a bad request (an unknown city, an event that is not in the bank) is a 400
  with an explanation, not a 500;
* an unknown run is a 404 — never a 403 that would confirm it exists.

No LLM is reached and no simulation is started: the runs are only validated,
never executed.
"""

from __future__ import annotations

import tempfile
import time
import unittest
from unittest.mock import patch

from gaworld.apps import forecast_api, research_api
from gaworld.forecast import run as fcrun


def _wait_for(job_id: str, timeout: float = 5.0) -> dict:
    """The job runs on a thread; wait for it to finish."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        record = forecast_api._JOBS.status(job_id)
        if record and record.get("status") in {"done", "failed"}:
            return record
        time.sleep(0.02)
    raise AssertionError(f"the job did not finish: {job_id}")


class ForecastApiTests(unittest.TestCase):
    def setUp(self):
        forecast_api.reset()

    def test_the_bank_is_listed(self):
        payload, status = forecast_api.handle_get("/api/research/forecast")
        self.assertEqual(status, 200)
        self.assertTrue(payload["events"])
        self.assertTrue(payload["horizons"])
        self.assertTrue(payload["cities"])
        self.assertIn("limits", payload)

    def test_the_bands_are_listed_with_the_numbers_that_decide_them(self):
        """The page shows the reader where a run landed, so it needs the
        bands and the thresholds — from the same place the verdict reads
        them, or the table drifts away from the rule."""
        from gaworld.forecast.verdict import BANDS

        payload, _ = forecast_api.handle_get("/api/research/forecast")
        bands = payload["bands"]
        self.assertEqual(len(bands), len(BANDS) + 1)
        for row, (lower, key, label) in zip(bands[: len(BANDS)], BANDS, strict=True):
            self.assertEqual(row["key"], key)
            self.assertEqual(row["label"], label)
            self.assertEqual(row["lower"], lower)
            self.assertTrue(row["range_label"])
        self.assertEqual(bands[-1]["key"], "insufficient")

    def test_horizons_carry_their_step_plan(self):
        payload, _ = forecast_api.handle_get("/api/research/forecast")
        for horizon in payload["horizons"]:
            self.assertIn("total_steps", horizon)
            self.assertIn("event_day", horizon)
            self.assertEqual(horizon["total_steps"], horizon["span_steps"] + horizon["after_steps"])

    def test_research_api_forwards_the_forecast_paths(self):
        payload, status = research_api.handle_get("/api/research/forecast")
        self.assertEqual(status, 200)
        self.assertTrue(payload["events"])

    def test_a_bad_request_is_a_400(self):
        payload, status = forecast_api.handle_post("/api/research/forecast/run", {"city": "atlantis"})
        self.assertEqual(status, 400)
        self.assertIn("error", payload)

    def test_a_missing_event_is_a_400(self):
        _payload, status = forecast_api.handle_post(
            "/api/research/forecast/run",
            {"city": "wuzhen", "event": "no_such_event", "horizon": "1w"},
        )
        self.assertEqual(status, 400)

    def test_an_unknown_run_is_a_404(self):
        _payload, status = forecast_api.handle_get("/api/research/forecast/fc_nope")
        self.assertEqual(status, 404)

    def test_a_path_that_escapes_the_run_directory_is_a_404(self):
        for path in (
            "/api/research/forecast/..",
            "/api/research/forecast/..%2f..%2fetc",
            "/api/research/forecast/fc_../..",
        ):
            payload, status = forecast_api.handle_get(path)
            self.assertEqual(status, 404, path)
            self.assertIn("error", payload)


class ForecastRunLifecycleTests(unittest.TestCase):
    """A run is a job that writes a record; the record is read, exported, deleted."""

    def setUp(self):
        forecast_api.reset()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        fcrun.set_root(self._tmp.name)
        self.addCleanup(fcrun.set_root, None)

        self._fake = {
            "id": "fc_test_run",
            "city": "wuzhen",
            "city_name": "乌镇",
            "event": {"id": "cold_wave", "name": "寒潮", "origin": "endogenous"},
            "mechanism": {"frequency": 0.5, "hits": 2, "ok_worlds": 4},
            "resident": {"rate": 0.5, "n": 6},
            "agreement": "consistent",
            "verdict": {"key": "likely", "label": "更可能发生"},
            "impact": {"effects": []},
            "worlds": [],
            "rehearsal": {},
        }

        def fake_run_forecast(scenario, simulate=None, rehearse=None, effects=None, progress=None):
            record = dict(self._fake)
            record["id"] = "fc_test_run"
            return record

        self._patch = patch.object(fcrun, "run_forecast", fake_run_forecast)
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def test_a_run_is_a_job_that_finishes(self):
        payload, status = forecast_api.handle_post(
            "/api/research/forecast/run",
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
        )
        self.assertEqual(status, 202)
        job_id = payload["job_id"]
        self.assertTrue(job_id)

        record = _wait_for(job_id)
        self.assertEqual(record["status"], "done")
        self.assertEqual(record["result"]["run_id"], "fc_test_run")

    def test_the_job_can_be_polled(self):
        payload, _ = forecast_api.handle_post(
            "/api/research/forecast/run",
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
        )
        _wait_for(payload["job_id"])
        record, status = forecast_api.handle_get(f"/api/research/forecast/jobs/{payload['job_id']}")
        self.assertEqual(status, 200)
        self.assertEqual(record["status"], "done")

    def test_an_unknown_job_is_a_404(self):
        payload, status = forecast_api.handle_get("/api/research/forecast/jobs/nope")
        self.assertEqual(status, 404)
        self.assertIn("error", payload)

    def test_a_finished_run_can_be_read_exported_and_deleted(self):
        payload, _ = forecast_api.handle_post(
            "/api/research/forecast/run",
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
        )
        _wait_for(payload["job_id"])

        run, status = forecast_api.handle_get("/api/research/forecast/fc_test_run")
        self.assertEqual(status, 200)
        self.assertEqual(run["city"], "wuzhen")

        export, status = forecast_api.handle_get("/api/research/forecast/fc_test_run/export")
        self.assertEqual(status, 200)
        self.assertTrue(export["markdown"])

        deleted, status = forecast_api.handle_post("/api/research/forecast/fc_test_run/delete", {})
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

        _run, status = forecast_api.handle_get("/api/research/forecast/fc_test_run")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
