import unittest

from gaworld.forecast import verdict as fcv


class VerdictTests(unittest.TestCase):
    def test_frequency_counts_only_the_quiet_worlds(self):
        # Three quiet worlds (one per seed) and one shocked world. The shocked
        # world always "hits" — the event was injected into it — so counting it
        # would report 2/4 instead of 1/3.
        worlds = [
            {"role": "baseline", "matched": {"hit": True}, "status": "done"},
            {"role": "baseline", "matched": {"hit": False}, "status": "done"},
            {"role": "baseline", "matched": {"hit": False}, "status": "done"},
            {"role": "shock", "matched": {"hit": True}, "status": "done"},
        ]
        mechanism = fcv.mechanism_frequency(worlds, seeds=3)
        self.assertEqual(mechanism["hits"], 1)
        self.assertEqual(mechanism["ok_worlds"], 3)
        self.assertAlmostEqual(mechanism["frequency"], 1 / 3, places=6)

    def test_a_failed_world_does_not_count_as_a_hit(self):
        worlds = [
            {"role": "baseline", "matched": {"hit": True}, "status": "done"},
            {"role": "baseline", "matched": {"hit": False}, "status": "error"},
        ]
        mechanism = fcv.mechanism_frequency(worlds, seeds=2)
        self.assertEqual(mechanism["ok_worlds"], 1)
        self.assertEqual(mechanism["hits"], 1)
        self.assertAlmostEqual(mechanism["frequency"], 1.0, places=6)

    def test_bands(self):
        self.assertEqual(fcv.band(0.9)["key"], "near_certain")
        self.assertEqual(fcv.band(0.6)["key"], "likely")
        self.assertEqual(fcv.band(0.5)["key"], "likely")
        self.assertEqual(fcv.band(0.3)["key"], "risk")
        self.assertEqual(fcv.band(0.1)["key"], "unlikely")

    def test_too_few_surviving_worlds_is_insufficient(self):
        band = fcv.band(0.0, ok_worlds=1, seeds=3)
        self.assertEqual(band["key"], "insufficient")

    def test_agreement_is_about_the_same_side_of_one_half(self):
        self.assertEqual(fcv.agreement(0.8, 0.7), "consistent")
        self.assertEqual(fcv.agreement(0.2, 0.7), "divergent")
        self.assertEqual(fcv.agreement(0.2, None), "unknown")

    def test_a_half_lands_on_the_same_side(self):
        self.assertEqual(fcv.agreement(0.5, 0.9), "consistent")
        self.assertEqual(fcv.agreement(0.5, 0.1), "divergent")

    def test_the_residents_words_survive_the_reading(self):
        """The codes are what the model answers in; the reader gets words."""
        reading = fcv.resident_rate(
            {
                "rate": 1.0,
                "n": 6,
                "invalid": 0,
                "responses": {"prepare": 6},
                "labels": {"response": {"prepare": "提前准备"}},
            }
        )
        self.assertEqual(reading["labels"]["response"]["prepare"], "提前准备")

    def test_a_reading_without_words_is_still_readable(self):
        reading = fcv.resident_rate({"rate": 0.5, "n": 2, "invalid": 0})
        self.assertEqual(reading["labels"], {})


if __name__ == "__main__":
    unittest.main()
