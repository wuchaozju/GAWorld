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

    def test_organization_create_request_progress_in_console(self):
        page, errors = self._page()
        org = {"organization_id": "shop", "name": "河畔超市", "kind": "company", "status": "open"}
        overview = {"organizations": [], "enabled": False, "can_write": True}
        command = {"organization_id": "shop", "type": "create", "status": "pending", "payload": org}
        page.route("**/api/organizations", lambda r: r.fulfill(json=overview))
        page.route("**/api/organizations/commands", lambda r: r.fulfill(json={"commands": [command]}))
        page.route("**/api/organizations/shop", lambda r: r.fulfill(json=org))
        page.route("**/api/organizations/shop/history", lambda r: r.fulfill(json={"history": []}))
        page.goto(self.base + "/console#organizations")
        panel = page.frame_locator('iframe[title="organizations"]')
        panel.get_by_text("排队等待", exact=True).first.wait_for()
        self.assertIn("河畔超市", panel.locator("#orgList").inner_text())
        self.assertIn("待创建", panel.locator("#orgCount").inner_text())
        self.assertIn("持久组织", panel.locator("#orgStatus").inner_text())
        self.assertEqual(panel.locator("#orgList button").count(), 0)
        self.assertTrue(panel.get_by_role("link", name="打开配置").is_visible())

        overview.update(organizations=[org], enabled=True)
        command.update(status="applied")
        panel.locator("#orgRefresh").click()
        panel.locator("#orgList button").click()
        panel.locator("#orgDetail h2").wait_for()
        self.assertEqual(panel.locator("#orgDetail h2").inner_text(), "河畔超市")
        self.assertNotIn("待创建", panel.locator("#orgCount").inner_text())
        self.assertIn("发布岗位", panel.locator("#orgCommandType").inner_text())
        self.assertFalse(panel.get_by_role("link", name="打开配置").is_visible())
        self.assertEqual(errors, [])

    def test_terminal_game_navigation_and_deal(self):
        page, errors = self._page()
        page.goto(self.base + "/site/terminal/console.html")
        page.locator('.nav a[href="games.html"]').click()
        self.assertTrue(page.url.endswith("/site/terminal/games.html"))
        page.locator('a[href$="/guess.html"]').click()
        page.wait_for_selector("#gDealBtn:enabled")
        with page.expect_response(lambda r: r.url.endswith("/api/games/guess/deal")) as deal:
            page.locator("#gDealBtn").click()
        self.assertEqual(deal.value.status, 200)
        self.assertEqual(errors, [])

    def test_map_file_buttons_load_the_chosen_map_in_both_viewers(self):
        page, errors = self._page()
        payload = {"nodes": [{"id": "square", "name": "广场", "grid_x": 1, "grid_y": 1}], "edges": []}
        for path in ("citymap/index.html", "terminal/citymap.html"):
            with self.subTest(path=path):
                page.goto(self.base + "/site/" + path)
                with page.expect_file_chooser() as opened:
                    page.locator("button:has(#f-map)").click()
                opened.value.set_files(
                    {
                        "name": "square.json",
                        "mimeType": "application/json",
                        "buffer": json.dumps(payload).encode(),
                    }
                )
                page.wait_for_function(
                    "document.getElementById('data-status').textContent.includes('square.json')"
                )
                self.assertEqual(errors, [])

    def test_fos_download_preserves_generated_text_across_languages(self):
        page, errors = self._page()
        page.route("**/api/fos-export", lambda route: route.fulfill(json={"prompt": "Example prompt"}))
        page.goto(self.base + "/dashboard")
        page.locator("section:has(> .fos-options) .collapse-toggle").click()
        download = page.locator("#fosDownloadBtn")
        self.assertTrue(download.is_disabled())
        self.assertTrue(page.locator("#fosCopyBtn").is_disabled())
        page.locator("#fosExportBtn").click()
        page.wait_for_selector("#fosDownloadBtn:enabled")
        page.evaluate("setLocale('en')")
        with page.expect_download() as downloaded:
            download.click()
        self.assertEqual(downloaded.value.path().read_text(), "Example prompt")
        self.assertEqual(errors, [])

    def test_serial_submit_can_retry_after_a_rejected_request(self):
        page, errors = self._page()
        page.route(
            "**/api/games/serial/run", lambda route: route.fulfill(status=422, json={"error": "测试重试"})
        )
        page.goto(self.base + "/site/dashboard/serial.html")
        for index in (0, 1):
            page.locator("#sAgents input").nth(index).check()
        for _ in range(2):
            with page.expect_response(lambda r: r.url.endswith("/api/games/serial/run")):
                page.locator("#sRunBtn").click()
            page.wait_for_function("document.getElementById('sStatus').textContent.includes('测试重试')")
            self.assertTrue(page.locator("#sRunBtn").is_enabled())
        self.assertEqual(errors, [])

    def test_replay_indoor_button_becomes_available_after_loading_a_place(self):
        page, errors = self._page()
        url = self.base + "/output/visualization/example.json"
        trace = {"map": {"nodes": [], "edges": []}, "frames": [], "agents": []}
        page.route(url, lambda route: route.fulfill(json=trace))
        page.goto(self.base + "/site/simviz/village.html?data=" + url)
        page.wait_for_function("window.__SIMVIZ__?.state.trace")
        self.assertTrue(page.locator("#viewIndoorBtn").is_disabled())
        trace["map"]["nodes"].append({"id": "square", "name": "广场", "grid_x": 1, "grid_y": 1})
        page.locator("#reloadBtn").click()
        page.locator("#viewIndoorBtn").click()
        page.wait_for_function("window.__SIMVIZ__.state.indoorLoc === 'square'")
        page.locator("#viewVillageBtn").click()
        page.wait_for_function("window.__SIMVIZ__.state.view === 'village'")
        self.assertEqual(errors, [])

    def test_economic_policy_compares_the_same_roster(self):
        page, errors = self._page()
        roster = [{"id": 1, "employment": "unemployed", "monthly_income": 0}]
        with (
            mock.patch("gaworld.research.economic_policy.economic_population", return_value=roster),
            mock.patch("gaworld.research.economic_policy.base_config", return_value={}),
        ):
            page.goto(self.base + "/site/dashboard/research.html?tab=policy")
            page.click('[data-policy-mode="economic"]')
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

    def test_economic_policy_compares_options_within_budget(self):
        page, errors = self._page()
        roster = [{"id": 1, "employment": "unemployed", "monthly_income": 0}]
        with (
            mock.patch("gaworld.research.economic_policy.economic_population", return_value=roster),
            mock.patch("gaworld.research.economic_policy.base_config", return_value={}),
        ):
            page.goto(self.base + "/site/dashboard/research.html?tab=policy")
            page.click('[data-policy-mode="economic"]')
            page.select_option("#epLever", "unemployment_benefit_daily")
            page.fill("#epValue", "20")
            page.fill("#epBudget", "450")
            page.fill("#epOptions", "5，15, 25")
            with page.expect_response(
                lambda r: r.url.endswith("/api/research/policy/economic-test")
            ) as result:
                page.click("#epRun")
            self.assertEqual(result.value.request.post_data_json["alternatives"], [5, 15, 25])
            page.wait_for_selector("#epReport #epDecision:visible")
            self.assertRegex(page.inner_text("#epDecision"), r"(?<!\d)15(?!\d)")
            self.assertEqual(page.inner_text("#epReport button[aria-pressed=true]"), "15")
            self.assertIn("新增净支出 450 元", page.inner_text("#epReport"))
            page.click('#epReport button[data-ep-index="1"]')
            selected = page.locator('#epReport button[aria-pressed="true"]')
            self.assertEqual(selected.inner_text(), "5")
            self.assertIn("候选 5。", page.inner_text("#epReport"))
            self.assertIn("新增净支出 150 元", page.inner_text("#epReport"))
            page.fill("#epOptions", "20")
            self.assertFalse(page.is_visible("#epReport"))
            page.click("#epRun")
            page.wait_for_selector("#epProgress.is-error:visible")
            self.assertFalse(page.is_visible("#epReport"))
            self.assertTrue(page.is_enabled("#epRun"))
        self.assertEqual(errors, [])

    def test_housing_policy_shows_paired_changes_and_preserves_draft(self):
        page, errors = self._page()
        page.goto(self.base + "/site/dashboard/research.html?tab=policy")
        page.fill("#psPolicy", "保留这份租房补贴草案")
        page.click('[data-policy-mode="housing"]')
        self.assertIn("policy_mode=housing", page.url)
        self.assertFalse(page.is_visible("#psForm"))
        page.click('#housingForm button[type="submit"]')
        page.wait_for_selector("#housingChange:visible")
        self.assertIn("4,500", page.inner_text("#housingChange"))
        rows = page.locator("#housingSummary tr")
        self.assertEqual(rows.count(), 5)
        for row in rows.all():
            self.assertEqual(row.locator("td").count(), 4)
        # Three of eight households moved without the subsidy, none with it.
        self.assertIn("-37.5", rows.first.locator("td").last.inner_text().replace("−", "-"))
        page.click("#housingResult summary")
        self.assertEqual(page.locator("#housingFamilies tr").count(), 8)
        page.fill('#housingForm input[name="subsidy"]', "0")
        self.assertFalse(page.is_visible("#housingResult"))
        page.click('[data-policy-mode="responses"]')
        self.assertNotIn("policy_mode=", page.url)
        self.assertFalse(page.is_visible("#housingForm"))
        self.assertEqual(page.input_value("#psPolicy"), "保留这份租房补贴草案")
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
        # Open the step while the first preview is pending. A second request
        # used to overwrite the manual selection as the user clicked Add.
        pending = []
        page.route("**/api/family/preview?*", lambda route: pending.append(route))
        with page.expect_request(lambda r: "/api/family/preview" in r.url):
            page.goto(self.base + "/site/dashboard/studio.html")
        page.click('#stepRail button[data-step="5"]')
        with page.expect_response(lambda r: "/api/family/preview" in r.url) as preview:
            pending[0].continue_()
        self.assertEqual(preview.value.status, 200)
        page.locator('input[data-fam-manual="children"]').check()
        page.locator('[data-fam-add="children"]').click()
        page.wait_for_selector('[data-fam-name][data-fam-kind="children"]')
        self.assertEqual(len(pending), 1)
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
        active = page.locator('.rw-tab[aria-selected="true"]')
        self.assertEqual(active.get_attribute("id"), "rwTabOrganizationIntelligence")
        self.assertEqual(page.locator(".rw-tab#rwTabGovernance").count(), 0)
        self.assertTrue(page.locator("#rwPaneGovernance").is_hidden())
        page.click("#ocExample")
        page.click("#ocAdopt")
        page.wait_for_selector('[data-oc-factor="topology"]')
        # Direct design retains the original network comparison and any
        # instructions supplied by the researcher.
        self.assertTrue(page.locator('[data-oc-factor="topology"]').is_checked())
        self.assertTrue(page.locator('[data-oc-factor="rules"]').is_checked())
        self.assertFalse(page.locator('[data-oc-factor="roles"]').is_checked())
        page.wait_for_selector("#ocScopeNote:not(:empty)")
        self.assertIn("通信结构", page.inner_text("#ocScopeNote"))
        # Returning to the comparison must keep the user's draft.
        roles = page.locator('[data-oc-factor="roles"]')
        roles.check()
        page.click("#rwTabGovernance")
        page.wait_for_selector("#rwPaneOrganizationIntelligence #rwPaneGovernance")
        self.assertTrue(page.locator("#oiComparisonPane").is_hidden())
        self.assertEqual(active.get_attribute("id"), "rwTabOrganizationIntelligence")
        self.assertIn("tab=governance", page.url)
        page.click('#oiWorkflow [data-oc-step="1"]')
        roles.wait_for()
        self.assertTrue(roles.is_checked())
        self.assertIn("tab=organization-intelligence", page.url)
        self.assertEqual(active.inner_text(), "组织智能与治理")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
