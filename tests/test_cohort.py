"""Tests for the cohort pipeline: research → distil → sample → archive.

Everything is stubbed — no search engine, no page fetches, no model. What is
under test is the part that decides what a generated resident may claim:

* a dimension with no evidence stays empty and is *reported*, never invented;
* an operator's hand-typed shares keep their own label through a save/load
  round trip (relabelling them "model estimate" would be a false claim);
* education and enrolment are repaired into something
  :func:`gaworld.population.education.validate_education` accepts;
* the same seed always produces the same people.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from gaworld.cohort import distill as distill_mod
from gaworld.cohort import research as research_mod
from gaworld.cohort import store as store_mod
from gaworld.cohort.sample import MAX_SIZE, sample_cohort
from gaworld.cohort.schema import (
    OPERATOR_BASIS,
    CohortProfile,
    normalize_dimension,
    parse_band,
)
from gaworld.population.education import validate_education

HITS = [
    {
        "title": "外卖骑手生存状况调查",
        "url": "https://example.com/a",
        "snippet": "受访骑手中男性占 92%，年龄集中在 25-34 岁，月收入多在 5000-8000 元。",
    },
    {
        "title": "某平台骑手画像报告",
        "url": "https://example.com/b",
        "snippet": "骑手学历以高中/中专为主，户籍多为外省。",
    },
    {
        "title": "无关的美食广告",
        "url": "https://example.com/ad",
        "snippet": "限时优惠，点击领取优惠券。",
    },
]

PAGES = {
    "https://example.com/a": (
        "外卖骑手生存状况调查",
        "本次调查覆盖 3000 名外卖骑手：男性占 92%，25-34 岁占 48%，18-24 岁占 30%；"
        "月收入 5000-8000 元的占 45%，8000 元以上占 25%；每天工作 10 小时以上的占 60%。",
    ),
    "https://example.com/b": (
        "某平台骑手画像报告",
        "骑手学历以高中/中专为主（52%），初中占 31%；户籍外省占 55%，省内 30%。"
        "专送骑手占六成，众包骑手占三成多。",
    ),
    "https://example.com/ad": ("美食优惠", "限时优惠，点击领取优惠券。"),
}

STRUCTURE = {
    "off_topic": False,
    "group": "外卖员",
    "summary": "平台配送骑手，以男性中青年为主",
    "dimensions": {
        "gender": {
            "shares": {"男": 0.92, "女": 0.08},
            "basis": "evidence",
            "confidence": "high",
            "evidence": "受访骑手男性占 92%",
            "sources": ["https://example.com/a"],
        },
        "age": {
            "shares": {"18-24": 0.30, "25-34": 0.48, "35-44": 0.22},
            "basis": "evidence",
            "confidence": "high",
            "evidence": "年龄分布",
            "sources": ["https://example.com/a"],
        },
        "education": {
            "shares": {"初中": 0.31, "高中/中专": 0.52, "大专": 0.17},
            "basis": "evidence",
            "confidence": "medium",
            "evidence": "学历分布",
            "sources": ["https://example.com/b"],
        },
        "hukou": {
            "shares": {"外省": 0.55, "省内": 0.30, "本地": 0.15},
            "basis": "evidence",
            "confidence": "medium",
            "evidence": "户籍分布",
            "sources": ["https://example.com/b"],
        },
        "job": {
            "shares": {"专送骑手": 0.6, "众包骑手": 0.35, "站点站长": 0.05},
            "basis": "evidence",
            "confidence": "medium",
            "evidence": "用工形式",
            "sources": ["https://example.com/b"],
        },
        "income_monthly": {
            "shares": {"5000-8000元": 0.45, "8000元以上": 0.25, "3000-5000元": 0.30},
            "basis": "evidence",
            "confidence": "high",
            "evidence": "收入分布",
            "sources": ["https://example.com/a"],
        },
        "work_hours": {
            "shares": {"每天10小时以上": 0.6, "每天8-10小时": 0.4},
            "basis": "evidence",
            "confidence": "high",
            "evidence": "工时",
            "sources": ["https://example.com/a"],
        },
        "marital": {"shares": {}, "basis": "missing", "confidence": "low", "evidence": "", "sources": []},
    },
    "unknown_fields": ["marital", "student_status", "residence"],
}

PSYCH = {
    "state": {"stress": 0.68, "platform_dependence": 0.82, "econ_security": 0.41},
    "state_sd": 0.12,
    "state_basis": "evidence",
    "state_confidence": "medium",
    "state_evidence": "超时扣款与焦虑",
    "state_sources": ["https://example.com/a"],
    "narrative": {
        "personality": ["对时间压力敏感"],
        "voice": ["说话直接简短"],
        "daily_life": ["接单高峰在午晚两餐"],
        "values": ["关注平台规则是否公平"],
        "concerns": ["最在意差评和超时扣款"],
        "social_context": ["同行互助多"],
    },
    "boundaries": ["样本是平台从业者中的受访者"],
}


def _search(query: str) -> list[dict[str, str]]:
    return list(HITS)


def _fetch(url: str) -> tuple[str, str]:
    return PAGES.get(url, ("", ""))


def _llm(prompt: str) -> str:
    # The structure prompt is the one whose JSON template asks for unknown_fields.
    payload = STRUCTURE if "unknown_fields" in prompt else PSYCH
    return "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"


def _researched_profile() -> CohortProfile:
    dossier = research_mod.research("杭州的外卖员", search_fn=_search, fetch_fn=_fetch)
    return distill_mod.distill(dossier, description="杭州的外卖员", llm_fn=_llm)


class TestBands(unittest.TestCase):
    def test_ranges_and_open_ends(self):
        self.assertEqual((18.0, 24.0), parse_band("18-24", ceiling=80))
        self.assertEqual((5000.0, 8000.0), parse_band("5000-8000元", ceiling=2e5, open_multiple=1.6))
        self.assertEqual((0.0, 3000.0), parse_band("3000元以下", ceiling=2e5))
        self.assertEqual((25.0, 80.0), parse_band("25岁以上", ceiling=80))
        self.assertEqual((0.0, 5000.0), parse_band("5k以下", ceiling=2e5))

    def test_prose_is_not_a_band(self):
        self.assertIsNone(parse_band("收入中等", ceiling=2e5))
        self.assertIsNone(parse_band("", ceiling=2e5))


class TestNormalize(unittest.TestCase):
    def test_percentages_and_aliases(self):
        dim = normalize_dimension("gender", {"shares": {"男性": 80, "女性": 20}, "basis": "evidence"})
        self.assertEqual({"男": 0.8, "女": 0.2}, dim.shares)
        self.assertTrue(dim.usable)

    def test_unknown_labels_are_dropped_and_reported(self):
        dim = normalize_dimension("age", {"shares": {"青年": 0.5, "25-34": 0.5}, "basis": "evidence"})
        self.assertEqual({"25-34": 1.0}, dim.shares)
        self.assertEqual(["青年"], dim.dropped)

    def test_shares_without_a_basis_are_not_evidence(self):
        dim = normalize_dimension("hukou", {"shares": {"本地": 1.0}})
        self.assertEqual("model_estimate", dim.basis)

    def test_no_shares_means_missing(self):
        dim = normalize_dimension("marital", {"shares": {}, "basis": "evidence"})
        self.assertEqual("missing", dim.basis)
        self.assertFalse(dim.usable)


class TestResearch(unittest.TestCase):
    def test_reads_pages_and_keeps_queries(self):
        dossier = research_mod.research("杭州的外卖员", search_fn=_search, fetch_fn=_fetch)
        self.assertGreaterEqual(dossier.page_count, 2)
        self.assertEqual(6, len(dossier.queries))

    def test_keyword_gate_drops_off_topic_pages(self):
        dossier = research_mod.research("杭州的外卖员", search_fn=_search, fetch_fn=_fetch, keywords=["骑手"])
        self.assertTrue(all("骑手" in f"{doc.title}\n{doc.text}" for doc in dossier.documents))

    def test_a_dead_engine_does_not_end_the_run(self):
        def broken(query: str):
            raise RuntimeError("engine down")

        dossier = research_mod.research("杭州的外卖员", search_fn=broken, fetch_fn=_fetch)
        self.assertTrue(dossier.is_empty)

    def test_constraints_in_the_description_stay_out_of_the_query(self):
        dossier = research_mod.research("杭州的外卖员，25-35 岁", search_fn=_search, fetch_fn=_fetch)
        self.assertTrue(dossier.queries)
        for query in dossier.queries:
            self.assertIn("杭州的外卖员", query)
            self.assertNotIn("25-35", query)

    def test_a_typed_label_and_region_scope_the_query(self):
        dossier = research_mod.research(
            "骑手群体，25-35 岁", group="外卖员", region="杭州", search_fn=_search, fetch_fn=_fetch
        )
        self.assertTrue(all(query.startswith("杭州 外卖员") for query in dossier.queries))

    def test_empty_description_is_refused(self):
        with self.assertRaises(ValueError):
            research_mod.research("   ", search_fn=_search, fetch_fn=_fetch)


class TestDistill(unittest.TestCase):
    def test_two_calls_produce_a_labelled_distribution(self):
        calls: list[str] = []

        def llm(prompt: str) -> str:
            calls.append(prompt)
            return _llm(prompt)

        dossier = research_mod.research("杭州的外卖员", search_fn=_search, fetch_fn=_fetch)
        profile = distill_mod.distill(dossier, description="杭州的外卖员", llm_fn=llm)
        self.assertEqual(2, len(calls))
        self.assertEqual("外卖员", profile.group)
        self.assertEqual("evidence", profile.dimension("gender").basis)
        self.assertEqual("missing", profile.dimension("marital").basis)
        self.assertIn("marital", profile.missing_dimensions())
        self.assertEqual("evidence", profile.state_basis)
        self.assertAlmostEqual(0.68, profile.state_means["stress"])
        self.assertTrue(profile.boundaries)

    def test_empty_evidence_refuses_to_invent_a_distribution(self):
        empty = research_mod.research("杭州的外卖员", search_fn=lambda q: [], fetch_fn=_fetch)
        with self.assertRaises(distill_mod.CohortError):
            distill_mod.distill(empty, description="杭州的外卖员", llm_fn=_llm)

    def test_off_topic_material_is_refused(self):
        dossier = research_mod.research("杭州的外卖员", search_fn=_search, fetch_fn=_fetch)

        def llm(prompt: str) -> str:
            return json.dumps({**STRUCTURE, "off_topic": True}, ensure_ascii=False)

        with self.assertRaises(distill_mod.CohortError):
            distill_mod.distill(dossier, description="杭州的外卖员", llm_fn=llm)

    def test_a_model_may_not_claim_an_operator_typed_the_shares(self):
        dossier = research_mod.research("杭州的外卖员", search_fn=_search, fetch_fn=_fetch)
        structure = json.loads(json.dumps(STRUCTURE))
        structure["dimensions"]["gender"]["basis"] = "operator"

        def llm(prompt: str) -> str:
            payload = structure if "unknown_fields" in prompt else PSYCH
            return json.dumps(payload, ensure_ascii=False)

        profile = distill_mod.distill(dossier, description="杭州的外卖员", llm_fn=llm)
        self.assertEqual("model_estimate", profile.dimension("gender").basis)


class TestSample(unittest.TestCase):
    def test_same_seed_same_people(self):
        profile = _researched_profile()
        first = sample_cohort(profile, 12, seed=7)
        second = sample_cohort(profile, 12, seed=7)
        self.assertEqual(
            [item["payload"] for item in first.residents],
            [item["payload"] for item in second.residents],
        )

    def test_shares_are_honoured(self):
        profile = _researched_profile()
        sampled = sample_cohort(profile, 400, seed=3)
        male = sum(1 for item in sampled.residents if item["payload"]["gender"] == "男")
        self.assertGreater(male / 400, 0.85)
        self.assertLess(male / 400, 0.98)
        ages = [item["payload"]["age"] for item in sampled.residents]
        self.assertTrue(all(16 <= age <= 80 for age in ages))

    def test_fallbacks_are_reported_not_hidden(self):
        profile = _researched_profile()
        sampled = sample_cohort(profile, 5, seed=1)
        self.assertIn("marital", sampled.fallbacks)
        self.assertIn("residence", sampled.fallbacks)

    def test_every_resident_passes_the_education_rules(self):
        student = CohortProfile.from_dict(
            {
                "id": "stu-1",
                "group": "大学生",
                "dimensions": {
                    "age": {"shares": {"18-22": 1.0}, "basis": "evidence"},
                    "education": {"shares": {"本科": 1.0}, "basis": "evidence"},
                    "student_status": {"shares": {"本科": 0.7, "大专": 0.3}, "basis": "evidence"},
                },
            }
        )
        sampled = sample_cohort(student, 30, seed=11)
        self.assertGreater(sampled.repaired, 0)
        for item in sampled.residents:
            payload = item["payload"]
            validate_education(payload["education"], payload["student_status"], payload["age"])
            self.assertEqual("not_in_labor_force", payload["employment"])
            self.assertEqual("学生", payload["job"])

    def test_size_is_clamped(self):
        profile = _researched_profile()
        self.assertEqual(MAX_SIZE, sample_cohort(profile, 10_000, seed=1).size)
        self.assertEqual(1, sample_cohort(profile, 0, seed=1).size)


class TestArchive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._saved = os.environ.get("GAWORLD_COHORT_DIR")
        os.environ["GAWORLD_COHORT_DIR"] = os.path.join(self.tmp, "cohorts")

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("GAWORLD_COHORT_DIR", None)
        else:
            os.environ["GAWORLD_COHORT_DIR"] = self._saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_operator_edits_keep_their_label_through_a_round_trip(self):
        profile = _researched_profile()
        profile.id = "rider-1"
        edited = profile.apply_overrides(
            {
                "dimensions": {"gender": {"shares": {"男": 0.5, "女": 0.5}, "basis": "evidence"}},
                "state_means": {"stress": 0.4},
            }
        )
        self.assertEqual(OPERATOR_BASIS, edited.dimension("gender").basis)
        self.assertEqual(OPERATOR_BASIS, edited.state_basis)
        # An untouched dimension keeps the research label.
        self.assertEqual("evidence", edited.dimension("age").basis)

        store_mod.save(edited, None, None)
        back = store_mod.load("rider-1", None)
        self.assertIsNotNone(back)
        self.assertEqual(OPERATOR_BASIS, back.dimension("gender").basis)
        self.assertEqual(OPERATOR_BASIS, back.state_basis)
        self.assertEqual("evidence", back.dimension("age").basis)
        self.assertEqual("受访骑手男性占 92%", back.dimension("gender").evidence)

    def test_generation_records_accumulate(self):
        profile = _researched_profile()
        profile.id = "rider-2"
        store_mod.save(profile, None, None)
        store_mod.record_generation("rider-2", {"size": 5, "agent_ids": [1, 2]}, None)
        store_mod.record_generation("rider-2", {"size": 3, "agent_ids": [3]}, None)
        history = store_mod.generations("rider-2", None)
        self.assertEqual([5, 3], [row["size"] for row in history])

    def test_ids_reject_path_traversal(self):
        with self.assertRaises(ValueError):
            store_mod.cohort_dir("../escape", None)
        self.assertIsNone(store_mod.load("../escape", None))

    def test_list_reports_what_is_missing(self):
        profile = _researched_profile()
        profile.id = "rider-3"
        store_mod.save(profile, None, None)
        rows = store_mod.list_cohorts(None)
        self.assertEqual(["rider-3"], [row["id"] for row in rows])
        self.assertIn("marital", rows[0]["missing"])


if __name__ == "__main__":
    unittest.main()
