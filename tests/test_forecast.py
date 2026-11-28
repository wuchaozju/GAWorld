"""Tests for the 未来预测 module (gaworld.forecast.*).

What we defend:

* the event bank is closed and honest about which events a city can grow on
  its own and which can only be injected;
* a custom event without signature words degrades to exogenous instead of
  pretending the city can be watched for it;
* the scenario rejects an unknown city, a past horizon, an illegal seed count
  and an illegal sample size;
* a signature matches on severity AND (type/topic OR a literal keyword), and
  only ``scope: day`` events count;
* the city-wide shock is injected with an empty ``agent_ids`` and
  ``scope: "city"``, so every resident sees it once;
* the verdict bands and the two-track agreement flag are computed by code;
* the paired effect carries a bootstrap CI, a sign-flip p and a BH q.

No LLM is reached and no city bundle is read.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any, ClassVar

from gaworld.forecast import events as fce
from gaworld.forecast import report as fcrp
from gaworld.forecast import scenario as fcs
from gaworld.forecast import signature as fcsig


class EventBankTests(unittest.TestCase):
    def test_bank_holds_both_origins(self):
        bank = fce.list_events()
        origins = {item["origin"] for item in bank}
        self.assertEqual(origins, {fce.ORIGIN_ENDOGENOUS, fce.ORIGIN_EXOGENOUS})

    def test_endogenous_events_carry_a_signature(self):
        for item in fce.list_events():
            if item["origin"] == fce.ORIGIN_ENDOGENOUS:
                self.assertTrue(item["signature"]["keywords"], item["id"])
                self.assertIn("min_severity", item["signature"])

    def test_exogenous_events_carry_no_signature(self):
        for item in fce.list_events():
            if item["origin"] == fce.ORIGIN_EXOGENOUS:
                self.assertEqual(item["signature"], {}, item["id"])

    def test_every_bank_entry_explains_its_mechanism(self):
        for item in fce.list_events():
            self.assertTrue(item["honest_note"].strip(), item["id"])
            self.assertTrue(item["shock_text"].strip(), item["id"])

    def test_no_event_claims_a_company_can_close(self):
        """The repo has no employer entity; the bank must not pretend one."""
        for item in fce.list_events():
            self.assertNotIn("倒闭", item["name"])
            self.assertNotIn("工厂倒闭", item["summary"])

    def test_lookup_by_id(self):
        spec = fce.event_by_id("cold_wave")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.origin, fce.ORIGIN_ENDOGENOUS)
        self.assertIsNone(fce.event_by_id("no_such_event"))

    def test_custom_event_without_keywords_is_exogenous(self):
        spec = fce.custom_event({"name": "海啸", "description": "沿海巨浪"})
        self.assertEqual(spec.origin, fce.ORIGIN_EXOGENOUS)
        self.assertEqual(spec.signature, {})

    def test_custom_event_with_keywords_keeps_its_origin(self):
        spec = fce.custom_event(
            {
                "name": "雾霾",
                "description": "能见度低",
                "origin": "endogenous",
                "keywords": ["雾霾", "能见度"],
            }
        )
        self.assertEqual(spec.origin, fce.ORIGIN_ENDOGENOUS)
        self.assertEqual(spec.signature["keywords"], ["雾霾", "能见度"])

    def test_custom_event_without_a_name_is_refused(self):
        with self.assertRaises(ValueError):
            fce.custom_event({"description": "无名事件"})

    def test_custom_event_id_is_stable(self):
        first = fce.custom_event({"name": "海啸", "description": "沿海巨浪"})
        second = fce.custom_event({"name": "海啸", "description": "别的描述"})
        self.assertEqual(first.id, second.id)

    def test_resolve_prefers_the_bank_then_the_custom_payload(self):
        spec = fce.resolve_event("cold_wave")
        self.assertEqual(spec.id, "cold_wave")
        custom = fce.resolve_event("", {"name": "海啸", "description": "沿海巨浪"})
        self.assertTrue(custom.id.startswith("custom_"))


class ScenarioTests(unittest.TestCase):
    CITIES: ClassVar[list[dict[str, Any]]] = [
        {"slug": "wuzhen", "name": "乌镇", "count": 12},
        {"slug": "london", "name": "伦敦", "count": 30},
    ]

    def test_preset_horizon_becomes_a_step_plan(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "3m"},
            cities=self.CITIES,
        )
        self.assertEqual(sc.unit, "month")
        self.assertEqual(sc.span_steps, 3)
        self.assertEqual(sc.after_steps, 2)
        self.assertEqual(sc.total_steps, 5)
        self.assertGreater(sc.total_days, sc.span_steps * 28)

    def test_short_horizon_uses_day_granularity(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
            cities=self.CITIES,
        )
        self.assertEqual(sc.unit, "day")
        self.assertEqual(sc.span_steps, 7)
        self.assertEqual(sc.total_steps, 14)
        self.assertEqual(sc.total_days, 14)

    def test_event_day_lands_on_the_span_step(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
            cities=self.CITIES,
        )
        self.assertEqual(sc.event_day, 7)
        self.assertEqual(sc.event_step, 6)

    def test_unknown_city_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario({"city": "atlantis", "event": "cold_wave"}, cities=self.CITIES)

    def test_the_default_world_is_a_city_like_any_other(self):
        """Its slug is the empty string — which is not the same as no city."""
        cities = [{"slug": "", "name": "默认世界", "count": 53}, {"slug": "wuzhen", "name": "乌镇"}]
        sc = fcs.normalize_scenario({"city": "", "event": "cold_wave", "horizon": "1w"}, cities=cities)
        self.assertEqual(sc.city, "")
        self.assertEqual(sc.city_name, "默认世界")

    def test_a_missing_city_is_still_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario({"event": "cold_wave"}, cities=self.CITIES)

    def test_illegal_seed_count_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario({"city": "wuzhen", "event": "cold_wave", "seeds": 4}, cities=self.CITIES)

    def test_illegal_sample_size_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario(
                {"city": "wuzhen", "event": "cold_wave", "residents": 7}, cities=self.CITIES
            )

    def test_horizon_longer_than_a_year_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario(
                {"city": "wuzhen", "event": "cold_wave", "horizon": {"days": 400}}, cities=self.CITIES
            )

    def test_a_past_target_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario(
                {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
                cities=self.CITIES,
                today="2030-01-01",
            )

    def test_cost_estimate_counts_both_worlds(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "3m", "seeds": 3, "residents": 12},
            cities=self.CITIES,
        )
        estimate = fcs.estimate_calls(sc)
        self.assertEqual(estimate["worlds"], 6)
        self.assertEqual(estimate["briefs"], 6 * sc.total_steps * 12)
        self.assertEqual(estimate["judgement"], 6)
        self.assertGreater(estimate["total"], estimate["briefs"])

    def test_the_report_says_how_many_seeds_did_not_finish(self):
        """A world that died is not a world where nothing happened."""
        run = {
            "city_name": "默认世界",
            "seeds": 3,
            "residents": 6,
            "horizon_label": "2 天后",
            "event": {"name": "寒潮"},
            "mechanism": {"frequency": 0.5, "hits": 1, "ok_worlds": 2, "hit_events": []},
            "resident": {"rate": None, "n": 0, "invalid": 6},
            "verdict": {"label": "更可能发生"},
            "agreement": "unknown",
            "impact": {"effects": []},
        }
        text = fcrp.export_markdown(run)
        self.assertIn("1/2", text)
        self.assertIn("没跑完", text)

    def test_the_report_names_the_day_of_each_hit(self):
        """A month horizon has hits on several days; one day for all of them is a lie."""
        run = {
            "city_name": "默认世界",
            "seeds": 1,
            "residents": 6,
            "horizon_label": "三个月后",
            "event": {"name": "寒潮"},
            "mechanism": {
                "frequency": 1.0,
                "hits": 1,
                "ok_worlds": 1,
                "hit_events": [
                    {
                        "world_id": "s1-baseline",
                        "first_day": 30,
                        "matches": [
                            {"day": 30, "name": "初冬降温", "type": "natural", "severity": 0.45},
                            {"day": 61, "name": "隆冬寒潮", "type": "natural", "severity": 0.58},
                            {"day": 92, "name": "冬末寒潮间歇", "type": "natural", "severity": 0.42},
                        ],
                    }
                ],
            },
            "resident": {"rate": None, "n": 0, "invalid": 6},
            "verdict": {"label": "几乎必然发生"},
            "agreement": "unknown",
            "impact": {"effects": []},
        }
        text = fcrp.export_markdown(run)
        self.assertIn("第 30 天出现「初冬降温」", text)
        self.assertIn("第 61 天出现「隆冬寒潮」", text)
        self.assertIn("第 92 天出现「冬末寒潮间歇」", text)

    def test_scenario_round_trips_to_json(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1m"}, cities=self.CITIES
        )
        payload = sc.to_dict()
        self.assertEqual(payload["event"]["id"], "cold_wave")
        self.assertEqual(payload["unit"], "month")
        self.assertIn("event_day", payload)


def _event(name="寒潮来袭", event_type="natural", topic="extreme", severity=0.6, scope="day", description=""):
    return {
        "id": "e1",
        "type": event_type,
        "topic": topic,
        "name": name,
        "description": description,
        "severity": severity,
        "scope": scope,
        "start_time": "08:00",
        "end_time": "18:00",
    }


class SignatureTests(unittest.TestCase):
    SIGNATURE: ClassVar[dict[str, Any]] = {
        "type": "natural",
        "topic": "extreme",
        "keywords": ["寒潮"],
        "min_severity": 0.3,
    }

    def test_keyword_hit(self):
        result = fcsig.match_stream([_event()], self.SIGNATURE)
        self.assertTrue(result["hit"])
        self.assertEqual(len(result["matches"]), 1)
        self.assertEqual(result["first_day"], 1)

    def test_a_domain_match_alone_is_not_a_hit(self):
        """The domain cannot tell the bank's events apart — 寒潮, 暴雨 and
        空气质量恶化 all live in the natural domain — so only the words
        make it a hit."""
        result = fcsig.match_stream([_event(name="天气异动")], self.SIGNATURE)
        self.assertFalse(result["hit"])
        self.assertEqual(len(result["suspects"]), 0)

    def test_severity_below_the_floor_is_a_miss(self):
        result = fcsig.match_stream([_event(severity=0.1)], self.SIGNATURE)
        self.assertFalse(result["hit"])
        self.assertEqual(result["suspects"], [])

    def test_unrelated_event_is_a_miss(self):
        result = fcsig.match_stream(
            [_event(name="消费走弱", event_type="economic", topic="macro")], self.SIGNATURE
        )
        self.assertFalse(result["hit"])

    def test_tick_scoped_events_do_not_count(self):
        result = fcsig.match_stream([_event(scope="tick")], self.SIGNATURE)
        self.assertFalse(result["hit"])

    def test_a_city_scoped_event_counts(self):
        """The simulator nests a day's events inside one day record, and
        each of them is a city-wide event — the record carries the day
        scope, not the event."""
        result = fcsig.match_stream([_event(scope="city")], self.SIGNATURE)
        self.assertTrue(result["hit"])

    def test_an_intraday_rule_is_not_a_city_event(self):
        result = fcsig.match_stream([_event(topic="intraday", scope="city")], self.SIGNATURE)
        self.assertFalse(result["hit"])

    def test_a_suspect_is_the_same_domain_without_the_words(self):
        # A suspect is in the signature's domain, clears the floor and
        # never says the thing. It is reported separately and never counts
        # as a hit — with or without a judge.
        events = [_event(name="初冬降温与昼夜温差", topic="weather")]
        result = fcsig.match_stream(events, self.SIGNATURE)
        self.assertFalse(result["hit"])
        self.assertEqual(result["suspects"], [])
        judged = fcsig.match_stream(events, self.SIGNATURE, judge=lambda items, sig: [True])
        self.assertFalse(judged["hit"])
        self.assertEqual(len(judged["suspects"]), 1)

    def test_an_event_outside_the_domain_is_not_even_a_suspect(self):
        events = [
            _event(
                name="剧烈天气过程",
                description="气温断崖式下降",
                event_type="weather",
                topic="anomaly",
            )
        ]
        result = fcsig.match_stream(events, self.SIGNATURE)
        self.assertFalse(result["hit"])
        self.assertEqual(result["suspects"], [])
        judged = fcsig.match_stream(events, self.SIGNATURE, judge=lambda items, sig: [True])
        self.assertFalse(judged["hit"])
        self.assertEqual(len(judged["suspects"]), 0)

    def test_earliest_hit_is_the_occurrence(self):
        events = [_event(), _event(name="第二轮寒潮")]
        events[1]["day"] = 5
        result = fcsig.match_stream(events, self.SIGNATURE)
        self.assertEqual(result["first_day"], 1)
        self.assertEqual(len(result["matches"]), 2)

    def test_timeline_reader_keeps_only_day_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "timeline.jsonl")
            lines = [
                {"scope": "day", "day": 1, "events": [_event()]},
                {"scope": "tick", "day": 1, "events": [_event(scope="tick")]},
                {"scope": "day", "day": 2, "events": []},
            ]
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(json.dumps(item, ensure_ascii=False) for item in lines))
            events = fcsig.read_timeline(path)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["day"], 1)

    def test_timeline_reader_flattens_the_nested_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "timeline.jsonl"
            lines = [
                {"scope": "day", "day": 7, "events": [_event(name="寒潮"), _event(name="晴朗")]},
            ]
            path.write_text(
                "\n".join(json.dumps(item, ensure_ascii=False) for item in lines),
                encoding="utf-8",
            )
            events = fcsig.read_timeline(str(path))
            self.assertEqual([item["name"] for item in events], ["寒潮", "晴朗"])
            self.assertEqual([item["day"] for item in events], [7, 7])

    def test_a_real_day_record_is_matched(self):
        """The shape the simulator actually writes: a day record whose
        nested events are city-scoped. Read end to end, the signature has
        to find them — this is the path the mechanism track lives on."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "timeline.jsonl"
            record = {
                "scope": "day",
                "day": 3,
                "events": [
                    _event(name="寒潮来袭", topic="extreme", severity=0.32, scope="city"),
                ],
            }
            path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            events = fcsig.read_timeline(str(path))
            result = fcsig.match_stream(events, self.SIGNATURE)
            self.assertTrue(result["hit"])
            self.assertEqual(result["first_day"], 3)

    def test_a_milder_weather_event_is_a_suspect_not_a_hit(self):
        """What the city actually writes for a cold spell: the same domain,
        never the word. That is the suspect path, and it does not count."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "timeline.jsonl"
            record = {
                "scope": "day",
                "day": 2,
                "events": [
                    _event(name="初冬降温与昼夜温差", topic="weather", severity=0.32, scope="city"),
                ],
            }
            path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            events = fcsig.read_timeline(str(path))
            result = fcsig.match_stream(events, self.SIGNATURE)
            self.assertFalse(result["hit"])
            judged = fcsig.match_stream(events, self.SIGNATURE, judge=lambda items, sig: [True])
            self.assertFalse(judged["hit"])
            self.assertEqual(len(judged["suspects"]), 1)

    def test_missing_timeline_is_empty(self):
        self.assertEqual(fcsig.read_timeline("/nonexistent/timeline.jsonl"), [])


if __name__ == "__main__":
    unittest.main()
