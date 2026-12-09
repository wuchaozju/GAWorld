"""Tests for the 按群体生成 dashboard delegate.

The research path is stubbed at its three seams (search, fetch, model) so no
test touches the network; what is under test is the part that writes into a
world — preview must not write, generate must append exactly what it previewed,
and every batch has to leave a record of what it created.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from gaworld.apps import cohort_api, residents, world_paths
from gaworld.cohort import store as store_mod
from gaworld.cohort.schema import OPERATOR_BASIS, CohortProfile
from tests.test_cohort import HITS, PAGES, PSYCH, STRUCTURE

REPO_ROOT = world_paths.REPO_ROOT
REAL_CSV = os.path.join(REPO_ROOT, "data", "hangzhou_agents_state_init.csv")
REAL_MD = os.path.join(REPO_ROOT, "data", "hangzhou_profiles_with_names.md")


def _profile() -> CohortProfile:
    return CohortProfile.from_dict(
        {
            "id": "rider-1",
            "group": "外卖员",
            "description": "杭州的外卖员",
            "dimensions": {
                "gender": {"shares": {"男": 0.9, "女": 0.1}, "basis": "evidence", "evidence": "某调查"},
                "age": {"shares": {"18-24": 0.4, "25-34": 0.6}, "basis": "evidence"},
                "job": {"shares": {"专送骑手": 1.0}, "basis": "evidence"},
                "income_monthly": {"shares": {"5000-8000元": 1.0}, "basis": "evidence"},
            },
            "state_means": {"stress": 0.66},
            "state_basis": "evidence",
            "narrative": {"daily_life": ["接单高峰在午晚两餐"]},
        }
    )


class CohortApiCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._paths = (world_paths.STATE_CSV_PATH, world_paths.PROFILE_PATH)
        world_paths.STATE_CSV_PATH = os.path.join(self.tmp, "state.csv")
        world_paths.PROFILE_PATH = os.path.join(self.tmp, "profiles.md")
        shutil.copy(REAL_CSV, world_paths.STATE_CSV_PATH)
        shutil.copy(REAL_MD, world_paths.PROFILE_PATH)
        self._cohort_dir = os.environ.get("GAWORLD_COHORT_DIR")
        os.environ["GAWORLD_COHORT_DIR"] = os.path.join(self.tmp, "cohorts")
        store_mod.save(_profile(), None, None)

    def tearDown(self):
        world_paths.STATE_CSV_PATH, world_paths.PROFILE_PATH = self._paths
        if self._cohort_dir is None:
            os.environ.pop("GAWORLD_COHORT_DIR", None)
        else:
            os.environ["GAWORLD_COHORT_DIR"] = self._cohort_dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _row_count(self) -> int:
        _fieldnames, rows = residents.read_state_rows()
        return len(rows)

    def _wait(self, job_id: str, timeout: float = 20.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            record = cohort_api.job_status(job_id)
            if record and record["status"] != "running":
                return record
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish")


class TestKeywords(CohortApiCase):
    def test_a_free_form_description_never_becomes_a_gate(self):
        self.assertEqual([], cohort_api._keywords("杭州的外卖员，25-35岁", "", "", None))

    def test_a_typed_label_does(self):
        self.assertEqual(["外卖员", "杭州"], cohort_api._keywords("杭州的外卖员", "外卖员", "杭州", None))

    def test_explicit_keywords_win(self):
        self.assertEqual(["骑手"], cohort_api._keywords("x", "外卖员", "", ["骑手"]))


class TestReads(CohortApiCase):
    def test_list_and_detail(self):
        payload, status = cohort_api.handle_get("/api/cohort/list")
        self.assertEqual(200, status)
        self.assertEqual(["rider-1"], [row["id"] for row in payload["cohorts"]])
        self.assertIn("fallbacks", payload["schema"])

        payload, status = cohort_api.handle_get("/api/cohort/detail/rider-1")
        self.assertEqual(200, status)
        self.assertEqual("外卖员", payload["cohort"]["group"])

    def test_unknown_cohort_and_job_are_404(self):
        self.assertEqual(404, cohort_api.handle_get("/api/cohort/detail/nope")[1])
        self.assertEqual(404, cohort_api.handle_get("/api/cohort/jobs/nope")[1])
        self.assertEqual(404, cohort_api.handle_get("/api/cohort/nope")[1])


class TestPreviewAndSave(CohortApiCase):
    def test_preview_writes_nothing(self):
        before = self._row_count()
        payload, status = cohort_api.handle_post(
            "/api/cohort/preview", {"cohort_id": "rider-1", "size": 5, "seed": 9}
        )
        self.assertEqual(200, status)
        self.assertEqual(5, len(payload["residents"]))
        self.assertEqual(before, self._row_count())
        self.assertIn("marital", payload["summary"]["fallbacks"])

    def test_preview_matches_what_generate_creates(self):
        preview, _ = cohort_api.handle_post(
            "/api/cohort/preview", {"cohort_id": "rider-1", "size": 4, "seed": 5}
        )
        names = [row["name"] for row in preview["residents"]]
        started, status = cohort_api.handle_post(
            "/api/cohort/generate", {"cohort_id": "rider-1", "size": 4, "seed": 5}
        )
        self.assertEqual(202, status)
        record = self._wait(started["job_id"])
        self.assertEqual("done", record["status"])
        self.assertEqual(names, [row["name"] for row in record["result"]["created"]])

    def test_save_keeps_the_operator_label(self):
        payload, status = cohort_api.handle_post(
            "/api/cohort/save",
            {
                "cohort_id": "rider-1",
                "distribution": {"dimensions": {"gender": {"shares": {"男": 0.5, "女": 0.5}}}},
            },
        )
        self.assertEqual(200, status)
        self.assertEqual(OPERATOR_BASIS, payload["cohort"]["dimensions"]["gender"]["basis"])
        self.assertEqual(OPERATOR_BASIS, store_mod.load("rider-1", None).dimension("gender").basis)
        # The untouched dimension keeps its research label and its evidence.
        self.assertEqual("evidence", payload["cohort"]["dimensions"]["age"]["basis"])


class TestGenerate(CohortApiCase):
    def test_a_batch_lands_in_the_world_and_is_recorded(self):
        before = self._row_count()
        started, _ = cohort_api.handle_post(
            "/api/cohort/generate", {"cohort_id": "rider-1", "size": 6, "seed": 3}
        )
        record = self._wait(started["job_id"])
        result = record["result"]
        self.assertEqual(6, len(result["created"]))
        self.assertEqual([], result["failed"])
        self.assertEqual(before + 6, self._row_count())

        # Every new resident has a profile block and the cohort remembers them.
        for row in result["created"]:
            self.assertIsNotNone(residents.agent_profile(row["id"]))
        self.assertEqual(sorted(result["agent_ids"]), sorted(store_mod.load("rider-1", None).agent_ids))
        history = store_mod.generations("rider-1", None)
        self.assertEqual(1, len(history))
        self.assertEqual(6, history[0]["size"])

    def test_one_bad_row_does_not_lose_the_batch(self):
        started, _ = cohort_api.handle_post(
            "/api/cohort/generate", {"cohort_id": "rider-1", "size": 3, "seed": 3}
        )
        original = residents.create_agent
        calls = {"n": 0}

        def flaky(payload):
            calls["n"] += 1
            if calls["n"] == 2:
                raise ValueError("年龄与已获学历不一致")
            return original(payload)

        with mock.patch.object(residents, "create_agent", side_effect=flaky):
            record = self._wait(started["job_id"])
        self.assertEqual(2, len(record["result"]["created"]))
        self.assertEqual(1, len(record["result"]["failed"]))
        self.assertIn("年龄与已获学历不一致", record["result"]["failed"][0]["error"])

    def test_enrichment_is_reported_per_resident(self):
        started, _ = cohort_api.handle_post(
            "/api/cohort/generate", {"cohort_id": "rider-1", "size": 2, "seed": 3, "enrich": True}
        )
        from gaworld.apps import persona_generate_api

        with mock.patch.object(
            persona_generate_api,
            "enrich_one",
            side_effect=[
                ({"id": 1, "fields": ["personality"]}, None),
                (None, {"id": 2, "error": "模型超时"}),
            ],
        ):
            record = self._wait(started["job_id"])
        self.assertEqual([1], record["result"]["enriched"])
        self.assertEqual(1, len(record["result"]["enrich_failed"]))

    def test_generate_without_a_cohort_is_refused(self):
        payload, status = cohort_api.handle_post("/api/cohort/generate", {})
        self.assertEqual(400, status)
        self.assertIn("缺少群体标识", payload["error"])


class TestResearchJob(CohortApiCase):
    def test_the_job_researches_distils_and_archives(self):
        from gaworld.persona import research as persona_research

        before = self._row_count()

        def llm(prompt: str) -> str:
            payload = STRUCTURE if "unknown_fields" in prompt else PSYCH
            return json.dumps(payload, ensure_ascii=False)

        with (
            mock.patch.object(persona_research, "default_search_fn", return_value=lambda q: list(HITS)),
            mock.patch.object(
                persona_research, "default_fetch_fn", return_value=lambda u: PAGES.get(u, ("", ""))
            ),
            mock.patch.object(cohort_api, "_llm_fn", return_value=llm),
        ):
            started, status = cohort_api.handle_post("/api/cohort/research", {"description": "杭州的外卖员"})
            self.assertEqual(202, status)
            record = self._wait(started["job_id"])

        self.assertEqual("done", record["status"])
        cohort = record["result"]["cohort"]
        self.assertEqual("外卖员", cohort["group"])
        self.assertEqual("evidence", cohort["dimensions"]["gender"]["basis"])
        self.assertTrue(store_mod.load(record["result"]["id"], None) is not None)
        # Nothing reached the world.
        self.assertEqual(before, self._row_count())

    def test_a_description_is_required(self):
        _payload, status = cohort_api.handle_post("/api/cohort/research", {"description": "  "})
        self.assertEqual(400, status)


class TestDelete(CohortApiCase):
    def test_delete_removes_the_archive_only(self):
        before = self._row_count()
        payload, status = cohort_api.handle_post("/api/cohort/delete", {"cohort_id": "rider-1"})
        self.assertEqual(200, status)
        self.assertTrue(payload["deleted"])
        self.assertIsNone(store_mod.load("rider-1", None))
        self.assertEqual(before, self._row_count())


if __name__ == "__main__":
    unittest.main()
