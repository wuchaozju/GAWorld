"""The External Systems panel: observation payloads, config edits, interventions.

Four failure modes drive the choice of what is covered here, because each one
would otherwise be invisible until a user hit it in the browser:

* **A single non-finite float kills the whole response.** The economy config's
  top tax bracket is ``float("inf")``; ``json.dumps`` emits a bare ``Infinity``
  token and ``JSON.parse`` rejects the *entire* body, so the panel renders
  "无法加载" with a green backend. That is a serialization test, not a UI one.
* **A config patch that writes the wrong shape corrupts the simulator's input.**
  The panel edits ~150 leaves through one generic coercion path, so the
  coercion is tested directly rather than field by field.
* **Routing delegation is a branch in a 60-branch if/elif chain.** The other
  helper-level tests never start a server, so a broken branch stays green.
* **A queued intervention that the simulator does not apply is a no-op that
  looks like a feature.** Covered end to end against the real consumer in
  ``gaworld.economy.finance``.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gaworld.apps import dashboard_server as ds
from gaworld.apps import external_systems_api as api
from gaworld.apps import world_paths
from gaworld.economy import finance


class _TempRepo:
    """Point the dashboard's path constants at a scratch tree."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self._saved = (world_paths.REPO_ROOT, world_paths.DASHBOARD_CONFIG_PATH)

    def __enter__(self):
        world_paths.REPO_ROOT = self.root
        world_paths.DASHBOARD_CONFIG_PATH = os.path.join(self.root, "dashboard_config.json")
        os.makedirs(os.path.join(self.root, "output", "economy"), exist_ok=True)
        return self

    def __exit__(self, *exc):
        world_paths.REPO_ROOT, world_paths.DASHBOARD_CONFIG_PATH = self._saved
        self.tmp.cleanup()
        return False

    def config(self):
        with open(world_paths.DASHBOARD_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)


class OverviewTests(unittest.TestCase):
    def test_overview_carries_config_and_runtime_for_all_three_systems(self):
        with _TempRepo():
            payload = api.overview()
        for section in ("currency", "environment", "services"):
            self.assertIn(section, payload)
            self.assertIn("config", payload[section])
            self.assertIn("runtime", payload[section])
        self.assertIn("economy", payload["currency"]["config"])
        self.assertIn("external_environment", payload["environment"]["config"])

    def test_overview_survives_json_parse(self):
        # The regression this file exists for: `float("inf")` in the tax
        # brackets makes json.dumps emit a bare `Infinity`, which the browser
        # refuses to parse — the backend looks healthy and the panel is blank.
        with _TempRepo():
            body, status = api.handle_get("/api/external-systems/overview")
        self.assertEqual(200, status)
        # `parse_constant` fires only on Infinity/-Infinity/NaN, i.e. exactly
        # the tokens a browser's JSON.parse rejects.
        json.loads(
            json.dumps(body, ensure_ascii=False),
            parse_constant=lambda token: self.fail(f"non-finite JSON token: {token}"),
        )

    def test_unbounded_tax_bracket_is_visible_rather_than_dropped(self):
        with _TempRepo():
            body, _ = api.handle_get("/api/external-systems/overview")
        brackets = body["currency"]["config"]["economy"]["tax"]["brackets"]
        self.assertEqual("Infinity", brackets[-1][0])

    def test_missing_run_artifacts_do_not_raise(self):
        # A fresh clone has no output/ at all; the panel must still render.
        with _TempRepo():
            runtime = api.currency_runtime()
            environment = api.environment_runtime()
        self.assertEqual({}, runtime["macro"])
        self.assertEqual(0, runtime["wealth"]["agents"])
        self.assertFalse(environment["available"])


class ConfigPatchTests(unittest.TestCase):
    def test_world_edits_preserve_the_global_layer_and_other_worlds(self):
        from gaworld import worlds
        from gaworld.accounts.context import WORLD

        with _TempRepo() as repo:
            api.create_government({"id": "shared", "name": "共享政府"})
            api.save_config({"economy": {"macro": {"initial_inflation_rate": 0.04}}})
            original = repo.config()
            active, other = "w00000001", "w00000002"
            for wid in (active, other):
                world_paths.atomic_write_json(worlds.config_path(repo.root, wid), {"city": "", "seed": 12})

            token = WORLD.set({"id": active})
            try:
                api.save_config({"economy": {"macro": {"initial_unemployment_rate": 0.09}}})
                api.create_government({"id": "local", "name": "本地政府", "base": "shared"})
                stored = worlds.read_config(repo.root, active)
                self.assertEqual({"initial_unemployment_rate": 0.09}, stored["economy"]["macro"])
                self.assertEqual(12, stored["seed"])
                self.assertEqual({"local"}, set(stored["public_sector"]["governments"]))
                govs = {item["id"]: item for item in api.public_runtime()["governments"]}
                self.assertFalse(govs["local"]["inherited"])
                self.assertTrue(govs["shared"]["inherited"])
                api.save_config({"public_sector": {"governments": {"shared": {"name": "本地名称"}}}})
                with self.assertRaisesRegex(ValueError, "shared"):
                    api.delete_government({"id": "shared"})
                api.delete_government({"id": "local"})
                stored = worlds.read_config(repo.root, active)
                self.assertEqual({"shared": {"name": "本地名称"}}, stored["public_sector"]["governments"])
                self.assertEqual({"city": "", "seed": 12}, worlds.read_config(repo.root, other))
                self.assertEqual(original, repo.config())
            finally:
                WORLD.reset(token)

    def test_unknown_keys_are_dropped_and_reported(self):
        with _TempRepo():
            patch, dropped = api.sanitize_config_patch(
                {
                    "economy": {"macro": {"initial_inflation_rate": 0.07, "nope": 1}},
                    "agent_ids": [1, 2],
                }
            )
        self.assertEqual({"economy": {"macro": {"initial_inflation_rate": 0.07}}}, patch)
        self.assertIn("economy.macro.nope", dropped)
        self.assertIn("agent_ids", dropped)

    def test_values_are_cast_to_the_shape_already_in_the_config(self):
        with _TempRepo():
            patch, _ = api.sanitize_config_patch(
                {
                    "economy": {
                        "enabled": "false",
                        "macro": {"initial_inflation_rate": "0.09"},
                        "work_days_per_month": "21",
                    }
                }
            )
        economy = patch["economy"]
        self.assertIs(False, economy["enabled"])
        self.assertEqual(0.09, economy["macro"]["initial_inflation_rate"])
        self.assertEqual(21, economy["work_days_per_month"])
        self.assertIsInstance(economy["work_days_per_month"], int)

    def test_uncastable_values_are_dropped_not_written_through(self):
        with _TempRepo():
            patch, dropped = api.sanitize_config_patch(
                {"economy": {"macro": {"initial_inflation_rate": "很高"}}}
            )
        self.assertEqual({}, patch)
        self.assertIn("economy.macro.initial_inflation_rate", dropped)

    def test_infinity_round_trips_through_the_wire_form(self):
        # The panel hands the top bracket back as the string "Infinity"; left
        # as a string it would break the numeric comparison that reads it.
        with _TempRepo():
            patch, _ = api.sanitize_config_patch(
                {"economy": {"tax": {"brackets": [[3000, 0.03, 0], ["Infinity", 0.45, 15160]]}}}
            )
        self.assertEqual(float("inf"), patch["economy"]["tax"]["brackets"][-1][0])

    def test_llm_providers_are_not_editable(self):
        with _TempRepo():
            patch, _ = api.sanitize_config_patch(
                {"llm": {"routing": {"default": "openai_gpt"}, "providers": {"evil": {}}}}
            )
        self.assertEqual({"llm": {"routing": {"default": "openai_gpt"}}}, patch)

    def test_save_writes_a_minimal_nested_patch(self):
        with _TempRepo() as repo:
            result = api.save_config({"economy": {"macro": {"initial_unemployment_rate": 0.11}}})
            saved = repo.config()
        self.assertTrue(result["saved"])
        self.assertEqual({"economy": {"macro": {"initial_unemployment_rate": 0.11}}}, saved)


class InterventionTests(unittest.TestCase):
    def test_empty_intervention_is_rejected(self):
        with _TempRepo():
            with self.assertRaises(ValueError):
                api.queue_intervention({"note": "什么都没改"})

    def test_queued_entry_is_applied_by_the_simulator_at_the_day_boundary(self):
        with _TempRepo() as repo:
            api.queue_intervention(
                {
                    "macro": {"phase": "contraction", "inflation_rate": 0.09},
                    "sector_delta": {"government": 50000},
                    "note": "财政刺激",
                }
            )
            cfg = {"output_dir": os.path.join(repo.root, "output", "economy")}
            runtime = {
                "macro": {"enabled": True, "phase": "expansion", "inflation_rate": 0.025,
                          "unemployment_rate": 0.052, "industry_conditions": {}},
                "sectors": {"firms": 0.0, "government": 0.0, "bank": 0.0},
                "initial_system_total": 1000.0,
            }
            applied = finance._consume_interventions({}, runtime, cfg, day=3)

            self.assertEqual(1, len(applied))
            self.assertEqual("contraction", runtime["macro"]["phase"])
            self.assertEqual(0.09, runtime["macro"]["inflation_rate"])
            self.assertEqual(50000.0, runtime["sectors"]["government"])
            # An injection is deliberate, so the conservation baseline moves
            # with it — otherwise the daily audit reports it as money leaking.
            self.assertEqual(51000.0, runtime["initial_system_total"])
            self.assertEqual(50000.0, runtime["intervention_injected_total"])

            queue = api.interventions()
            self.assertEqual([], queue["pending"])
            self.assertEqual(3, queue["applied"][0]["applied_day"])

    def test_a_scheduled_entry_waits_for_its_day(self):
        with _TempRepo() as repo:
            api.queue_intervention({"macro": {"unemployment_rate": 0.15}, "day": 9})
            cfg = {"output_dir": os.path.join(repo.root, "output", "economy")}
            runtime = {"macro": {"enabled": True}, "sectors": {}, "initial_system_total": 0.0}

            self.assertEqual([], finance._consume_interventions({}, runtime, cfg, day=4))
            self.assertEqual(1, len(api.interventions()["pending"]))

            self.assertEqual(1, len(finance._consume_interventions({}, runtime, cfg, day=9)))
            self.assertEqual(0.15, runtime["macro"]["unemployment_rate"])

    def test_macro_values_are_clamped_to_the_simulator_range(self):
        with _TempRepo() as repo:
            api.queue_intervention({"macro": {"inflation_rate": 99.0, "unemployment_rate": 0.0}})
            cfg = {"output_dir": os.path.join(repo.root, "output", "economy")}
            runtime = {"macro": {"enabled": True}, "sectors": {}, "initial_system_total": 0.0}
            finance._consume_interventions({}, runtime, cfg, day=1)
        self.assertEqual(0.15, runtime["macro"]["inflation_rate"])
        self.assertEqual(0.02, runtime["macro"]["unemployment_rate"])

    def test_cancel_all_clears_the_pending_queue(self):
        with _TempRepo():
            api.queue_intervention({"sector_delta": {"bank": 10.0}})
            api.queue_intervention({"sector_delta": {"bank": 20.0}})
            result = api.cancel_intervention({"all": True})
        self.assertEqual(2, result["removed"])
        self.assertEqual([], result["interventions"]["pending"])


class RoutingTests(unittest.TestCase):
    """Drive the real handler: the if/elif branch is what these cover."""

    def setUp(self):
        self.repo = _TempRepo().__enter__()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), ds.DashboardHandler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.repo.__exit__(None, None, None)

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as res:
            return json.loads(res.read().decode("utf-8")), res.status

    def _post(self, path, payload):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=10) as res:
            return json.loads(res.read().decode("utf-8")), res.status

    def test_overview_is_served(self):
        payload, status = self._get("/api/external-systems/overview")
        self.assertEqual(200, status)
        self.assertIn("currency", payload)
        self.assertEqual({"world_id": "", "can_edit": True}, payload["context"])

    def test_overview_permissions_follow_the_http_guard_and_active_world(self):
        from gaworld import worlds

        world = {"id": "w00000001", "owner_id": 7, "visibility": "private"}
        store = mock.Mock()
        store.get_world.return_value = world
        headers = {"Cookie": f"{ds.accounts_api.SESSION_COOKIE}=test; {ds.WORLD_COOKIE}={world['id']}"}
        base = f"http://127.0.0.1:{self.port}/api/external-systems"
        cases = [("member", True, False), ("admin", False, False), ("admin", True, True)]
        with mock.patch.object(ds.accounts, "enabled_store", return_value=store):
            for role, verified, can_edit in cases:
                store.session_user.return_value = {"id": 7, "role": role, "email_verified": verified}
                request = urllib.request.Request(f"{base}/overview", headers=headers)
                with urllib.request.urlopen(request, timeout=10) as response:
                    context = json.load(response)["context"]
                self.assertEqual({"world_id": world["id"], "can_edit": can_edit}, context)
                body = json.dumps({"config": {"economy": {"enabled": False}}}).encode()
                # A page still pointed at the shared default cannot change this world.
                headers["X-GAWorld-World"] = "" if can_edit else world["id"]
                request = urllib.request.Request(f"{base}/config", data=body, headers=headers)
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(request, timeout=10)
                self.assertEqual(409 if can_edit else 403, caught.exception.code)
                self.assertEqual({}, worlds.read_config(self.repo.root, world["id"]))
                if can_edit:
                    headers["X-GAWorld-World"] = context["world_id"]
                    request = urllib.request.Request(f"{base}/config", data=body, headers=headers)
                    with urllib.request.urlopen(request, timeout=10) as response:
                        self.assertTrue(json.load(response)["saved"])
                    saved = worlds.read_config(self.repo.root, world["id"])
                    self.assertEqual({"economy": {"enabled": False}}, saved)
            self.assertFalse(os.path.exists(world_paths.DASHBOARD_CONFIG_PATH))

    def test_config_post_is_served_and_persists(self):
        payload, status = self._post(
            "/api/external-systems/config",
            {"config": {"external_environment": {"max_events_per_tick": 5}}},
        )
        self.assertEqual(200, status)
        self.assertTrue(payload["saved"])
        self.assertEqual(5, self.repo.config()["external_environment"]["max_events_per_tick"])

    def test_intervention_post_is_served(self):
        payload, _ = self._post(
            "/api/external-systems/interventions", {"sector_delta": {"firms": 100}}
        )
        self.assertIn("queued", payload)
        listed, _ = self._get("/api/external-systems/interventions")
        self.assertEqual(1, len(listed["pending"]))

    def test_public_sector_routes_are_served(self):
        payload, status = self._post(
            "/api/external-systems/public/governments", {"id": "green_city", "name": "绿色政府"}
        )
        self.assertEqual(200, status)
        self.assertEqual("green_city", payload["created"])
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/external-systems/public/switch",
            data=json.dumps({"government": "green_city"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(409, caught.exception.code)

    def test_unknown_subpath_is_a_404_not_a_static_file(self):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/external-systems/nope")
        try:
            urllib.request.urlopen(request, timeout=10)
        except urllib.error.HTTPError as exc:
            self.assertEqual(404, exc.code)
        else:
            self.fail("expected 404")


def _publish_manifest(registered):
    """Pretend a simulator is running and registered these interventions."""
    from gaworld.apps import kernel_api
    from gaworld.kernel import remote

    path = kernel_api._queue_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"active": True, "pid": os.getpid(), "registered": registered, "pending": []}, f)
    return path, remote


class PublicSectorTests(unittest.TestCase):
    """The 公共部门 tab: governments side by side, next-run picker, live switch."""

    def _publish(self, registered):
        return _publish_manifest(registered)

    def test_overview_carries_every_government(self):
        # records_dir is bound to the real repo at import; keep a real run's
        # records out of a test that expects none.
        with _TempRepo() as repo, mock.patch.object(world_paths, "records_dir", return_value=repo.root):
            payload = api.overview()
        runtime = payload["public"]["runtime"]
        ids = [gov["id"] for gov in runtime["governments"]]
        self.assertIn("baseline", ids)
        self.assertIn("welfare", ids)
        self.assertFalse(runtime["enabled"])
        self.assertEqual([], runtime["daily"])
        self.assertFalse(runtime["live"]["running"])
        self.assertIn("public_sector", payload["public"]["config"])
        # `schedule` means a model task elsewhere; the full path carries its own label.
        self.assertEqual("换届安排", payload["labels"]["public_sector.schedule"]["zh"])

    def test_only_the_latest_run_is_reported(self):
        with _TempRepo() as repo, mock.patch.object(world_paths, "records_dir") as records_dir:
            records = os.path.join(repo.root, "output", "records")
            records_dir.return_value = records
            os.makedirs(records)
            with open(os.path.join(records, "public_sector.daily.jsonl"), "w", encoding="utf-8") as f:
                for run, day in (("old", 1), ("old", 2), ("new", 1)):
                    f.write(json.dumps({"run": run, "day": day, "transfers": {"pension_daily": 10.0},
                                        "transfers_total": 10.0, "government_balance": -day}) + "\n")
            with open(os.path.join(records, "public_sector.change.jsonl"), "w", encoding="utf-8") as f:
                for run in ("old", "new"):
                    f.write(json.dumps({"run": run, "day": 0, "name": "x", "source": "config"}) + "\n")
            runtime = api.public_runtime()
        self.assertEqual(1, len(runtime["daily"]))
        self.assertEqual(1, len(runtime["changes"]))
        self.assertEqual({"pension_daily": 10.0}, runtime["transfer_totals"])

    def test_new_run_hides_previous_fiscal_opinion_and_elections_only_in_overview(self):
        with _TempRepo() as repo, mock.patch.object(world_paths, "records_dir", return_value=repo.root):
            tables = {
                "fiscal": "fiscal",
                "metrics": "metrics",
                "commitment": "commitments",
                "opinion": "opinion",
                "election": "elections",
            }
            for table in ["change", *tables]:
                with open(os.path.join(repo.root, f"public_sector.{table}.jsonl"), "w", encoding="utf-8") as f:
                    f.write(json.dumps({"run": "old", "day": 2}) + "\n")
                    if table != "election":
                        f.write(json.dumps({"run": "current", "day": 1}) + "\n")
            runtime = api.public_runtime()
            for key in tables.values():
                expected = [] if key == "elections" else ["current"]
                self.assertEqual(expected, [row["run"] for row in runtime[key]])
                body, status = api.handle_get(f"/api/external-systems/public/{key}")
                self.assertEqual(200, status)
                self.assertEqual("old", body["rows"][0]["run"])

    def test_picking_a_government_for_the_next_run(self):
        with _TempRepo() as repo:
            api.save_config({"public_sector": {"enabled": True, "government": "welfare"}})
            self.assertEqual("welfare", repo.config()["public_sector"]["government"])
            with self.assertRaisesRegex(ValueError, "nope"):
                api.save_config({"public_sector": {"government": "nope"}})

    def test_creating_and_deleting_a_government(self):
        with _TempRepo() as repo:
            api.create_government({"id": "green_city", "name": "绿色政府", "base": "welfare"})
            stored = repo.config()["public_sector"]["governments"]["green_city"]
            self.assertEqual("绿色政府", stored["name"])
            self.assertEqual(80.0, stored["policies"]["unemployment_benefit_daily"])
            # Its policies are now editable through the generic config path.
            api.save_config({"public_sector": {"governments": {"green_city": {"policies": {"pension_daily": 9}}}}})
            self.assertEqual(9.0, repo.config()["public_sector"]["governments"]["green_city"]["policies"]["pension_daily"])
            with self.assertRaises(ValueError):
                api.create_government({"id": "green_city", "name": "again"})
            with self.assertRaises(ValueError):
                api.create_government({"id": "Bad Id", "name": "x"})
            with self.assertRaises(ValueError):
                api.delete_government({"id": "welfare"})
            api.delete_government({"id": "green_city"})
            self.assertNotIn("green_city", repo.config()["public_sector"]["governments"])

    def test_a_government_in_use_cannot_be_deleted(self):
        with _TempRepo():
            api.create_government({"id": "green_city", "name": "绿色政府"})
            api.save_config({"public_sector": {"government": "green_city"}})
            with self.assertRaisesRegex(ValueError, "green_city"):
                api.delete_government({"id": "green_city"})

    def test_switching_needs_a_run_with_the_public_sector_on(self):
        with _TempRepo():
            body, status = api.switch_government({"government": "welfare"})
            self.assertEqual(409, status, body)
            self._publish(["update_config"])
            body, status = api.switch_government({"government": "welfare"})
            self.assertEqual(409, status, body)
            body, status = api.switch_government({"government": "nope"})
            self.assertEqual(400, status, body)

    def test_switching_queues_the_intervention(self):
        with _TempRepo():
            path, remote = self._publish([api.SWITCH_INTERVENTION])
            self.assertTrue(api.public_runtime()["live"]["can_switch"])
            body, status = api.switch_government({"government": "austerity", "note": "选举"})
            self.assertEqual(202, status, body)
            pending = remote.read(path)["pending"]
        self.assertEqual(api.SWITCH_INTERVENTION, pending[0]["name"])
        self.assertEqual({"government": "austerity", "note": "选举"}, pending[0]["kwargs"])


class DecreeAndBroadcastTests(unittest.TestCase):
    """颁布政策 and 广播: the two things a government can do while it governs."""

    def test_promulgating_a_policy_queues_the_intervention(self):
        with _TempRepo():
            path, remote = _publish_manifest([api.DECREE_INTERVENTION])
            self.assertTrue(api.public_runtime()["live"]["can_decree"])
            body, status = api.promulgate_policy(
                {"lever": "min_hourly_wage", "value": 18, "note": "上调最低工资"}
            )
            self.assertEqual(202, status, body)
            pending = remote.read(path)["pending"]
        self.assertEqual(api.DECREE_INTERVENTION, pending[0]["name"])
        self.assertEqual("min_hourly_wage", pending[0]["kwargs"]["lever"])
        self.assertEqual(18.0, pending[0]["kwargs"]["value"])
        self.assertEqual("上调最低工资", pending[0]["kwargs"]["note"])

    def test_a_pair_valued_policy_is_normalized_before_it_is_queued(self):
        with _TempRepo():
            path, remote = _publish_manifest([api.DECREE_INTERVENTION])
            body, status = api.promulgate_policy({"lever": "medical_reimbursement", "value": [0.9, 0.4]})
            self.assertEqual(202, status, body)
            pending = remote.read(path)["pending"]
        self.assertEqual([0.4, 0.9], pending[0]["kwargs"]["value"])

    def test_an_unknown_lever_is_refused(self):
        with _TempRepo():
            _publish_manifest([api.DECREE_INTERVENTION])
            with self.assertRaisesRegex(ValueError, "没有这项政策"):
                api.promulgate_policy({"lever": "raise_the_moon", "value": 1})

    def test_broadcasting_queues_the_intervention(self):
        with _TempRepo():
            path, remote = _publish_manifest([api.BROADCAST_INTERVENTION])
            self.assertTrue(api.public_runtime()["live"]["can_broadcast"])
            body, status = api.broadcast_to_residents({"message": "明日起最低时薪上调到 18 元。"})
            self.assertEqual(202, status, body)
            pending = remote.read(path)["pending"]
        self.assertEqual(api.BROADCAST_INTERVENTION, pending[0]["name"])
        self.assertEqual("明日起最低时薪上调到 18 元。", pending[0]["kwargs"]["message"])

    def test_an_empty_announcement_is_refused(self):
        with _TempRepo():
            _publish_manifest([api.BROADCAST_INTERVENTION])
            with self.assertRaisesRegex(ValueError, "公告内容不能为空"):
                api.broadcast_to_residents({"message": "   "})

    def test_both_need_a_run_with_the_public_sector_on(self):
        with _TempRepo():
            body, status = api.promulgate_policy({"lever": "min_hourly_wage", "value": 18})
            self.assertEqual(409, status, body)
            body, status = api.broadcast_to_residents({"message": "测试"})
            self.assertEqual(409, status, body)

    def test_the_runtime_carries_the_levers_the_decrees_and_the_announcements(self):
        with _TempRepo() as repo, mock.patch.object(world_paths, "records_dir") as records_dir:
            records = os.path.join(repo.root, "output", "records")
            records_dir.return_value = records
            os.makedirs(records)
            with open(os.path.join(records, "public_sector.decree.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"run": "r1", "day": 4, "government": "welfare", "lever": "min_hourly_wage",
                                    "from": 12.0, "to": 18.0, "note": "上调最低工资",
                                    "effect": [{"path": "min_hourly_income", "from": 12.0, "to": 18.0}]}) + "\n")
            with open(os.path.join(records, "public_sector.broadcast.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"run": "r1", "seq": 1, "message": "停水通知。", "delivered": 0,
                                    "audience": 3}) + "\n")
                f.write(json.dumps({"run": "r1", "seq": 1, "message": "停水通知。", "delivered": 3,
                                    "audience": 3}) + "\n")
            runtime = api.public_runtime()
        keys = {lever["key"] for lever in runtime["levers"]}
        self.assertIn("min_hourly_wage", keys)
        self.assertEqual(1, len(runtime["decrees"]))
        # The two rows of one announcement collapse to the newest count.
        self.assertEqual(1, len(runtime["broadcasts"]))
        self.assertEqual(3, runtime["broadcasts"][0]["delivered"])

    def test_a_decree_is_shown_on_the_government_in_office(self):
        with _TempRepo() as repo, mock.patch.object(world_paths, "records_dir") as records_dir:
            records = os.path.join(repo.root, "output", "records")
            records_dir.return_value = records
            os.makedirs(records)
            with open(os.path.join(records, "public_sector.change.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"run": "r1", "day": 0, "government": "welfare", "source": "config"}) + "\n")
            with open(os.path.join(records, "public_sector.decree.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"run": "r1", "day": 4, "government": "welfare", "lever": "min_hourly_wage",
                                    "from": 12.0, "to": 18.0}) + "\n")
            runtime = api.public_runtime()
        government = next(gov for gov in runtime["governments"] if gov["id"] == "welfare")
        self.assertEqual(18.0, government["policies"]["min_hourly_wage"])
        self.assertTrue(government["decreed"])
        self.assertIn("最低时薪 18 元", government["summary"])


class FrontendTests(unittest.TestCase):
    ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    def _read(self, *parts):
        with open(os.path.join(self.ROOT, *parts), "r", encoding="utf-8") as f:
            return f.read()

    def test_headless_render_suite_passes(self):
        import subprocess

        result = subprocess.run(
            [
                "node",
                os.path.join(self.ROOT, "site", "dashboard", "external.test.js"),
            ],
            cwd=self.ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_console_registers_the_external_systems_tab(self):
        html = self._read("site", "console", "index.html")
        source = self._read("site", "console", "console.js")
        self.assertIn('data-tab="external"', html)
        self.assertIn('src: "/site/dashboard/external.html"', source)

    def test_panel_escapes_every_interpolation_it_renders(self):
        # Environment event text is LLM-authored and lands in innerHTML.
        source = self._read("site", "dashboard", "external.js")
        self.assertIn("function esc(text)", source)
        self.assertIn("esc(ev.description)", source)
        self.assertIn("esc(day.summary", source)


if __name__ == "__main__":
    unittest.main()
