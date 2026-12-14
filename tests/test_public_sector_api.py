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
from pathlib import Path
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

    def test_overview_filters_by_run_before_taking_each_history_window(self):
        self._write("public_sector.change", [{"run": "latest", "government": "welfare"}])
        recent = [{"run": "latest", "day": day} for day in range(1, 131)]
        other = [{"run": "other", "day": day} for day in range(1, 131)]
        for table in ("daily", "fiscal", "metrics", "commitment", "opinion", "election"):
            self._write(f"public_sector.{table}", recent + other)

        runtime = api.public_runtime()
        self.assertEqual("latest", runtime["run"])
        for key in ("daily", "fiscal", "metrics", "commitments", "opinion"):
            self.assertEqual(recent[-120:], runtime[key], key)
        self.assertEqual(recent[-50:], runtime["elections"])
        # The standalone history endpoint remains a cross-run audit trail.
        self.assertEqual(other[-50:], api.public_elections()["rows"])

    def test_national_minimum_comes_from_the_live_registry_but_history_stays_pinned(self):
        from gaworld.country import registry

        root = Path(self.tmp.name)
        registry.create(root, "测试国", "XX")
        registry.default_seed(root).write_text("id\n1\n", encoding="utf-8")
        registry.assign(root, "", "XX")
        country = registry.publish(root, "XX", "basic_income_daily", 35)
        preview = api.public_runtime()
        self.assertIsNone(preview["run"])
        self.assertTrue(preview["enabled"])
        self.assertEqual({"basic_income_daily": 35}, preview["minimums"])
        self.assertEqual(35, preview["announced_policies"]["basic_income_daily"])

        row = {"run": "previous", "government": "baseline"}
        self._write("public_sector.change", [{**row, "day": 0, "policies": {"basic_income_daily": 35}}])
        self._write(
            "public_sector.daily",
            [{**row, "day": 1, "country": country, "target_policies": {"basic_income_daily": 35}}],
        )
        self._write("public_sector.decree", [{**row, "day": 2, "lever": "basic_income_daily", "to": 10}])
        registry.publish(root, "XX", "basic_income_daily", 50)
        runtime = api.public_runtime()
        self.assertEqual({"basic_income_daily": 50}, runtime["minimums"])
        self.assertEqual(35, runtime["announced_policies"]["basic_income_daily"])

    def test_an_untagged_legacy_change_cannot_claim_a_tagged_settlement(self):
        self._write("public_sector.change", [{"government": "minimal"}])
        self.assertEqual("minimal", api.public_runtime()["government"])
        self._write("public_sector.daily", [{"run": "r", "government": "welfare"}])
        runtime = api.public_runtime()
        self.assertEqual("r", runtime["run"])
        self.assertEqual([], runtime["changes"])
        self.assertEqual("welfare", runtime["government"])
        self.assertFalse(runtime["has_policy_snapshot"])

    def test_historical_program_survives_a_government_being_replaced_or_removed(self):
        current = {"run": "r", "government": "removed"}
        previous = {"run": "r", "government": "welfare"}
        self._write(
            "public_sector.change",
            [
                {**previous, "day": 0},
                {
                    **current,
                    "day": 4,
                    "_time": "11:00",
                    "name": "当时名称",
                    "policies": {"min_hourly_wage": 13, "pension_daily": 20},
                },
            ],
        )
        self._write("public_sector.daily", [{**previous, "day": 3, "target_policies": {"pension_daily": 99}}])
        self._write(
            "public_sector.decree",
            [
                {**current, "day": 4, "_time": "09:00", "lever": "pension_daily", "to": 5},
                {**previous, "day": 4, "lever": "pension_daily", "to": 7},
                {**current, "day": 4, "_time": "12:00", "lever": "min_hourly_wage", "to": 15},
            ],
        )
        runtime = api.public_runtime()
        self.assertEqual("当时名称", runtime["announced_name"])
        self.assertTrue(runtime["has_policy_snapshot"])
        self.assertEqual({"min_hourly_wage": 15, "pension_daily": 20}, runtime["announced_policies"])
        self.assertIn("当时名称", runtime["announced_brief"])
        self.assertIn("最低时薪 15 元", runtime["announced_summary"])

    def test_daily_target_is_a_snapshot_even_when_the_change_log_is_unavailable(self):
        row = {"run": "r", "government": "welfare"}
        self._write("public_sector.daily", [{**row, "day": 3, "target_policies": {"pension_daily": 90}}])
        self._write(
            "public_sector.decree",
            [
                {**row, "day": 1, "lever": "pension_daily", "to": 10},
                {**row, "day": 4, "lever": "min_hourly_wage", "to": 20},
            ],
        )
        runtime = api.public_runtime()
        self.assertEqual("welfare", runtime["government"])
        self.assertEqual({"pension_daily": 90, "min_hourly_wage": 20}, runtime["announced_policies"])
        self.assertTrue(runtime["has_policy_snapshot"])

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
        self._write(
            "public_sector.opinion",
            [
                {
                    "run": "r1",
                    "day": 1,
                    "residents": 12,
                    "mean_support": 0.42,
                    "mean_trust": 0.51,
                    "top_grievances": ["失业没救济"],
                },
            ],
        )
        body, status = api.handle_get("/api/external-systems/public/opinion")
        self.assertEqual(200, status)
        self.assertEqual(1, len(body["rows"]))
        self.assertEqual(0.42, body["rows"][0]["mean_support"])
        self.assertEqual(["失业没救济"], body["rows"][0]["top_grievances"])

    def test_the_elections_route_serves_every_election(self):
        self._write(
            "public_sector.election",
            [
                {
                    "run": "r1",
                    "day": 30,
                    "candidates": ["welfare", "minimal"],
                    "names": {"welfare": "福利型政府", "minimal": "小政府"},
                    "counts": {"welfare": 3, "minimal": 7},
                    "cast": 10,
                    "winner": "minimal",
                },
            ],
        )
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
