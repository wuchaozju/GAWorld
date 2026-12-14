"""The resident track: each resident forecasts alone.

Split out of ``tests/test_forecast.py`` so the track can be read on its own.
"""

import json  # noqa: F401 — kept so this file matches the import block of tests/test_forecast.py
import unittest
from unittest.mock import patch

from gaworld.forecast import residents as fcr
from gaworld.worlds import paths


class ResidentTests(unittest.TestCase):
    def test_sample_uses_the_same_roster_as_the_persona_card(self):
        people = [{"id": 8, "age": 30}]
        with patch("gaworld.interview.roster.recruitment_population", return_value=people) as load:
            self.assertEqual(fcr.sample_people("east", 6, 1), people)
            load.assert_called_once_with("east")

    def test_dossier_is_only_read_for_the_same_population(self):
        with (
            patch("gaworld.persona.card.load_persona", return_value={"name": "甲"}),
            patch.object(paths, "effective_config", return_value={"city": "east"}),
            patch("gaworld.apps.resident_dossier.gather") as gather,
            patch("gaworld.apps.resident_dossier.format", return_value="当前世界的居民档案" * 10),
        ):
            text, depth = fcr.persona_text("west", {"id": 1})
            self.assertEqual(depth, "basic")
            self.assertNotIn("当前世界", text)
            gather.assert_not_called()
            self.assertEqual(fcr.persona_text("east", {"id": 1})[1], "full")
            gather.assert_called_once_with(1)

    def test_parsing_clamps_to_the_vocabulary(self):
        answer = fcr.parse_answer(
            '{"occurs": "yes", "confidence": 0.7, "onset": "within_month", '
            '"form": "本地行业停摆", "severity": 0.6, "who_hit": ["family"], '
            '"duration": "weeks", "response": ["prepare"], "first_sign": "物价", '
            '"one_line": "会有一阵子紧日子"}'
        )
        self.assertEqual(answer["occurs"], "yes")
        self.assertEqual(answer["onset"], "within_month")
        self.assertEqual(answer["who_hit"], ["family"])
        self.assertEqual(answer["duration"], "weeks")
        self.assertEqual(answer["response"], ["prepare"])

    def test_a_one_element_list_is_still_an_answer(self):
        """The schema shows the options as a list, so the model writes one.

        The first live run lost four of six answers this way: the model
        wrote "occurs": ["yes"], the reader wanted a scalar, and the
        resident's answer was counted as invalid.
        """
        answer = fcr.parse_answer(
            '{"occurs": ["yes"], "confidence": 0.78, "onset": ["within_month"], '
            '"form": "气温明显骤降", "severity": 0.55, "who_hit": ["self"], '
            '"duration": ["days"], "response": ["prepare"], "first_sign": "降温预警", '
            '"one_line": "三个月内大概率会受一次寒潮影响"}'
        )
        self.assertEqual(answer["occurs"], "yes")
        self.assertEqual(answer["onset"], "within_month")
        self.assertEqual(answer["duration"], "days")

    def test_an_answer_in_chinese_is_still_an_answer(self):
        answer = fcr.parse_answer(
            '{"occurs": ["是"], "confidence": 0.6, "onset": ["不会发生"], "one_line": "不会"}'
        )
        self.assertEqual(answer["occurs"], "yes")
        self.assertEqual(answer["onset"], "never")

    def test_parsing_rejects_an_unknown_occurs(self):
        # "maybe" is read as "partial" now; a word that means nothing here
        # is still nothing.
        answer = fcr.parse_answer('{"occurs": "perhaps"}')
        self.assertIsNone(answer["occurs"])
        self.assertEqual(answer["confidence"], 0.0)

    def test_parsing_survives_a_broken_answer(self):
        answer = fcr.parse_answer("not json at all")
        self.assertIsNone(answer["occurs"])

    def test_aggregate_counts_partial_as_half(self):
        answers = [
            {"occurs": "yes", "confidence": 0.8},
            {"occurs": "partial", "confidence": 0.4},
            {"occurs": "no", "confidence": 0.9},
            {"occurs": "no", "confidence": 0.1},
        ]
        summary = fcr.aggregate(answers)
        self.assertEqual(summary["n"], 4)
        self.assertAlmostEqual(summary["rate"], 0.375, places=6)
        self.assertEqual(summary["invalid"], 0)

    def test_aggregate_excludes_unanswered_residents(self):
        summary = fcr.aggregate([{"occurs": "yes"}, {"occurs": None}, {}])
        self.assertEqual(summary["n"], 1)
        self.assertEqual(summary["invalid"], 2)
        self.assertAlmostEqual(summary["rate"], 1.0, places=6)

    def test_aggregate_of_nothing_is_not_a_rate(self):
        summary = fcr.aggregate([])
        self.assertIsNone(summary["rate"])
        self.assertEqual(summary["n"], 0)

    def test_every_code_has_a_reader_word(self):
        """A code goes to the model; the reader gets a word, never the code."""
        for vocabulary, codes in (
            ("occurs", fcr.OCCURS),
            ("onset", fcr.ONSET),
            ("who_hit", fcr.WHO_HIT),
            ("duration", fcr.DURATION),
            ("response", fcr.RESPONSE),
        ):
            words = fcr.LABELS[vocabulary]
            for code in codes:
                self.assertIn(code, words, f"{vocabulary}.{code} has no word")
                self.assertNotEqual(fcr.label(vocabulary, code), code, f"{vocabulary}.{code}")
        self.assertEqual(fcr.label("response", "prepare"), "提前准备")

    def test_an_unknown_code_is_shown_as_itself(self):
        self.assertEqual(fcr.label("response", "invented"), "invented")

    def test_the_summary_carries_the_words(self):
        summary = fcr.aggregate([{"occurs": "yes", "response": ["prepare"]}])
        self.assertEqual(summary["labels"]["response"]["prepare"], "提前准备")

    def test_rehearsal_never_shows_another_resident(self):
        prompts = []

        def react(prompt):
            prompts.append(prompt)
            return '{"occurs": "yes"}'

        from gaworld.forecast import scenario as fcs

        scenario = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w", "residents": 6},
            cities=[{"slug": "wuzhen", "name": "乌镇"}],
        )
        result = fcr.run_rehearsal(
            scenario,
            people=[{"id": 1, "name": "甲", "age": 30, "gender": "女", "hukou": "本地", "job": "店员"}],
            react=react,
        )
        self.assertEqual(result["n"], 1)
        self.assertEqual(len(prompts), 1)
        self.assertNotIn("乙", prompts[0])

    def test_rehearsal_reports_the_profile_depth(self):
        from gaworld.forecast import scenario as fcs

        scenario = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w", "residents": 6},
            cities=[{"slug": "wuzhen", "name": "乌镇"}],
        )
        result = fcr.run_rehearsal(
            scenario,
            people=[{"id": 1, "name": "甲", "age": 30, "gender": "女", "hukou": "本地", "job": "店员"}],
            react=lambda prompt: '{"occurs": "no"}',
        )
        self.assertIn(result["profile_depth"], ("basic", "full"))
