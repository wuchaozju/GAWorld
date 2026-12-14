"""Tests for 政策仿真与优化 (gaworld.research.policy_sim + gaworld.apps.policy_sim_api).

What we defend:

* residents' answers are clamped onto the fixed scales, and an unreadable
  answer is counted as invalid rather than as a neutral vote;
* aggregation is by code: rates, means, the composite score, the per-group
  breakdown and the widest gap between groups;
* every version is simulated on the same seeded sample of residents;
* only residents with valid responses to all versions count in a comparison.
  A recommendation requires enough matched residents and respects the configured cap;
* the HTTP routes behind ``/api/research/policy`` run a job, store the run,
  export Markdown and delete it, through ``research_api``.

No LLM is reached and no city bundle is read.
"""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from gaworld.apps import policy_sim_api, research_api
from gaworld.research import policy_sim as ps

PEOPLE = [
    {"id": i, "name": f"居民{i}", "age": age, "gender": g, "hukou": h, "job": "职员"}
    for i, (age, g, h) in enumerate(
        [
            (25, "男", "本地"),
            (30, "女", "外地"),
            (45, "男", "本地"),
            (50, "女", "外地"),
            (70, "男", "本地"),
            (68, "女", "本地"),
            (12, "女", "本地"),
            (38, "男", "外地"),
        ],
        start=1,
    )
]


def persona(city: str, agent_id: int) -> dict:
    person = next(p for p in PEOPLE if p["id"] == agent_id)
    return {
        "agent_id": agent_id,
        "name": person["name"],
        "age": person["age"],
        "gender": person["gender"],
        "job": person["job"],
        "profile_md": "",
    }


def scripted_react(prompt: str) -> str:
    """Old people dislike the fine; everybody likes the revision."""
    if "修订" in prompt:
        return json.dumps(
            {
                "support": 2,
                "wellbeing": 3,
                "finance": 1,
                "compliance": 90,
                "behavior": "照做",
                "concern": "无",
                "suggestion": "保持",
            }
        )
    old = any(f"{age}岁" in prompt for age in (70, 68))
    if old:
        return json.dumps(
            {
                "support": -2,
                "wellbeing": -4,
                "finance": -3,
                "compliance": 30,
                "behavior": "不分",
                "concern": "罚款太重",
                "suggestion": "老人免罚",
            }
        )
    return json.dumps(
        {
            "support": 1,
            "wellbeing": 1,
            "finance": 0,
            "compliance": 80,
            "behavior": "分类",
            "concern": "麻烦",
            "suggestion": "多设桶",
        }
    )


def scripted_optimise(revised: str = "修订：老人免罚，多设分类桶"):
    def call(prompt: str) -> str:
        return json.dumps(
            {
                "assessment": "多数人支持，但老人受损。",
                "effects": ["中青年愿意分类"],
                "risks": ["老人负担重"],
                "comparison": "",
                "modifications": [
                    {"change": "老人免罚", "reason": "老年组生活 -4", "addresses": "老人"},
                    "多设桶",
                ],
                "revised_policy": revised,
                "expected": "老人支持度上升",
            }
        )

    return call


def reply(wellbeing: int, support: int = 0) -> str:
    return json.dumps({"support": support, "wellbeing": wellbeing, "finance": 0, "compliance": 50})


class ParsingTest(unittest.TestCase):
    def test_reaction_is_clamped(self) -> None:
        r = ps.parse_reaction('好的 {"support": 9, "wellbeing": -12, "finance": "2", "compliance": 150} 完')
        self.assertTrue(r["ok"])
        self.assertEqual((r["support"], r["wellbeing"], r["finance"], r["compliance"]), (2, -5, 2, 100))

    def test_unreadable_reaction_is_invalid_not_neutral(self) -> None:
        r = ps.parse_reaction("我不知道")
        self.assertFalse(r["ok"])
        m = ps.metrics(
            [r, {**ps.parse_reaction('{"support": 2, "wellbeing": 5, "finance": 5, "compliance": 100}')}]
        )
        self.assertEqual((m["n"], m["failed"]), (1, 1))
        self.assertEqual(m["score"], 100.0)

    def test_recommendation_accepts_string_modifications(self) -> None:
        rec = ps.parse_recommendation(scripted_optimise()(""))
        self.assertEqual([m["change"] for m in rec["modifications"]], ["老人免罚", "多设桶"])
        self.assertEqual(ps.parse_recommendation("没有 JSON")["modifications"], [])

    def test_invalid_or_partial_answers_are_excluded_completely(self) -> None:
        for value in (None, True, 1.5, "NaN", "-inf", "1_0", "很支持", {}, []):
            with self.subTest(value=value):
                row = {**json.loads(reply(1)), "support": value}
                self.assertFalse(ps.parse_reaction(json.dumps(row))["ok"])
        self.assertFalse(ps.parse_reaction('{"support": 1, "wellbeing": 1, "finance": 0}')["ok"])
        self.assertEqual(ps.parse_recommendation('{"revised_policy": ["不完整"]}')["revised_policy"], "")
        self.assertEqual(ps.parse_recommendation('{"assessment": {"value":"text"}}')["assessment"], "")

    def test_score_bounds(self) -> None:
        self.assertEqual(ps.composite_score(-2, -5, -5, 0), 0.0)
        self.assertEqual(ps.composite_score(2, 5, 5, 100), 100.0)


class AggregationTest(unittest.TestCase):
    def test_breakdown_finds_the_widest_gap(self) -> None:
        people = {p["id"]: p for p in PEOPLE}
        reactions = [
            {"agent_id": 1, "ok": True, "support": 1, "wellbeing": 2},
            {"agent_id": 2, "ok": True, "support": 1, "wellbeing": 2},
            {"agent_id": 5, "ok": True, "support": -2, "wellbeing": -4},
            {"agent_id": 6, "ok": True, "support": -2, "wellbeing": -4},
        ]
        groups = ps.breakdown(reactions, people)
        self.assertEqual(groups["age_band"]["65+"]["mean_wellbeing"], -4)
        self.assertEqual(groups["widest_gap"]["low"], "65+")
        self.assertEqual(groups["widest_gap"]["gap"], 6.0)

    def test_sample_skips_children_and_is_seeded(self) -> None:
        a = ps.sample_residents(PEOPLE, 5, seed=7)
        self.assertEqual(a, ps.sample_residents(PEOPLE, 5, seed=7))
        self.assertNotIn(7, [p["id"] for p in a])
        self.assertEqual(len(ps.sample_residents(PEOPLE, 50, seed=1)), 7)


class RunTest(unittest.TestCase):
    def _run(self, **kw):
        defaults = {
            "policy": "混投罚款 300 元",
            "city": "",
            "sample_size": 7,
            "seed": 3,
            "react": scripted_react,
            "optimise": scripted_optimise(),
            "population": PEOPLE,
            "persona_fn": persona,
        }
        defaults.update(kw)
        return ps.run_policy_sim(**defaults)

    def test_revision_is_verified_and_wins(self) -> None:
        run = self._run(candidate="按户收费")
        self.assertEqual([p["key"] for p in run["policies"]], ["A", "B", "R"])
        ids = [[r["agent_id"] for r in run["reactions"][k]] for k in "ABR"]
        self.assertTrue(ids[0] == ids[1] == ids[2])
        self.assertEqual(run["best"], "R")
        self.assertGreater(run["metrics"]["R"]["score"], run["metrics"]["A"]["score"])
        self.assertIn("老人免罚", ps.export_markdown(run))

    def test_a_worse_revision_does_not_win(self) -> None:
        def react(prompt: str) -> str:
            score = -2 if "修订" in prompt else 1
            return json.dumps({"support": score, "wellbeing": score, "finance": 0, "compliance": 50})

        run = self._run(react=react)
        self.assertEqual(run["best"], "A")

    def test_without_verification_only_original_is_simulated(self) -> None:
        run = self._run(verify=False)
        self.assertEqual([p["key"] for p in run["policies"]], ["A"])
        self.assertTrue(run["recommendation"]["revised_policy"])
        self.assertEqual((run["comparison"]["status"], run["best"]), ("single", ""))
        self.assertIn("未复测", ps.export_markdown(run))

    def test_only_matched_residents_count_even_when_one_version_loses_a_reply(self) -> None:
        # A has the highest unpaired score because B is missing the last respondent.
        react = mock.Mock(
            side_effect=[
                reply(0),
                reply(0),
                reply(0),
                reply(5),
                reply(1),
                reply(0),
                reply(0),
                "{}",
                reply(-1),
                reply(0),
                reply(1),
                reply(-5),
            ]
        )
        optimise = mock.Mock(side_effect=scripted_optimise())
        run = self._run(
            candidate="单独收运",
            population=PEOPLE[:4],
            react=react,
            optimise=optimise,
            goal="保留每周三次收运",
            max_hurt_rate=0.25,
            seed=0,
            weights={"support": 0, "wellbeing": 10, "finance": 0, "compliance": 0},
        )
        self.assertEqual((run["seed"], run["sample_size"], run["weights"]["wellbeing"]), (0, 7, 1))
        self.assertIn(run["goal"], optimise.call_args.args[0])
        self.assertIn("生活 100%", optimise.call_args.args[0])
        self.assertIn("25%", optimise.call_args.args[0])
        self.assertTrue(all(run["goal"] not in call.args[0] for call in react.call_args_list))
        self.assertEqual((run["metrics"]["A"]["score"], run["metrics"]["B"]["failed"]), (62.5, 1))
        c = run["comparison"]
        self.assertEqual((c["status"], c["n"], c["excluded"], run["best"]), ("ranked", 3, 1, "B"))
        self.assertEqual(c["metrics"]["A"]["score"], 50)
        self.assertEqual(c["deltas"]["B"]["score"], 3.3)
        self.assertEqual(c["ineligible"], ["R"])
        r = c["deltas"]["R"]
        self.assertEqual((r["improved"], r["worsened"], r["unchanged"], r["hurt_rate"]), (1, 1, 1, 0.333))
        self.assertEqual(sum(row["n"] for row in c["groups"]["A"]["gender"].values()), 3)
        report = ps.export_markdown(run)
        self.assertIn(run["goal"], report)
        self.assertIn("B 相对 A 综合分 +3.3", report)
        self.assertIn("生活变差比例超出上限的版本为 R", report)
        self.assertIn("共同样本分组", report)

    def test_cap_applies_before_rounding_and_allows_exact_equality(self) -> None:
        for cap, best in ((0, "A"), (0.333, "A"), (1 / 3, "B"), (None, "B")):
            with self.subTest(cap=cap):
                react = mock.Mock(side_effect=[reply(0)] * 3 + [reply(-1, 2), reply(2, 2), reply(2, 2)])
                run = self._run(react=react, sample_size=3, max_hurt_rate=cap, candidate="B", verify=False)
                self.assertEqual(run["best"], best)
                self.assertEqual(run["comparison"]["deltas"]["B"]["support_rate"], 1)

    def test_insufficient_or_over_limit_withholds_recommendation(self) -> None:
        run = self._run(react=lambda p: reply(-1), max_hurt_rate=0)
        self.assertEqual((run["comparison"]["status"], run["best"]), ("over_limit", ""))
        self.assertIn("所有版本均超过", ps.export_markdown(run))
        run = self._run(
            react=mock.Mock(side_effect=[reply(0)] * 3 + [reply(1), reply(1), "{}"]), sample_size=3
        )
        self.assertEqual((run["comparison"]["status"], run["best"]), ("insufficient", ""))
        self.assertEqual(run["comparison"]["n"], 2)
        optimise = mock.Mock()
        run = self._run(react=lambda p: "{}", optimise=optimise)
        optimise.assert_not_called()
        self.assertEqual((run["optimisation_status"], run["comparison"]["deltas"]), ("no_answers", {}))
        self.assertIn("没有有效回答", ps.export_markdown(run))

    def test_failed_optimisation_preserves_the_other_versions(self) -> None:
        for result, status in ((RuntimeError("offline"), "failed"), ("{}", "no_revision")):
            with self.subTest(status=status):
                run = self._run(candidate="B", optimise=mock.Mock(side_effect=[result]))
                self.assertEqual((run["optimisation_status"], run["best"]), (status, "A"))
                self.assertEqual(list(run["comparison"]["metrics"]), ["A", "B"])
                self.assertNotIn("offline", ps.export_markdown(run))

    def test_optimiser_sees_numbers_and_worries(self) -> None:
        seen = []
        self._run(optimise=lambda p: seen.append(p) or "{}")
        self.assertIn("综合分", seen[0])
        self.assertIn("罚款太重", seen[0])

    def test_empty_policy_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            self._run(policy="  ")

    def test_no_age_eligible_resident_or_duplicate_id_fails_before_model_calls(self) -> None:
        react = mock.Mock()
        with self.assertRaisesRegex(ValueError, "16"):
            self._run(population=[PEOPLE[6]], react=react)
        with self.assertRaisesRegex(ValueError, "重复"):
            self._run(population=[*PEOPLE, PEOPLE[0]], react=react)
        react.assert_not_called()
        # Other callers such as forecasting continue to receive the original fallback.
        self.assertEqual(ps.sample_residents([PEOPLE[6]], 3, 0), [PEOPLE[6]])


class HttpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(ps, "policy_root", return_value=Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        policy_sim_api.reset()

        def llm(prompt: str, task: str, provider: str) -> str:
            return scripted_optimise()(prompt) if task == "optimise" else scripted_react(prompt)

        for target in (
            mock.patch.object(policy_sim_api, "_LLM_OVERRIDE", llm),
            mock.patch("gaworld.interview.roster.load_population", return_value=PEOPLE),
            mock.patch("gaworld.persona.card.load_persona", side_effect=persona),
        ):
            target.start()
            self.addCleanup(target.stop)

    def _wait(self, job_id: str) -> dict:
        for _ in range(200):
            record, status = research_api.handle_get(f"/api/research/policy/jobs/{job_id}")
            self.assertEqual(status, 200)
            if record["status"] != "running":
                return record
            time.sleep(0.02)
        self.fail("job did not finish")

    def test_invalid_design_is_rejected_before_a_job_is_started(self) -> None:
        options = [
            {"policy": {"text": "分类"}},
            {"goal": False},
            {"sample_size": 2},
            {"sample_size": 31},
            {"seed": -1},
            {"seed": 2**31},
            {"seed": 42.2},
            {"verify": "false"},
            {"goal": "a" * 601},
            {"candidate": "b" * 4001},
            {"weights": {}},
            {"weights": dict.fromkeys(ps.SCORE_WEIGHTS, 0)},
            {"weights": {**ps.SCORE_WEIGHTS, "support": -1}},
            {"weights": {**ps.SCORE_WEIGHTS, "finance": float("inf")}},
            {"max_hurt_rate": float("nan")},
            {"max_hurt_rate": False},
            {"max_hurt_rate": 1.01},
            {"city": "../city"},
        ]
        with mock.patch.object(policy_sim_api._JOBS, "run") as submit:
            for invalid in options:
                with self.subTest(invalid=invalid):
                    body, status = research_api.handle_post(
                        "/api/research/policy/run", {"policy": "试行分类", **invalid}
                    )
                    self.assertEqual(status, 400, body)
            submit.assert_not_called()

    def test_legacy_view_matches_by_id_without_overwriting_original_results(self) -> None:
        run = ps.run_policy_sim(
            policy="原政策",
            seed=42,
            sample_size=4,
            population=PEOPLE[:4],
            react=mock.Mock(
                side_effect=[
                    reply(0),
                    reply(0),
                    reply(0),
                    reply(5),
                    reply(1),
                    reply(0),
                    reply(0),
                    "{}",
                ]
            ),
            persona_fn=persona,
            optimise=scripted_optimise(),
        )
        for key in ("comparison", "weights", "goal", "sample_size", "max_hurt_rate", "scoring_version"):
            run.pop(key)
        run["reactions"]["R"].reverse()
        run["best"] = "A"
        ps.save_run(run)
        path = ps.policy_root() / f"{run['id']}.json"
        before = path.read_bytes()
        viewed, _ = research_api.handle_get(f"/api/research/policy/{run['id']}")
        self.assertEqual((viewed["legacy"], viewed["legacy_best"], viewed["best"]), (True, "A", "R"))
        self.assertEqual(viewed["comparison"]["deltas"]["R"]["improved"], 1)
        listing, _ = research_api.handle_get("/api/research/policy")
        row = listing["runs"][0]
        self.assertEqual(
            (row["paired_n"], row["best_score"]), (3, viewed["comparison"]["metrics"]["R"]["score"])
        )
        self.assertEqual(path.read_bytes(), before)

    def test_run_view_export_delete(self) -> None:
        body, status = research_api.handle_post("/api/research/policy/run", {"policy": ""})
        self.assertEqual(status, 400)

        body, status = research_api.handle_post(
            "/api/research/policy/run",
            {
                "policy": "混投罚款",
                "sample_size": 6,
                "seed": 1,
                "city_name": "测试城",
                "goal": "降低处置成本",
                "weights": dict.fromkeys(ps.SCORE_WEIGHTS, 3),
                "max_hurt_rate": 0.2,
            },
        )
        self.assertEqual(status, 202)
        job = self._wait(body["job_id"])
        self.assertEqual(job["status"], "done", job.get("error"))
        run_id = job["result"]["run_id"]

        listing, _ = research_api.handle_get("/api/research/policy")
        self.assertEqual(listing["scoring_version"], 2)
        self.assertEqual(listing["runs"][0]["id"], run_id)
        self.assertEqual(listing["runs"][0]["best"], "R")

        run, status = research_api.handle_get(f"/api/research/policy/{run_id}")
        self.assertEqual((status, run["city_name"], len(run["residents"])), (200, "测试城", 6))
        self.assertEqual(
            (run["goal"], run["weights"]["finance"], run["max_hurt_rate"]), ("降低处置成本", 0.25, 0.2)
        )
        export, _ = research_api.handle_get(f"/api/research/policy/{run_id}/export")
        self.assertTrue(export["markdown"].startswith("# 政策仿真与优化"))

        deleted, _ = research_api.handle_post(f"/api/research/policy/{run_id}/delete", {})
        self.assertTrue(deleted["deleted"])
        self.assertEqual(research_api.handle_get(f"/api/research/policy/{run_id}")[1], 404)
        self.assertEqual(research_api.handle_get("/api/research/policy/../etc")[1], 404)


if __name__ == "__main__":
    unittest.main()
