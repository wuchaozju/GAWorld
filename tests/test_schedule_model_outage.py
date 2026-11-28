"""A model outage must not kill the world.

``generate_schedule`` already falls back to the heuristic schedule when the
model answers with something unreadable. An unreachable model is the same
situation wearing a different hat — but it raised, and the exception killed
the simulation run.

That matters most to long runs: a forecast runs for hours against a hosted
model, and a quota or a network blip in the middle used to take the whole
world down with it.
"""

import unittest
from unittest.mock import patch

import generative_city_sim as gcs

AGENT = {
    "id": 19,
    "name": "测试",
    "age": 30,
    "job": "软件工程师",
    "work_style": "软件工程师",
    "personality": "沉稳",
    "daily_life": "",
    "values": "",
    "family": "",
}


class ScheduleOutageTests(unittest.TestCase):
    def test_an_unreachable_model_still_gives_a_schedule(self):
        with patch.object(gcs, "call_llm", side_effect=ConnectionError("provider unreachable")):
            schedule = gcs.generate_schedule(dict(AGENT))
        self.assertTrue(schedule)
        self.assertTrue(any("睡" in str(item) for item in schedule))

    def test_an_unreadable_answer_still_gives_a_schedule(self):
        with patch.object(gcs, "call_llm", return_value="not json at all"):
            schedule = gcs.generate_schedule(dict(AGENT))
        self.assertTrue(schedule)

    def test_a_good_answer_is_still_used(self):
        answer = '[{"time":"07:30","activity":"吃早饭"},{"time":"23:00","activity":"睡前"}]'
        with patch.object(gcs, "call_llm", return_value=answer):
            schedule = gcs.generate_schedule(dict(AGENT))
        self.assertTrue(schedule)
        self.assertTrue(any("吃早饭" in str(item) for item in schedule))


if __name__ == "__main__":
    unittest.main()
