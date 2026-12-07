"""选举：谁执政由居民决定。

候选人是政府档案；投票私投后公开；态度决定方向，模型给出理由。
"""

from __future__ import annotations

import unittest
from copy import deepcopy

from gaworld.elections import model
from gaworld.settings.public_sector import public_sector_settings


def _governments():
    return deepcopy(public_sector_settings()["public_sector"]["governments"])


def _config():
    return {"public_sector": {"governments": _governments()}}


class CandidateTests(unittest.TestCase):
    def test_the_incumbent_stands_against_the_rest(self):
        candidates = model.candidates(_config(), "welfare")
        self.assertEqual("welfare", candidates[0])
        self.assertIn("minimal", candidates)
        self.assertEqual(len(candidates), len(set(candidates)))

    def test_the_order_is_stable(self):
        first = model.candidates(_config(), "welfare")
        second = model.candidates(_config(), "welfare")
        self.assertEqual(first, second)

    def test_an_unknown_incumbent_still_gives_a_race(self):
        candidates = model.candidates(_config(), "nobody")
        self.assertNotIn("nobody", candidates)
        self.assertIn("welfare", candidates)

    def test_the_names_are_the_ones_the_residents_know(self):
        names = model.names_of(_config(), ["welfare", "minimal"])
        self.assertEqual("福利型政府", names["welfare"])
        self.assertEqual("小政府", names["minimal"])


class WeightTests(unittest.TestCase):
    def test_under_eighteens_do_not_vote(self):
        self.assertEqual(0.0, model.weight_for({"age": 12}))

    def test_the_rest_do_vote(self):
        self.assertGreater(model.weight_for({"age": 40}), 0.0)

    def test_a_resident_with_no_opinion_still_has_a_weight(self):
        # The weight is how much a vote counts, not which way it goes.
        self.assertGreater(model.weight_for({"age": 40}), 0.0)

    def test_the_weight_is_bounded(self):
        for age in (18, 25, 40, 70):
            with self.subTest(age=age):
                weight = model.weight_for({"age": age, "economy": {"daily_income": 9999.0}})
                self.assertGreaterEqual(weight, 0.0)
                self.assertLessEqual(weight, 1.0)


class BallotTests(unittest.TestCase):
    def test_a_resident_above_the_line_backs_the_incumbent(self):
        choice, strength = model.deterministic_ballot(0.7, ["welfare", "minimal"], "welfare")
        self.assertEqual("welfare", choice)
        self.assertEqual(70, strength)

    def test_a_resident_below_the_line_backs_the_challenger(self):
        choice, strength = model.deterministic_ballot(0.3, ["welfare", "minimal"], "welfare")
        self.assertEqual("minimal", choice)
        self.assertEqual(70, strength)

    def test_an_indifferent_resident_backs_the_incumbent(self):
        # The incumbency advantage is real: doubt goes to the government in
        # office, not to a challenger nobody has heard of.
        choice, _ = model.deterministic_ballot(0.5, ["welfare", "minimal"], "welfare")
        self.assertEqual("welfare", choice)

    def test_a_resident_in_need_backs_whoever_pays_the_most(self):
        choice, _ = model.deterministic_ballot(
            0.3,
            ["welfare", "minimal", "austerity"],
            "welfare",
            {"minimal": 80.0, "austerity": 20.0},
        )
        self.assertEqual("minimal", choice)

    def test_a_promises_become_commitments(self):
        from gaworld.public_sector import commitments as ps_commitments

        candidate = {
            "promises": [
                {"lever": "pension_daily", "floor": 120.0, "eligible": "age>=60", "note": "不削减养老金"},
            ]
        }
        rows = model.promises_to_commitments(candidate, 30)
        self.assertEqual(1, len(rows))
        self.assertEqual("pension_daily", rows[0]["lever"])
        self.assertEqual(30, rows[0]["since"])
        ps_commitments.validate(rows)

    def test_a_candidate_without_promises_makes_none(self):
        self.assertEqual([], model.promises_to_commitments({}, 30))


class ElectionRunTests(unittest.TestCase):
    """一次真实的选举：私投、计票、换人。"""

    def setUp(self):
        import os
        import tempfile

        from gaworld.economy.plugin import EconomyPlugin
        from gaworld.elections.plugin import ElectionsPlugin
        from gaworld.kernel import build_kernel
        from gaworld.public_opinion.plugin import PublicOpinionPlugin
        from gaworld.public_sector.plugin import PublicSectorPlugin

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
                "announce": True,
                "schedule": [],
                "modules": {"opinion": True, "elections": True},
                "options": {"opinion_source": "deterministic", "elections_mode": "event"},
                "governments": _governments(),
            },
        }
        governments = _governments()
        # The welfare ministry does not register anybody, so these two never
        # get their benefit and are unhappy with the government in office.
        governments["welfare"]["offices"] = {"welfare": 0.0}
        config["public_sector"]["governments"] = governments
        self.ctx = build_kernel(config, load_entry_points=False)
        EconomyPlugin().setup(self.ctx)
        PublicSectorPlugin().setup(self.ctx)
        PublicOpinionPlugin().setup(self.ctx)
        ElectionsPlugin().setup(self.ctx)
        self.agents = [
            {
                "id": 1,
                "name": "A1",
                "age": 40,
                "job": "工人",
                "personality": "务实",
                "values": "稳定",
                "daily_life": "规律",
                "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5, "risk_preference": 0.5},
                "employment": "unemployed",
            },
            {
                "id": 2,
                "name": "A2",
                "age": 30,
                "job": "工人",
                "personality": "务实",
                "values": "稳定",
                "daily_life": "规律",
                "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5, "risk_preference": 0.5},
                "employment": "unemployed",
            },
        ]
        self.ctx.set_agents(self.agents)
        self.ext = {}
        self.ctx.bus.emit(
            "on_simulation_start",
            config=self.ctx.config,
            agents=self.agents,
            extension_state=self.ext,
        )
        # A settlement and a day of opinions, so the residents have a view.
        self.ctx.clock.day = 1
        self.ctx.bus.emit(
            "on_day_end",
            config=self.ctx.config,
            day=1,
            agents=self.agents,
            extension_state=self.ext,
        )
        self.ctx.clock.day = 2
        for agent in self.agents:
            self.ctx.bus.collect("perception.compose", agent=agent, day=2, time_str="08:00")

    def _records(self, table):
        import json
        import os

        path = os.path.join(self.tmp.name, "records", f"{table}.jsonl")
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_an_election_is_recorded(self):
        self.ctx.clock.day = 3
        result = self.ctx.controller.intervene("public_sector.hold_election", self.ctx, note="提前换届")
        self.assertTrue(result)
        rows = self._records("public_sector.election")
        self.assertTrue(rows)
        self.assertIn("welfare", rows[-1]["candidates"])
        self.assertEqual(2, rows[-1]["cast"])

    def test_the_residents_decide_who_governs(self):
        self.ctx.clock.day = 3
        self.ctx.controller.intervene("public_sector.hold_election", self.ctx, note="")
        rows = self._records("public_sector.election")
        winner = rows[-1]["winner"]
        self.assertIsNotNone(winner)
        # The residents are unhappy with the government in office, so they
        # back a challenger.
        self.assertNotEqual("welfare", winner)
        changes = self._records("public_sector.change")
        self.assertTrue(any(row.get("source") == "election" for row in changes))
        self.assertEqual(winner, changes[-1]["government"])

    def test_the_winner_takes_office(self):
        self.ctx.clock.day = 3
        self.ctx.controller.intervene("public_sector.hold_election", self.ctx, note="")
        rows = self._records("public_sector.election")
        winner = rows[-1]["winner"]
        state = self.ctx.plugin_state("public_sector")
        self.assertEqual(winner, state["government"])

    def test_the_winner_s_promises_become_commitments(self):
        self.ctx.clock.day = 3
        self.ctx.controller.intervene("public_sector.hold_election", ctx=self.ctx, note="")
        rows = self._records("public_sector.election")
        winner = rows[-1]["winner"]
        from gaworld.public_sector import policy

        promises = policy.governments(self.ctx.config).get(winner, {}).get("promises") or []
        if not promises:
            self.skipTest("the winning government made no promises")
        state = self.ctx.plugin_state("public_sector")
        self.assertTrue(state.get("commitments"))

    def test_the_ballot_is_private_before_it_is_public(self):
        self.ctx.clock.day = 3
        self.ctx.controller.intervene("public_sector.hold_election", self.ctx, note="")
        rows = self._records("public_sector.election")
        self.assertIn("counts", rows[-1])
        self.assertIn("weighted", rows[-1])


if __name__ == "__main__":
    unittest.main()
