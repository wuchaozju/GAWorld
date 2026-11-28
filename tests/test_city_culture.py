"""文化档案 —— 让同一个国家里的不同城市、让不同国家的城市，长得不一样。

背景：城市原本有三层调研（地理编码、产业知识库、居民命名）加一层地区档案
（地形气候与日常习惯），但**没有一层说「这里的人怎么相处」**。于是杭州和潮州
的居民档案里写着同一句公共事务态度，京都和伯明翰的家庭结构也一样，节日永远
是「学校放假」。

这里钉住的是第五层（``gaworld.city.culture``）的行为：

* 检索语言跟着国家走——日本的城市用日语问、德国的用德语问，而不是一律用中文
  去搜旅游博主的二手转述；
* 调研拿不到证据时不编，档案保持为空（降级而不是假装有）；
* 档案里的家庭结构建议**改户结构采样**，礼数与日常仪式**写进居民档案**，
  本地节日**进事件池**，文化段落**进每一步认知看到的背景**；
* 职场文化只落在上班的人身上，学生和退休的人不适用。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gaworld.city.agents import add_population
from gaworld.city.config import city_overrides
from gaworld.city.context import clear_cache, load_context
from gaworld.city.create import create_city, refresh_environment
from gaworld.city.culture import (
    CULTURE_FACETS,
    CultureProfile,
    build_culture,
    culture_language,
    load_culture,
    normalize_culture,
    research_culture,
    search_queries,
)
from gaworld.city.environment import build_environment
from gaworld.city.geocode import Place, offline_place
from gaworld.sim.agents_loader import parse_profile

#: A culture dossier for a Jiangnan county town — deliberately *not* what a
#: one-size-fits-all template would produce for it.
CHAOSHAN = {
    "code": "CN-GD-GZ",
    "label": "粤东侨乡",
    "summary": "宗族与生意网络密布，出海经商是本地传统。",
    "family_structure": ["宗族聚居，三代同堂是常态", "青壮年多外出经商，留守多为老人与孩子"],
    "religion": ["民间信仰与宗祠并存", "初一十五拜神，忌讳说不吉利的话"],
    "etiquette": ["见面先问吃饭没有", "做客要带伴手礼", "忌讳在门口晾衣"],
    "work_culture": ["商铺多为家族经营", "人情账算得比利润还细"],
    "public_norms": ["祠堂前不喧哗", "喜丧事要发动全家"],
    "gender_generation": ["同辈之中长兄为尊", "家中女眷操持里外"],
    "time_money": ["讲究「赚到钱要回家」", "人情往来不看时间看关系"],
    "ethnicity": ["本地人多讲潮汕话", "侨眷家庭比例高"],
    "rituals": ["初一十五上祠堂上香", "春节前三日家家大扫除"],
    "holidays": ["妈祖诞辰，港口挤满进香的人", "春节，祠堂摆流水席"],
    "identity": ["侨乡认同强，海外宗亲常回来"],
    "suggested_overrides": {
        "household": {"mean_size": 3.6, "share_multigen": 0.42, "share_single_person": 0.08}
    },
}


def stub_search(hits: list[dict[str, str]]):
    def search(_query: str) -> list[dict[str, str]]:
        return list(hits)

    return search


def stub_llm(payload: dict):
    def llm(_prompt: str) -> str:
        return json.dumps(payload, ensure_ascii=False)

    return llm


def place_in(country: str, country_code: str, name: str) -> Place:
    """A geocoded place in a given country — the culture layer branches on it."""
    base = offline_place(name)
    return Place(**{**base.to_dict(), "bbox": base.bbox, "country": country, "country_code": country_code})


class NormalizeCultureTest(unittest.TestCase):
    def test_only_the_household_knobs_survive(self):
        culture = normalize_culture(
            {
                "suggested_overrides": {
                    "household": {"mean_size": 3.6, "favourite_colour": "red"},
                    "demography": {"median_age": 41},
                }
            }
        )
        self.assertEqual({"household": {"mean_size": 3.6}}, culture.suggested_overrides)

    def test_a_string_run_becomes_a_pool(self):
        culture = normalize_culture({"rituals": "初一十五上香；年前大扫除"})
        self.assertEqual(("初一十五上香", "年前大扫除"), culture.rituals)

    def test_an_empty_dossier_is_empty(self):
        self.assertTrue(CultureProfile().is_empty)
        self.assertEqual("", CultureProfile().prompt_block())
        self.assertEqual("", CultureProfile().background())

    def test_a_dossier_without_evidence_stays_empty(self):
        # Every field empty means "we know nothing", not "we know nothing is
        # there" — the two are different and the second one is a claim.
        self.assertTrue(normalize_culture({"label": "某地"}).is_empty)

    def test_every_dimension_counts_as_evidence(self):
        # A dossier that only found, say, the ethnic composition still says
        # something true about the place — it must not be thrown away.
        for field in (
            "family_structure",
            "religion",
            "etiquette",
            "work_culture",
            "public_norms",
            "gender_generation",
            "time_money",
            "ethnicity",
            "rituals",
            "holidays",
            "identity",
        ):
            culture = normalize_culture({field: ["一条事实"]})
            self.assertFalse(culture.is_empty, field)


class ResearchLanguageTest(unittest.TestCase):
    def test_the_language_follows_the_country(self):
        self.assertEqual("zh", culture_language(place_in("中国", "cn", "临安")))
        self.assertEqual("ja", culture_language(place_in("日本", "jp", "京都")))
        self.assertEqual("de", culture_language(place_in("德国", "de", "柏林")))

    def test_an_unknown_country_falls_back_to_english(self):
        self.assertEqual("en", culture_language(place_in("某国", "xx", "某城")))
        self.assertEqual("en", culture_language(None))

    def test_a_country_name_without_a_code_still_finds_its_language(self):
        # Some place records carry only a country *name*; a Chinese city must
        # not end up researched in English because its code was missing.
        base = offline_place("临安")
        named = Place(**{**base.to_dict(), "bbox": base.bbox, "country": "中国"})
        self.assertEqual("zh", culture_language(named))

    def test_the_questions_are_asked_in_the_local_language(self):
        japanese = search_queries("京都", language="ja")
        self.assertEqual(len(CULTURE_FACETS), len(japanese))
        self.assertTrue(all("京都" in q for q in japanese))
        # A Japanese city must not be researched in Chinese: that finds
        # travel-blog summaries, not the local sources this layer needs.
        self.assertTrue(all(any("一" <= ch <= "鿿" for ch in q) for q in japanese))
        chinese = search_queries("临安", language="zh")
        self.assertNotEqual(japanese, chinese)

    def test_every_language_answers_every_facet(self):
        from gaworld.city.culture import FACET_TEMPLATES

        for language, templates in FACET_TEMPLATES.items():
            self.assertEqual(set(CULTURE_FACETS), set(templates), language)
            for query in search_queries("测试", language=language):
                self.assertNotIn("{", query)


class ResearchCultureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_search_results_and_a_model_answer_become_a_dossier(self):
        hits = [{"title": "潮汕文化", "excerpt": "宗族观念强", "url": "https://example.cn/a"}]
        culture = research_culture(
            place_in("中国", "cn", "潮州"),
            search_fn=stub_search(hits),
            llm_fn=stub_llm(CHAOSHAN),
        )
        self.assertIsNotNone(culture)
        assert culture is not None
        self.assertEqual("web", culture.source)
        self.assertEqual("粤东侨乡", culture.label)
        self.assertIn("宗族", culture.family_structure[0])
        self.assertEqual("https://example.cn/a", culture.sources[0]["url"])

    def test_the_search_asks_in_the_local_language(self):
        seen: list[str] = []

        def search(query: str) -> list[dict[str, str]]:
            seen.append(query)
            return [{"title": "x", "excerpt": "y"}]

        research_culture(
            place_in("日本", "jp", "京都"),
            search_fn=search,
            llm_fn=stub_llm(CHAOSHAN),
        )
        self.assertTrue(seen)
        self.assertTrue(all("京都" in q for q in seen))

    def test_no_search_results_means_no_dossier(self):
        # Better an empty profile than a confident invention about a real place.
        self.assertIsNone(
            research_culture(
                place_in("中国", "cn", "潮州"), search_fn=stub_search([]), llm_fn=stub_llm(CHAOSHAN)
            )
        )

    def test_a_failed_model_call_means_no_dossier(self):
        def llm(_prompt: str) -> str:
            raise RuntimeError("no model configured")

        self.assertIsNone(
            research_culture(
                place_in("中国", "cn", "潮州"),
                search_fn=stub_search([{"title": "x", "excerpt": "y"}]),
                llm_fn=llm,
            )
        )

    def test_a_failed_research_leaves_the_bundle_without_a_dossier(self):
        city = create_city("测试镇", offline=True, scale="small", root=self.root)
        culture = build_culture(
            city,
            place_in("中国", "cn", "测试镇"),
            search_fn=stub_search([]),
            llm_fn=stub_llm(CHAOSHAN),
        )
        self.assertTrue(culture.is_empty)
        actions = [entry.get("action") for entry in city.manifest.get("history", [])]
        self.assertIn("culture.empty", actions)


class EnvironmentFromCultureTest(unittest.TestCase):
    def setUp(self):
        self.culture = normalize_culture(CHAOSHAN)
        self.place = offline_place("潮州")

    def test_the_local_festivals_join_the_event_pool(self):
        env = build_environment(self.place, culture=self.culture)
        social = env["environment"]["social_events"]
        self.assertTrue(any("妈祖诞辰" in item for item in social))
        # …and the generic ones stay: the band list is still plausible.
        self.assertTrue(any("学校放假" in item for item in social))

    def test_without_a_dossier_the_band_behaviour_is_unchanged(self):
        env = build_environment(self.place)
        self.assertNotIn("妈祖诞辰，港口挤满进香的人", env["environment"]["social_events"])

    def test_the_generator_context_carries_the_festivals(self):
        env = build_environment(self.place, culture=self.culture)
        description = env["external_environment"]["generator"]["description"]
        self.assertIn("妈祖诞辰", description)


class CityBackgroundTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.city = create_city("测试镇", offline=True, scale="small", root=self.root)
        build_culture(
            self.city,
            place_in("中国", "cn", "测试镇"),
            search_fn=stub_search([{"title": "x", "excerpt": "y", "url": "https://example.cn"}]),
            llm_fn=stub_llm(CHAOSHAN),
        )
        self.city.save()

    def test_the_culture_paragraph_reaches_the_background_prompt(self):
        # Every cognition prompt starts with this string, so it is the one
        # place a resident can learn what their town's manners are.
        patch = city_overrides(self.city.slug, self.root)
        background = patch.get("background", "")
        self.assertIn("宗族聚居", background)
        self.assertIn("见面先问吃饭没有", background)

    def test_the_culture_reaches_the_prompt_block_and_the_rag(self):
        clear_cache()
        context = load_context({"city": self.city.slug}, root=self.root)
        self.assertIn("礼数", context.prompt_block())
        self.assertTrue(any("本地家庭" in chunk for chunk in context.rag_chunks()))

    def test_rebuilding_the_environment_picks_up_the_new_dossier(self):
        refresh_environment(self.city, culture=normalize_culture(CHAOSHAN))
        payload = json.loads(self.city.environment_path.read_text(encoding="utf-8"))
        self.assertTrue(any("妈祖诞辰" in item for item in payload["environment"]["social_events"]))


class ResidentFromCultureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.city = create_city("测试镇", offline=True, scale="small", root=self.root)
        build_culture(
            self.city,
            place_in("中国", "cn", "测试镇"),
            search_fn=stub_search([{"title": "x", "excerpt": "y"}]),
            llm_fn=stub_llm(CHAOSHAN),
        )
        self.city.save()

    def test_the_family_structure_reaches_the_sampler(self):
        # Three generations under one roof is a cultural fact before it is a
        # demographic one: it changes who lives with whom.
        add_population(self.city, size=120, seed=3)
        manifest = json.loads((self.city.directory / "population_manifest.json").read_text(encoding="utf-8"))
        household = manifest["spec"]["household"]
        self.assertEqual(3.6, household["mean_size"])
        self.assertEqual(0.42, household["share_multigen"])

    def test_residents_describe_their_days_in_local_terms(self):
        add_population(self.city, size=60, seed=3)
        text = self.city.profiles_md_path.read_text(encoding="utf-8")
        self.assertIn("上祠堂上香", text)
        # …and the profile still parses: the daily-life line is prose, but
        # the 基础信息 contract must not have moved.
        block = text.split("## Profile ")[1]
        parsed = parse_profile("## Profile " + block)
        self.assertIn("日常", parsed["daily_life"])

    def test_the_local_manners_reach_the_values_line(self):
        add_population(self.city, size=40, seed=3)
        text = self.city.profiles_md_path.read_text(encoding="utf-8")
        self.assertIn(CHAOSHAN["etiquette"][0], text)
        # The manners land as their own clause, not blended into the folk
        # traits: "日常相处讲究…、本地认同是…" reads; one mashed sentence
        # ("受…讲究…影响") does not.
        self.assertIn("日常相处讲究", text)
        self.assertIn("本地认同是", text)

    def test_work_culture_never_lands_on_a_child(self):
        # "商铺多为家族经营" on an eight-year-old is the kind of detail that
        # makes a whole simulation look fabricated.
        add_population(self.city, size=200, seed=3)
        text = self.city.profiles_md_path.read_text(encoding="utf-8")
        for block in text.split("## Profile ")[1:]:
            lines = {line.split("**")[1]: line for line in block.splitlines() if line.startswith("**")}
            age = int(lines["基础信息"].split("，")[1].replace("岁", ""))
            daily = lines["日常生活与生活习惯"]
            if age < 18:
                self.assertNotIn("商铺多为家族经营", daily)


class CultureApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.city = create_city("测试镇", offline=True, scale="small", root=self.root)
        build_culture(
            self.city,
            place_in("中国", "cn", "测试镇"),
            search_fn=stub_search([{"title": "x", "excerpt": "y"}]),
            llm_fn=stub_llm(CHAOSHAN),
        )
        self.city.save()

    def test_the_panel_endpoint_returns_the_dossier_and_its_channels(self):
        from gaworld.apps.city_api import culture as culture_endpoint

        # The panel resolves cities against the project root, so a bundle
        # outside it is addressed by its directory.
        payload = culture_endpoint(str(self.city.directory))
        self.assertFalse(payload["empty"])
        self.assertIn("宗族", payload["channels"]["background"])
        self.assertTrue(payload["channels"]["events"]["social"])

    def test_the_dossier_round_trips_through_the_bundle(self):
        self.assertTrue(self.city.culture_path.exists())
        reloaded = load_culture(self.city)
        self.assertEqual("粤东侨乡", reloaded.label)
        self.assertEqual(2, len(reloaded.rituals))


if __name__ == "__main__":
    unittest.main()
