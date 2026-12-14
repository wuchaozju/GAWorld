"""选票：公投与选举共用的解析与计票。

选票有两种用法：公投（支持 / 反对 / 弃权）和选举（在若干候选人里挑一个）。
解析放在 ``gaworld/core/`` 是因为域内的 ``gaworld/elections/`` 与外层的
``gaworld/apps/referendum_api.py`` 都要用它，而域内包不得反向依赖 apps。
"""

from __future__ import annotations

import unittest

from gaworld.core import ballot


class ParseTests(unittest.TestCase):
    def test_a_json_choice_is_read(self):
        vote = ballot.parse_ballot(
            '{"choice": "welfare", "strength": 80, "say": "日子好过些了"}',
            ["welfare", "minimal"],
        )
        self.assertEqual("welfare", vote["choice"])
        self.assertEqual(80, vote["strength"])
        self.assertIn("日子", vote["say"])

    def test_prose_around_the_json_is_tolerated(self):
        vote = ballot.parse_ballot(
            '我认为 {"choice": "minimal", "strength": 60} 更好', ["welfare", "minimal"]
        )
        self.assertEqual("minimal", vote["choice"])

    def test_a_free_text_choice_is_matched_against_the_options(self):
        # The options are the words the model was offered — for an election
        # that is the government's name, not its key.
        vote = ballot.parse_ballot('{"choice": "小政府", "strength": 40}', ["福利型政府", "小政府"])
        self.assertEqual("小政府", vote["choice"])

    def test_an_unreadable_ballot_is_counted_but_lands_on_neither_side(self):
        vote = ballot.parse_ballot("完全不知道", ["welfare", "minimal"])
        self.assertEqual(ballot.OTHER, vote["choice"])
        self.assertEqual(0, vote["strength"])

    def test_an_abstention_is_its_own_bucket(self):
        vote = ballot.parse_ballot('{"choice": "弃权", "strength": 0}', ["welfare", "minimal"])
        self.assertEqual(ballot.ABSTAIN, vote["choice"])

    def test_the_strength_is_clamped(self):
        vote = ballot.parse_ballot('{"choice": "welfare", "strength": 500}', ["welfare"])
        self.assertEqual(100, vote["strength"])
        vote = ballot.parse_ballot('{"choice": "welfare", "strength": -5}', ["welfare"])
        self.assertEqual(0, vote["strength"])

    def test_a_missing_strength_defaults_to_half(self):
        vote = ballot.parse_ballot('{"choice": "welfare"}', ["welfare"])
        self.assertEqual(50, vote["strength"])


class TallyTests(unittest.TestCase):
    def test_the_tally_counts_and_weights(self):
        votes = [
            {"choice": "welfare", "strength": 80},
            {"choice": "welfare", "strength": 40},
            {"choice": "minimal", "strength": 90},
            {"choice": "other", "strength": 0},
        ]
        result = ballot.tally_ballots(votes, ["welfare", "minimal"])
        self.assertEqual(2, result["counts"]["welfare"])
        self.assertEqual(1, result["counts"]["minimal"])
        self.assertEqual(1, result["counts"][ballot.OTHER])
        self.assertEqual(4, result["cast"])
        self.assertAlmostEqual(1.2, result["weighted"]["welfare"], places=3)
        self.assertAlmostEqual(0.9, result["weighted"]["minimal"], places=3)

    def test_the_winner_is_the_heaviest_option(self):
        votes = [
            {"choice": "welfare", "strength": 80},
            {"choice": "minimal", "strength": 90},
        ]
        result = ballot.tally_ballots(votes, ["welfare", "minimal"])
        self.assertEqual("minimal", ballot.winner(result, ["welfare", "minimal"]))

    def test_a_tie_has_no_winner(self):
        votes = [
            {"choice": "welfare", "strength": 50},
            {"choice": "minimal", "strength": 50},
        ]
        result = ballot.tally_ballots(votes, ["welfare", "minimal"])
        self.assertIsNone(ballot.winner(result, ["welfare", "minimal"]))

    def test_an_empty_room_has_no_winner(self):
        result = ballot.tally_ballots([], ["welfare", "minimal"])
        self.assertEqual(0, result["cast"])
        self.assertIsNone(ballot.winner(result, ["welfare", "minimal"]))

    def test_a_choice_outside_the_options_falls_into_other(self):
        votes = [{"choice": "someone_else", "strength": 100}]
        result = ballot.tally_ballots(votes, ["welfare", "minimal"])
        self.assertEqual(1, result["counts"][ballot.OTHER])
        self.assertIsNone(ballot.winner(result, ["welfare", "minimal"]))


if __name__ == "__main__":
    unittest.main()
