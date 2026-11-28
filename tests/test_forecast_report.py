import unittest
from typing import Any, ClassVar

from gaworld.forecast import report as fcrp


class ReportTests(unittest.TestCase):
    RUN: ClassVar[dict[str, Any]] = {
        "id": "fc_20261120_120000",
        "city_name": "乌镇",
        "event": {"id": "cold_wave", "name": "寒潮", "origin": "endogenous", "honest_note": "天气域"},
        "horizon_label": "三个月后",
        "seeds": 3,
        "residents": 12,
        "mechanism": {
            "frequency": 0.6666667,
            "hits": 2,
            "ok_worlds": 3,
            "suspects": 1,
            "hit_events": [
                {
                    "world_id": "s1-baseline",
                    "first_day": 2,
                    "matches": [{"name": "寒潮", "type": "natural", "severity": 0.7}],
                }
            ],
        },
        "resident": {
            "rate": 0.5,
            "n": 12,
            "invalid": 0,
            "forms": {"本地行业停摆": 3},
            "responses": {"prepare": 5},
        },
        "agreement": "consistent",
        "verdict": {"key": "likely", "label": "更可能发生"},
        "impact": {
            "effects": [
                {
                    "metric": "stress",
                    "mean": 0.12,
                    "ci_low": 0.02,
                    "ci_high": 0.2,
                    "p": 0.03,
                    "q": 0.09,
                    "n": 12,
                }
            ]
        },
        "cost": {"total": 438},
    }

    def test_report_states_that_it_is_not_a_calibrated_probability(self):
        text = fcrp.export_markdown(self.RUN)
        self.assertIn("经验频率", text)
        self.assertIn("不是", text)

    def test_report_names_the_verdict_and_the_agreement(self):
        text = fcrp.export_markdown(self.RUN)
        self.assertIn("更可能发生", text)
        self.assertIn("两轨一致", text)

    def test_report_lists_the_effects_with_their_intervals(self):
        text = fcrp.export_markdown(self.RUN)
        self.assertIn("stress", text)
        self.assertIn("0.12", text)

    def test_report_says_when_an_interval_is_degenerate(self):
        run = dict(self.RUN)
        run["impact"] = {
            "effects": [
                {
                    "metric": "stress",
                    "mean": 0.3,
                    "ci_low": 0.3,
                    "ci_high": 0.3,
                    "p": 0.25,
                    "q": 0.25,
                    "n": 3,
                }
            ]
        }
        text = fcrp.export_markdown(run)
        self.assertIn("区间退化", text)

    def test_the_report_names_the_residents_responses(self):
        """A code is what the model answers in; the reader gets a word."""
        run = dict(self.RUN)
        run["resident"] = dict(self.RUN["resident"])
        run["resident"]["labels"] = {"response": {"prepare": "提前准备"}}
        text = fcrp.export_markdown(run)
        self.assertIn("提前准备", text)
        self.assertNotIn("prepare（", text)

    def test_an_unlabelled_code_is_still_shown(self):
        text = fcrp.export_markdown(self.RUN)
        self.assertIn("prepare（5）", text)


if __name__ == "__main__":
    unittest.main()
