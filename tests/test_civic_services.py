"""公共服务实体：学校、医院、诊所与政务窗口。

地点这一半地图已经有了 —— 缺的是服务属性：质量、容量、覆盖，以及政府为
它出的那笔钱。居民走到那儿就真的用上，用得好不好取决于质量。
"""

from __future__ import annotations

import unittest

from gaworld.civic_services import model


class ProfileTests(unittest.TestCase):
    def test_a_school_poi_becomes_a_service(self):
        node = {"id": "n1", "name": "城关小学", "category": "education", "district": "老城"}
        profile = model.profile_for(node, owner="government")
        self.assertEqual("school", profile["kind"])
        self.assertEqual("老城", profile["coverage"])
        self.assertEqual(0.0, profile["quality"])

    def test_a_private_poi_gets_no_government_money(self):
        node = {"id": "n2", "name": "康宁医院", "category": "medical", "district": "新城"}
        profile = model.profile_for(node, owner="private")
        self.assertEqual("hospital", profile["kind"])
        self.assertEqual("private", profile["owner"])

    def test_a_poi_that_is_not_a_service_stays_none(self):
        self.assertIsNone(model.profile_for({"id": "n3", "category": "commerce"}, "government"))


class BudgetTests(unittest.TestCase):
    def test_the_budget_lifts_the_quality_of_the_covered_services(self):
        profiles = {
            "n1": {"id": "n1", "kind": "school", "quality": 0.0, "coverage": "老城"},
            "n2": {"id": "n2", "kind": "hospital", "quality": 0.0, "coverage": "新城"},
        }
        model.allocate(
            profiles,
            {"education_budget_daily": 1000.0, "health_budget_daily": 0.0},
            population={"老城": 100, "新城": 100},
        )
        self.assertGreater(profiles["n1"]["quality"], 0.0)
        self.assertEqual(0.0, profiles["n2"]["quality"])

    def test_a_private_service_is_not_lifted_by_the_budget(self):
        profiles = {
            "n1": {"id": "n1", "kind": "school", "quality": 0.0, "coverage": "老城", "owner": "private"},
        }
        model.allocate(profiles, {"education_budget_daily": 1000.0}, population={"老城": 100})
        self.assertEqual(0.0, profiles["n1"]["quality"])

    def test_the_quality_never_passes_one(self):
        profiles = {
            "n1": {"id": "n1", "kind": "school", "quality": 0.0, "coverage": "老城"},
        }
        model.allocate(profiles, {"education_budget_daily": 10_000_000.0}, population={"老城": 1})
        self.assertLessEqual(profiles["n1"]["quality"], 1.0)

    def test_a_district_with_nobody_in_it_gets_nothing(self):
        profiles = {
            "n1": {"id": "n1", "kind": "school", "quality": 0.0, "coverage": "空城"},
        }
        model.allocate(profiles, {"education_budget_daily": 1000.0}, population={"空城": 0})
        self.assertEqual(0.0, profiles["n1"]["quality"])


class DeliveryTests(unittest.TestCase):
    def test_a_resident_at_a_good_school_gets_the_service(self):
        profile = {"id": "n1", "kind": "school", "quality": 0.8, "coverage": "老城"}
        outcome = model.deliver(profile, agent={"age": 9, "job": "学生"}, travel_minutes=10)
        self.assertTrue(outcome["served"])
        self.assertEqual(1.0, outcome["effect"])
        self.assertEqual("", outcome["grievance"])

    def test_a_resident_at_a_bad_school_gets_less_and_a_grievance(self):
        profile = {"id": "n1", "kind": "school", "quality": 0.2, "coverage": "老城"}
        outcome = model.deliver(profile, agent={"age": 9, "job": "学生"}, travel_minutes=10)
        self.assertTrue(outcome["served"])
        self.assertLess(outcome["effect"], 1.0)
        self.assertTrue(outcome["grievance"])

    def test_a_long_commute_cancels_the_benefit(self):
        profile = {"id": "n1", "kind": "school", "quality": 0.9, "coverage": "老城"}
        outcome = model.deliver(profile, agent={"age": 9, "job": "学生"}, travel_minutes=180)
        self.assertLessEqual(outcome["effect"], 0.0)

    def test_a_good_service_with_a_short_commute_is_worth_the_trip(self):
        profile = {"id": "n1", "kind": "school", "quality": 0.9, "coverage": "老城"}
        near = model.deliver(profile, agent={"age": 9, "job": "学生"}, travel_minutes=5)
        far = model.deliver(profile, agent={"age": 9, "job": "学生"}, travel_minutes=80)
        self.assertGreater(near["effect"], far["effect"])


class OutcomeTests(unittest.TestCase):
    def test_a_good_school_moves_the_skills_faster(self):
        self.assertGreater(model.learning_gain(0.1, effect=1.0), model.learning_gain(0.1, effect=0.2))

    def test_a_good_clinic_heals_faster(self):
        self.assertGreater(model.recovery_factor(1.0), model.recovery_factor(0.3))


class PluginServiceTests(unittest.TestCase):
    """插件：装配服务档案、每天分预算、到达时结算。"""

    def setUp(self):
        import os
        import tempfile

        from gaworld.civic_services.plugin import CivicServicesPlugin
        from gaworld.kernel import build_kernel

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        config = {
            "stateful": False,
            "random_seed": 3,
            "memory_dir": os.path.join(root, "memory"),
            "log_dir": os.path.join(root, "logs"),
            "records": {"output_dir": os.path.join(root, "records")},
            "public_sector": {
                "enabled": True,
                "government": "baseline",
                "modules": {"services": True},
                "options": {},
                "civic_services": {
                    "education_budget_daily": 1000.0,
                    "health_budget_daily": 0.0,
                    "security_budget_daily": 0.0,
                },
            },
        }
        self.ctx = build_kernel(config, load_entry_points=False)
        CivicServicesPlugin().setup(self.ctx)
        self.city_map = {
            "nodes": {
                "n1": {"id": "n1", "name": "城关小学", "category": "education", "district": "老城"},
                "n2": {"id": "n2", "name": "老城商店", "category": "commerce", "district": "老城"},
            },
        }
        self.agent = {
            "id": 1,
            "name": "A1",
            "age": 9,
            "job": "学生",
            "personality": "安静",
            "values": "好学",
            "daily_life": "上学",
            "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5, "risk_preference": 0.5},
            "district": "老城",
        }
        self.ctx.set_agents([self.agent])

    def _records(self, table):
        import json
        import os

        path = os.path.join(self.tmp.name, "records", f"{table}.jsonl")
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def _start(self):
        self.ctx.bus.emit(
            "on_simulation_start",
            config=self.ctx.config,
            agents=[self.agent],
            city_map=self.city_map,
            extension_state={},
            day=1,
        )

    def test_the_service_profiles_are_built_from_the_map(self):
        self._start()
        state = self.ctx.plugin_state("civic_services")
        self.assertIn("n1", state["profiles"])
        self.assertNotIn("n2", state["profiles"])

    def test_the_daily_budget_lifts_the_quality(self):
        self._start()
        self.ctx.clock.day = 1
        self.ctx.bus.emit(
            "on_day_start",
            config=self.ctx.config,
            day=1,
            agents=[self.agent],
            city_map=self.city_map,
            extension_state={},
        )
        profile = self.ctx.plugin_state("civic_services")["profiles"]["n1"]
        self.assertGreater(profile["quality"], 0.0)

    def test_arriving_at_a_service_settles_it(self):
        self._start()
        self.ctx.clock.day = 1
        self.ctx.bus.emit(
            "on_day_start",
            config=self.ctx.config,
            day=1,
            agents=[self.agent],
            city_map=self.city_map,
            extension_state={},
        )
        self.ctx.bus.emit(
            "agent.moved",
            agent=self.agent,
            activity="上学",
            movement={"resolved_location": "城关小学", "just_arrived": True, "travel": {"minutes": 10}},
            city_map=self.city_map,
            day=1,
            time_str="08:00",
        )
        record = self.agent["ext"]["civic_services"]
        self.assertEqual(1, record["services"])
        self.assertGreater(record["last_effect"], 0.0)

    def test_the_day_is_recorded(self):
        self._start()
        self.ctx.clock.day = 1
        self.ctx.bus.emit(
            "on_day_end",
            config=self.ctx.config,
            day=1,
            agents=[self.agent],
            city_map=self.city_map,
            extension_state={},
        )
        rows = self._records("public_sector.service")
        self.assertTrue(rows)
        self.assertTrue(rows[-1]["services"])


if __name__ == "__main__":
    unittest.main()
