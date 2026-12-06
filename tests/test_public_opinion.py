"""居民对现任政府的态度：事实决定方向，模型只解释和上色。

两条轨道（LLM 与确定性）必须在同一个事实上给出一致的**方向**，否则「双轨」
只是名字。确定性轨道完全可复现；LLM 轨道的答案被夹在确定性结论的 ±0.15
以内，所以模型故障时可以无损回落。
"""

from __future__ import annotations

import unittest

from gaworld.public_opinion import model


class FactsTests(unittest.TestCase):
    def test_a_resident_without_the_benefit_gets_the_missed_fact(self):
        agent = {"id": 1, "age": 30, "economy": {"employment_status": "unemployed"}}
        dossier = {"paid": {}, "registered": {}, "grievance": ""}
        facts = model.facts_for(agent, dossier)
        self.assertIn("unemployment_benefit_missed", facts)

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
