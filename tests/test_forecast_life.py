import unittest

from gaworld.events import life as life_events


class LifeEventScopeTests(unittest.TestCase):
    def test_scope_defaults_to_agent(self):
        event = life_events.normalize_life_event({"title": "个人事件", "description": "只有我"})
        self.assertEqual(event["scope"], "agent")

    def test_city_scope_is_accepted(self):
        event = life_events.normalize_life_event(
            {"title": "全城事件", "description": "所有人", "scope": "city"}
        )
        self.assertEqual(event["scope"], "city")

    def test_unknown_scope_falls_back_to_agent(self):
        event = life_events.normalize_life_event({"title": "怪事件", "description": "x", "scope": "planet"})
        self.assertEqual(event["scope"], "agent")

    def test_empty_agent_ids_reach_every_resident(self):
        event = life_events.normalize_life_event(
            {"title": "全城事件", "description": "所有人", "scope": "city", "agent_ids": []}
        )
        self.assertEqual(event["agent_ids"], [])


if __name__ == "__main__":
    unittest.main()
