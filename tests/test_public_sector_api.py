"""The public sector's read-only routes: the books, the metrics, the promises.

Each of these is a GET on the external-systems panel's public namespace, and
each one has to be in the openapi document — ``tests/test_openapi.py`` fails
on a route nobody documented, and ``gaworld.client`` calls by operation id.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gaworld.apps import external_systems_api as api
from gaworld.apps import openapi, world_paths


class PublicSectorRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._saved = (world_paths.REPO_ROOT, world_paths.DASHBOARD_CONFIG_PATH)
        world_paths.REPO_ROOT = self.tmp.name
        world_paths.DASHBOARD_CONFIG_PATH = os.path.join(self.tmp.name, "dashboard_config.json")
        self.records = os.path.join(self.tmp.name, "output", "records")
        os.makedirs(self.records, exist_ok=True)
        # The records dir is bound to the real repo at import time.
        patcher = mock.patch.object(world_paths, "records_dir", return_value=self.records)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        world_paths.REPO_ROOT, world_paths.DASHBOARD_CONFIG_PATH = self._saved
        self.tmp.cleanup()

    def _write(self, table, rows):
        path = os.path.join(self.records, f"{table}.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def test_the_fiscal_route_serves_the_books(self):
        self._write(
            "public_sector.fiscal",
            [
                {"run": "r1", "day": 1, "revenue": 100.0, "outlay": 250.0, "debt": 150.0},
            ],
        )
        body, status = api.handle_get("/api/external-systems/public/fiscal")
        self.assertEqual(200, status)
        self.assertEqual(1, len(body["rows"]))
        self.assertEqual(250.0, body["rows"][0]["outlay"])

    def test_the_metrics_route_serves_the_performance_numbers(self):
        self._write(
            "public_sector.metrics",
            [
                {"run": "r1", "day": 1, "gini": 0.31, "unemployment_rate": 0.05},
            ],
        )
        body, status = api.handle_get("/api/external-systems/public/metrics")
        self.assertEqual(200, status)
        self.assertEqual(0.31, body["rows"][0]["gini"])

    def test_the_commitments_route_serves_the_promises(self):
        self._write(
            "public_sector.commitment",
            [
                {"run": "r1", "day": 1, "event": "made", "lever": "pension_daily", "floor": 120.0},
            ],
        )
        body, status = api.handle_get("/api/external-systems/public/commitments")
        self.assertEqual(200, status)
        self.assertEqual("made", body["rows"][0]["event"])

    def test_an_empty_book_is_an_empty_list_not_an_error(self):
        body, status = api.handle_get("/api/external-systems/public/fiscal")
        self.assertEqual(200, status)
        self.assertEqual([], body["rows"])

    def test_the_opinion_route_serves_the_day_s_opinion(self):
        self._write("public_sector.opinion", [
            {
                "run": "r1", "day": 1, "residents": 12, "mean_support": 0.42,
                "mean_trust": 0.51, "top_grievances": ["失业没救济"],
            },
        ])
        body, status = api.handle_get("/api/external-systems/public/opinion")
        self.assertEqual(200, status)
        self.assertEqual(1, len(body["rows"]))
        self.assertEqual(0.42, body["rows"][0]["mean_support"])
        self.assertEqual(["失业没救济"], body["rows"][0]["top_grievances"])

    def test_the_elections_route_serves_every_election(self):
        self._write("public_sector.election", [
            {
                "run": "r1", "day": 30, "candidates": ["welfare", "minimal"],
                "names": {"welfare": "福利型政府", "minimal": "小政府"},
                "counts": {"welfare": 3, "minimal": 7}, "cast": 10, "winner": "minimal",
            },
        ])
        body, status = api.handle_get("/api/external-systems/public/elections")
        self.assertEqual(200, status)
        self.assertEqual(1, len(body["rows"]))
        self.assertEqual("minimal", body["rows"][0]["winner"])

    def test_the_new_routes_are_documented(self):
        paths = openapi.spec()["paths"]
        for path in (
            "/api/external-systems/public/fiscal",
            "/api/external-systems/public/metrics",
            "/api/external-systems/public/commitments",
            "/api/external-systems/public/opinion",
            "/api/external-systems/public/elections",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)
                self.assertIn("get", paths[path])


if __name__ == "__main__":
    unittest.main()
