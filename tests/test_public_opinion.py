"""居民对现任政府的态度：事实决定方向，模型只解释和上色。

两条轨道（LLM 与确定性）必须在同一个事实上给出一致的**方向**，否则「双轨」
只是名字。确定性轨道完全可复现；LLM 轨道的答案被夹在确定性结论的 ±0.15
以内，所以模型故障时可以无损回落。
"""

from __future__ import annotations

import unittest

from gaworld.public_opinion import model


class FactsTests(unittest.TestCase):
    def test_a_resident_on_the_roll_without_the_money_gets_the_missed_fact(self):
        agent = {"id": 1, "age": 30, "economy": {"employment_status": "unemployed"}}
        dossier = {
            "paid": {},
            "registered": {"unemployment_benefit_daily": True},
            "grievance": "",
        }
        facts = model.facts_for(agent, dossier)
        self.assertIn("unemployment_benefit_missed", facts)

    def test_before_the_first_settlement_nobody_is_being_failed(self):
        # Nobody is on the roll yet, so there is nothing to have missed.
        agent = {"id": 1, "age": 30, "economy": {"employment_status": "unemployed"}}
        dossier = {"paid": {}, "registered": {}, "grievance": ""}
        facts = model.facts_for(agent, dossier)
        self.assertNotIn("unemployment_benefit_missed", facts)
        self.assertNotIn("not_registered", facts)

    def test_a_resident_on_the_roll_and_paid_is_a_paid_fact(self):
        agent = {"id": 1, "age": 30, "economy": {"employment_status": "unemployed"}}
        dossier = {
            "paid": {"unemployment_benefit_daily": 80.0},
            "registered": {"unemployment_benefit_daily": True},
            "grievance": "",
        }
        facts = model.facts_for(agent, dossier)
        self.assertIn("unemployment_benefit_paid", facts)
        self.assertNotIn("unemployment_benefit_missed", facts)

    def test_somebody_left_off_the_roll_carries_that_fact(self):
        agent = {"id": 1, "age": 30, "economy": {}}
        dossier = {"paid": {}, "registered": {"pension_daily": False}, "grievance": ""}
        self.assertIn("not_registered", model.facts_for(agent, dossier))

    def test_a_resident_on_the_roll_is_not_complaining_about_it(self):
        agent = {"id": 1, "age": 30, "economy": {}}
        dossier = {"paid": {}, "registered": {"pension_daily": True}, "grievance": ""}
        self.assertNotIn("not_registered", model.facts_for(agent, dossier))

    def test_a_bad_month_carries_the_disaster_fact(self):
        agent = {"id": 1, "age": 30, "economy": {}, "state": {"econ_security": 0.2}}
        dossier = {"paid": {}, "registered": {}, "grievance": ""}
        self.assertIn("disaster_loss", model.facts_for(agent, dossier))

    def test_an_unmet_service_carries_the_grievance_fact(self):
        agent = {"id": 1, "age": 30, "economy": {}}
        dossier = {"paid": {}, "registered": {}, "grievance": "学校服务质量太差了"}
        self.assertIn("service_unmet", model.facts_for(agent, dossier))


class DeterministicTests(unittest.TestCase):
    def test_the_direction_comes_from_the_facts(self):
        self.assertGreater(
            model.deterministic_update(0.5, ["unemployment_benefit_paid"]),
            model.deterministic_update(0.5, ["unemployment_benefit_missed"]),
        )

    def test_the_same_facts_give_the_same_answer_every_time(self):
        first = model.deterministic_update(0.5, ["pension_paid"])
        second = model.deterministic_update(0.5, ["pension_paid"])
        self.assertEqual(first, second)

    def test_the_attitude_forgets_towards_neutral(self):
        self.assertLess(model.deterministic_update(0.9, []), 0.9)
        self.assertGreater(model.deterministic_update(0.1, []), 0.1)

    def test_the_support_stays_in_range(self):
        self.assertEqual(1.0, model.deterministic_update(1.0, ["unemployment_benefit_paid"] * 20))
        self.assertEqual(0.0, model.deterministic_update(0.0, ["disaster_loss"] * 20))

    def test_an_unknown_fact_changes_nothing(self):
        self.assertAlmostEqual(
            model.deterministic_update(0.5, []),
            model.deterministic_update(0.5, ["something_new"]),
            places=6,
        )


class ParseTests(unittest.TestCase):
    def test_a_labelled_score_is_read(self):
        # The baseline is what the facts already imply; the model may colour
        # it, but not overturn it.
        value, say = model.parse_support("我对市政府有点支持，支持度：80。", baseline=0.7)
        self.assertAlmostEqual(0.8, value, places=3)
        self.assertTrue(say)

    def test_prose_around_the_score_is_tolerated(self):
        value, _ = model.parse_support("我觉得还行吧， 支持度 65", baseline=0.5)
        self.assertAlmostEqual(0.65, value, places=3)

    def test_the_model_cannot_overturn_the_verdict(self):
        # A baseline of 0.5 leaves the model a band of 0.35 to 0.65.
        value, _ = model.parse_support("支持度：95", baseline=0.5)
        self.assertAlmostEqual(0.5 + model.SWING, value, places=3)

    def test_the_model_cannot_move_the_verdict_far_from_the_facts(self):
        value, _ = model.parse_support("支持度：0", baseline=0.5)
        self.assertAlmostEqual(0.5 - model.SWING, value, places=3)

    def test_a_very_enthusiastic_model_is_clamped_too(self):
        value, _ = model.parse_support("支持度：100", baseline=0.5)
        self.assertAlmostEqual(0.5 + model.SWING, value, places=3)

    def test_an_unreadable_answer_falls_back_to_the_baseline(self):
        value, say = model.parse_support("", baseline=0.42)
        self.assertAlmostEqual(0.42, value, places=3)
        self.assertEqual("", say)

    def test_an_answer_without_a_number_falls_back_to_the_baseline(self):
        value, say = model.parse_support("我不好说", baseline=0.42)
        self.assertAlmostEqual(0.42, value, places=3)
        self.assertTrue(say)


class PluginOpinionTests(unittest.TestCase):
    """插件：每天一次的态度刷新，以及它落下的记录与记忆。

    第一天先结算一次：居民先被登记进花名册、领到第一次补贴，态度才有事实
    可依 —— 正是现实里的顺序。
    """

    #: Which track the plugin is asked to use.
    source = "deterministic"

    def setUp(self):
        import os
        import tempfile
        from copy import deepcopy

        from gaworld.economy.plugin import EconomyPlugin
        from gaworld.kernel import build_kernel
        from gaworld.public_opinion.plugin import PublicOpinionPlugin
        from gaworld.public_sector.plugin import PublicSectorPlugin
        from gaworld.settings.public_sector import public_sector_settings

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        config = {
            "stateful": False,
            "random_seed": 3,
            "memory_dir": os.path.join(root, "memory"),
            "log_dir": os.path.join(root, "logs"),
            "records": {"output_dir": os.path.join(root, "records")},
            "economy": {
                "enabled": True,
                "output_dir": os.path.join(root, "economy"),
                "shocks": {"enabled": False},
            },
            "public_sector": {
                "enabled": True,
                "government": "welfare",
                # The default: the brief runs, so the opinion update has to
                # cope with the brief reading the same records.
                "announce": True,
                "schedule": [],
                "modules": {"opinion": True},
                "options": {"opinion_source": self.source},
                "governments": deepcopy(public_sector_settings()["public_sector"]["governments"]),
            },
        }
        self.ctx = build_kernel(config, load_entry_points=False)
        EconomyPlugin().setup(self.ctx)
        PublicSectorPlugin().setup(self.ctx)
        PublicOpinionPlugin().setup(self.ctx)
        self.agents = [
            {
                "id": 1, "name": "A1", "age": 40, "job": "工人", "personality": "务实",
                "values": "稳定", "daily_life": "规律",
                "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5,
                          "risk_preference": 0.5},
                "employment": "unemployed",
            },
        ]
        self.ctx.set_agents(self.agents)
        self.ext = {}
        self.ctx.bus.emit(
            "on_simulation_start",
            config=self.ctx.config, agents=self.agents, extension_state=self.ext,
        )
        # The first settlement: the roll is drawn and the benefit is paid.
        self._settle(1)

    def _records(self, table):
        import json
        import os

        path = os.path.join(self.tmp.name, "records", f"{table}.jsonl")
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def _perceive(self, day=2, time_str="08:00"):
        self.ctx.clock.day = day
        for agent in self.agents:
            self.ctx.bus.collect("perception.compose", agent=agent, day=day, time_str=time_str)

    def _settle(self, day=1):
        """Run the day's settlement: the government pays what it owes."""
        self.ctx.clock.day = day
        self.ctx.bus.emit(
            "on_day_end",
            config=self.ctx.config,
            day=day,
            agents=self.agents,
            extension_state=self.ext,
        )

    def _day_end(self, day=1):
        self._settle(day)

    def test_the_brief_does_not_consume_the_payment_record(self):
        # The brief runs before the opinion update on the same event, and the
        # opinion needs the payment record the brief also reads. If the brief
        # consumed it, every resident would look like they had missed out.
        agent = self.agents[0]
        self._perceive(2)
        record = agent["ext"]["public_opinion"]
        self.assertIn("unemployment_benefit_paid", record["facts"])
        self.assertNotIn("unemployment_benefit_missed", record["facts"])

    def test_the_attitude_is_updated_once_a_day(self):
        agent = self.agents[0]
        self._perceive(2, "08:00")
        first = agent["ext"]["public_opinion"]["support"]
        self._perceive(2, "09:00")
        self.assertEqual(first, agent["ext"]["public_opinion"]["support"])

    def test_a_paid_benefit_lifts_the_support(self):
        agent = self.agents[0]
        self._perceive(2)
        record = agent["ext"]["public_opinion"]
        self.assertIn("unemployment_benefit_paid", record["facts"])
        self.assertGreater(record["support"], 0.5)

    def test_a_resident_left_off_the_roll_is_unhappy_about_it(self):
        agent = self.agents[0]
        # The welfare ministry's roll does not include this resident.
        self.ctx.config["public_sector"]["governments"]["welfare"]["offices"] = {"welfare": 0.0}
        self.ctx.controller.intervene(
            "public_sector.set_government", self.ctx, government="welfare"
        )
        self._settle(2)
        self._perceive(3)
        record = agent["ext"]["public_opinion"]
        self.assertIn("not_registered", record["facts"])
        self.assertLess(record["support"], 0.5)

    def test_a_cut_benefit_is_felt_by_the_resident(self):
        agent = self.agents[0]
        self._perceive(2)
        self.assertIn("unemployment_benefit_paid", agent["ext"]["public_opinion"]["facts"])
        # The new government does not pay it any more.
        self.ctx.controller.intervene(
            "public_sector.set_government", self.ctx, government="minimal"
        )
        self._settle(2)
        self._perceive(3)
        record = agent["ext"]["public_opinion"]
        self.assertIn("benefit_cut", record["facts"])
        self.assertLess(record["support"], 0.5)

    def test_the_day_is_aggregated_into_a_record(self):
        self._perceive(2)
        self._settle(2)
        rows = self._records("public_sector.opinion")
        self.assertTrue(rows)
        self.assertEqual(1, rows[-1]["residents"])
        self.assertIn("mean_support", rows[-1])
        self.assertIn("histogram", rows[-1])

    def test_a_moved_attitude_leaves_a_memory(self):
        agent = self.agents[0]
        self._perceive(2)
        memory = agent.get("memory") or []
        self.assertTrue(any("市政府" in line for line in memory))

    def test_the_fast_forward_pipeline_reaches_residents(self):
        agent = self.agents[0]
        self.ctx.clock.day = 2
        self.ctx.bus.collect(
            "fast_forward.perception.sections", agent=agent, day=2, time_str="fast_forward"
        )
        self.assertIn("support", agent["ext"]["public_opinion"])
        self.assertGreater(agent["ext"]["public_opinion"]["support"], 0.5)

    def test_a_change_of_government_resets_the_support_but_not_the_trust(self):
        agent = self.agents[0]
        # Ten days of the same story, so the trust visibly drifts away from
        # neutral.
        for day in range(2, 12):
            self._perceive(day)
        before = agent["ext"]["public_opinion"]
        trust = before["trust"]
        self.assertNotAlmostEqual(model.NEUTRAL, trust, places=2)
        # A new government: nobody has an opinion about it yet, but the
        # habit of distrusting the institution survives.
        self.ctx.controller.intervene(
            "public_sector.set_government", self.ctx, government="minimal"
        )
        self._perceive(12)
        after = agent["ext"]["public_opinion"]
        # The support is judged from neutral again ...
        self.assertAlmostEqual(
            model.deterministic_update(model.NEUTRAL, after["facts"]),
            after["support"],
            places=3,
        )
        # ... and the trust is carried over, not restarted.
        self.assertAlmostEqual(trust, after["trust"], delta=0.01)
        self.assertNotAlmostEqual(model.NEUTRAL, after["trust"], places=2)


class ModelOutageTests(PluginOpinionTests):
    """模型挂了、或者模型太热情：结论都不能被掀翻。"""

    source = "llm"

    def test_a_model_outage_costs_the_words_not_the_verdict(self):
        self.ctx.llm = lambda *a, **k: ""
        agent = self.agents[0]
        self._perceive(2)
        record = agent["ext"]["public_opinion"]
        baseline = model.deterministic_update(model.NEUTRAL, record["facts"])
        self.assertAlmostEqual(baseline, record["support"], places=3)
        self.assertEqual("", record.get("reason", ""))

    def test_a_raising_model_cannot_overturn_the_facts(self):
        self.ctx.llm = lambda *a, **k: "看法：很好。支持度：100"
        agent = self.agents[0]
        self._perceive(2)
        record = agent["ext"]["public_opinion"]
        baseline = model.deterministic_update(model.NEUTRAL, record["facts"])
        # The model may colour the verdict, not overturn it.
        self.assertLessEqual(record["support"], baseline + model.SWING)
        self.assertLess(record["support"], 1.0)

    def test_a_model_that_raises_the_voice_is_heard(self):
        self.ctx.llm = lambda *a, **k: "看法：日子好过些了。支持度：60"
        agent = self.agents[0]
        self._perceive(2)
        record = agent["ext"]["public_opinion"]
        self.assertIn("日子好过", record.get("reason", ""))

    def test_a_raising_model_raises_the_verdict_a_little(self):
        self.ctx.llm = lambda *a, **k: "看法：还行。支持度：80"
        agent = self.agents[0]
        self._perceive(2)
        record = agent["ext"]["public_opinion"]
        # Above the deterministic conclusion, but only within the swing.
        baseline = model.deterministic_update(model.NEUTRAL, record["facts"])
        self.assertGreater(record["support"], baseline)
        self.assertLessEqual(record["support"], baseline + model.SWING)

    def test_an_exploding_model_is_survivable(self):
        def boom(*a, **k):
            raise RuntimeError("the provider is down")

        self.ctx.llm = boom
        agent = self.agents[0]
        self._perceive(2)
        record = agent["ext"]["public_opinion"]
        baseline = model.deterministic_update(model.NEUTRAL, record["facts"])
        self.assertAlmostEqual(baseline, record["support"], places=3)


class AggregateTests(unittest.TestCase):
    def _agents(self):
        return [
            {"id": 1, "age": 25, "economy": {"daily_income": 100.0}},
            {"id": 2, "age": 40, "economy": {"daily_income": 400.0}},
            {"id": 3, "age": 70, "economy": {"daily_income": 900.0}},
        ]

    def test_the_day_is_summarised(self):
        records = {
            1: {"support": 0.8, "trust": 0.6, "grievance": ""},
            2: {"support": 0.4, "trust": 0.5, "grievance": "失业没救济"},
            3: {"support": 0.2, "trust": 0.3, "grievance": ""},
        }
        row = model.aggregate(self._agents(), lambda agent: records.get(agent["id"]))
        self.assertEqual(3, row["residents"])
        self.assertAlmostEqual(0.4667, row["mean_support"], places=3)
        self.assertAlmostEqual(0.4667, row["mean_trust"], places=3)
        self.assertEqual(5, len(row["histogram"]))
        self.assertIn("old", row["by_age"])
        self.assertIn("working", row["by_age"])
        self.assertIn("middle", row["by_income"])

    def test_a_resident_with_no_attitude_is_left_out(self):
        row = model.aggregate(self._agents(), lambda agent: None)
        self.assertEqual(0, row["residents"])
        self.assertAlmostEqual(model.NEUTRAL, row["mean_support"], places=3)

    def test_the_top_grievances_are_reported(self):
        records = {
            1: {"support": 0.5, "trust": 0.5, "grievance": "学校太差"},
            2: {"support": 0.5, "trust": 0.5, "grievance": "失业没救济"},
        }
        row = model.aggregate(self._agents(), lambda agent: records.get(agent["id"]))
        self.assertEqual(["学校太差", "失业没救济"], row["top_grievances"])


if __name__ == "__main__":
    unittest.main()
