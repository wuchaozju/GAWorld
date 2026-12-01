"""Browser smoke tests: two editors load and work in a real Chromium.

The Python and Node suites check the pages' code; these check that the pages
actually come up in a browser against the real dashboard server — the
Population Studio walks from its template step to the structure step and
re-checks the parameters, and the Agent Studio family editor opens and adds a
child. Nothing is saved, and any page error fails the test.

Skipped unless Playwright and a Chromium it can launch are installed::

    pip install playwright && python -m playwright install chromium

(CI installs both.)
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from gaworld.accounts import AccountStore
from gaworld.apps import dashboard_server as ds

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - depends on the environment
    sync_playwright = None

TIMEOUT_MS = 20_000


class BrowserSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("playwright is not installed")
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch()
        except Exception as exc:  # no browser binary, or missing system libraries
            cls.playwright.stop()
            raise unittest.SkipTest(f"Chromium cannot start: {str(exc).splitlines()[0]}") from exc
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), ds.DashboardHandler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def _page(self):
        page = self.browser.new_page()
        page.set_default_timeout(TIMEOUT_MS)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        self.addCleanup(page.close)
        return page, errors

    def test_economic_policy_compares_the_same_roster(self):
        page, errors = self._page()
        roster = [{"id": 1, "employment": "unemployed", "monthly_income": 0}]
        with (
            mock.patch("gaworld.research.economic_policy.economic_population", return_value=roster),
            mock.patch("gaworld.research.economic_policy.base_config", return_value={}),
        ):
            page.goto(self.base + "/site/dashboard/research.html?tab=policy")
            page.select_option("#epLever", "unemployment_benefit_daily")
            page.fill("#epValue", "20")
            page.fill("#epBudget", "600")
            page.click("#epRun")
            page.wait_for_selector("#epReport:visible")
            self.assertIn("预算达标", page.inner_text("#epReport"))
            page.fill("#epBudget", "599")
            self.assertFalse(page.is_visible("#epReport"))
            page.click("#epRun")
            page.wait_for_selector("#epReport:visible")
            self.assertIn("超出预算", page.inner_text("#epReport"))
            page.evaluate("window.setLocale('en')")
            self.assertIn("Over budget", page.inner_text("#epReport"))
            self.assertEqual(errors, [])

    def test_population_studio_walks_to_the_structure_step_and_rechecks(self):
        page, errors = self._page()
        page.goto(self.base + "/site/dashboard/population.html")
        # the schema loaded and the first parameter check came back
        page.wait_for_selector("#popIssues .pop-issue")
        page.click("#popNext")
        page.wait_for_selector('#popSteps .step.is-active[data-step="2"]')
        slider = page.wait_for_selector('#popPanel input[type="range"][data-path]')
        with page.expect_response(lambda r: r.url.endswith("/api/population/preview")) as checked:
            slider.evaluate("el => { el.value = el.min; el.dispatchEvent(new Event('input')); }")
        self.assertEqual(checked.value.status, 200)
        self.assertEqual(errors, [])

    def test_agent_studio_family_editor_adds_a_child(self):
        page, errors = self._page()
        # the editor re-renders when the family preview arrives: wait for it
        with page.expect_response(lambda r: "/api/family/preview" in r.url) as preview:
            page.goto(self.base + "/site/dashboard/studio.html")
        self.assertEqual(preview.value.status, 200)
        page.click('#stepRail button[data-step="5"]')
        page.locator('input[data-fam-manual="children"]').check()
        page.locator('[data-fam-add="children"]').click()
        page.wait_for_selector('[data-fam-name][data-fam-kind="children"]')
        self.assertEqual(errors, [])

    def test_member_analytics_loads_without_cross_world_summary(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.dict(os.environ, {"GAWORLD_ACCOUNTS_DB": os.path.join(directory, "accounts.sqlite")}),
            mock.patch.object(
                ds,
                "_live_analytics_paths",
                return_value={
                    "output_dir": os.path.join(directory, "output"),
                    "memory_dir": os.path.join(directory, "memory"),
                    "visualization_dir": os.path.join(directory, "visualization"),
                    "diary_dir": os.path.join(directory, "diaries"),
                },
            ),
            mock.patch.object(
                ds,
                "_replay_runs",
                return_value=[
                    {
                        "id": "output/visualization",
                        "kind": "live",
                        "label": "Browser fixture",
                        "trace_url": "/output/visualization/simulation_trace.json",
                        "avatar_base": "/output/visualization/",
                        "frame_count": 0,
                        "finished": False,
                        "generated_at": "",
                        "last_updated": "",
                        "sim_days": 1,
                        "agent_count": 0,
                    }
                ],
            ),
        ):
            store = AccountStore(os.environ["GAWORLD_ACCOUNTS_DB"])
            store.init_schema()
            store.create_user("analytics-member", "fixture-password", role="member")
            page, errors = self._page()
            response = page.request.post(
                self.base + "/api/auth/login",
                data={"nickname": "analytics-member", "password": "fixture-password"},
            )
            self.assertEqual(response.status, 200)
            requested = []
            page.on("request", lambda request: requested.append(request.url))
            # The workbench loads analysis only after selecting a recorded run.
            page.route(
                "**/output/visualization/simulation_trace.json",
                lambda route: route.fulfill(
                    json={"meta": {}, "map": {"nodes": []}, "agents": [], "frames": []},
                ),
            )
            page.goto(self.base + "/site/dashboard/analytics.html?view=analysis")
            page.wait_for_function("document.querySelector('#anOverview').children.length > 0")
            self.assertTrue(page.locator("#anSystemPanel").is_hidden())
            self.assertTrue(page.locator("#systemTab").is_hidden())
            self.assertFalse(page.locator("#anStatus").evaluate("el => el.classList.contains('is-error')"))
            self.assertFalse(any("/api/analytics/system" in url for url in requested))
            self.assertEqual(errors, [])
            page.close()

    def test_organization_comparison_offers_the_factors_and_says_what_differs(self):
        page, errors = self._page()
        context = {
            "providers": [{"name": "fixture", "model": "fixture"}],
            "default_provider": "fixture",
            "members": [{"id": index, "name": f"resident {index}"} for index in (1, 2, 3)],
            "baselines": ["random", "full", "hierarchy", "independent"],
        }
        page.route(
            "**/organization-intelligence/comparisons/context",
            lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(context)
            ),
        )
        page.goto(self.base + "/site/dashboard/research.html?tab=organization-intelligence")
        page.wait_for_selector("#ocExample")
        page.click("#ocExample")
        page.click("#ocAdopt")
        page.wait_for_selector('[data-oc-factor="topology"]')
        # Only the communication structure may differ by default, so a result
        # can be attributed to one mechanism instead of a bundle.
        self.assertTrue(page.locator('[data-oc-factor="topology"]').is_checked())
        self.assertFalse(page.locator('[data-oc-factor="roles"]').is_checked())
        page.wait_for_selector("#ocScopeNote:not(:empty)")
        self.assertIn("通信结构", page.inner_text("#ocScopeNote"))
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
