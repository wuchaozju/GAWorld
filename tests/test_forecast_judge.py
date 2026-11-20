"""The near-miss judgement: which same-domain events read like the event."""

import unittest

from gaworld.forecast import judge as fcj
from gaworld.forecast import signature as fcsig

SIGNATURE = {
    "type": "natural",
    "topic": "extreme",
    "keywords": ["寒潮", "冷空气"],
    "min_severity": 0.3,
}


def _candidate(name, day=2, severity=0.32):
    return {
        "name": name,
        "type": "natural",
        "topic": "weather",
        "severity": severity,
        "day": day,
        "description": "夜间气温下降，早晚通勤更关注保暖。",
    }


class JudgeTests(unittest.TestCase):
    def test_the_prompt_carries_the_event_and_the_candidates(self):
        prompt = fcj.build_prompt(
            [_candidate("初冬降温与昼夜温差")],
            SIGNATURE,
            event_name="寒潮",
            event_summary="强冷空气南下，气温骤降。",
        )
        self.assertIn("寒潮", prompt)
        self.assertIn("初冬降温与昼夜温差", prompt)
        self.assertIn("冷空气", prompt)

    def test_verdicts_are_read_one_per_candidate(self):
        self.assertEqual(fcj.parse_verdicts('{"verdicts": [true, false]}', 2), [True, False])

    def test_a_missing_verdict_reads_as_no(self):
        self.assertEqual(fcj.parse_verdicts('{"verdicts": [true]}', 3), [True, False, False])

    def test_words_are_read_as_answers(self):
        self.assertEqual(fcj.parse_verdicts('{"verdicts": ["是", "否"]}', 2), [True, False])

    def test_an_unreadable_answer_is_no_suspect(self):
        self.assertEqual(fcj.parse_verdicts("模型今天不太想回答", 2), [])
        self.assertEqual(fcj.parse_verdicts("", 2), [])

    def test_a_failed_call_answers_nothing(self):
        def react(_prompt):
            raise RuntimeError("provider is down")

        judge = fcj.build_judge(react)
        self.assertEqual(judge([_candidate("初冬降温")], SIGNATURE), [])

    def test_the_judge_picks_the_near_misses(self):
        calls = []

        def react(prompt):
            calls.append(prompt)
            return '{"verdicts": [true]}'

        judge = fcj.build_judge(react, event_name="寒潮")
        events = [_candidate("初冬降温与昼夜温差")]
        result = fcsig.match_stream(events, SIGNATURE, judge=judge)
        self.assertFalse(result["hit"])
        self.assertEqual(len(result["suspects"]), 1)
        self.assertEqual(len(calls), 1)
        self.assertIn("寒潮", calls[0])


if __name__ == "__main__":
    unittest.main()
