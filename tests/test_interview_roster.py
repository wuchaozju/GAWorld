"""Interview roster reads each population once, including when selecting specific cities."""

import csv
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import pytest

from gaworld import worlds
from gaworld.accounts.context import WORLD
from gaworld.city import bundle
from gaworld.interview import roster
from gaworld.interview.local import CityInterviewer
from gaworld.interview.session import _child_env
from gaworld.settings import CONFIG
from gaworld.worlds import paths


@pytest.fixture
def cities(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(roster, "PROJECT_ROOT", tmp_path)
    monkeypatch.setitem(CONFIG, "csv_path", str(tmp_path / "agents.csv"))
    monkeypatch.setitem(CONFIG, "md_path", str(tmp_path / "profiles.md"))
    for slug in ("", "east", "empty", "west"):
        directory = bundle.city_root() / slug if slug else tmp_path
        if slug:
            directory.mkdir(parents=True)
            (directory / "city.json").write_text("{}", encoding="utf-8")
        if slug == "empty":
            continue
        (directory / "agents.csv").write_text(
            "id,name,age,residence,job\n"
            "1,林青,24,东区·公寓,\n"
            "invalid,坏记录,33,,\n"
            "2,陈雨,30,西区·小区,编辑\n",
            encoding="utf-8-sig",
        )
        (directory / "profiles.md").write_text(
            "## Profile 01｜林青\n**职业与工作节奏**：教师\n## Profile 02｜陈雨\n**职业与工作节奏**：主编\n",
            encoding="utf-8",
        )
    return tmp_path


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        (None, ["", "east", "empty", "west"]),
        ([""], [""]),
        (["west", "unknown", "east", "west"], ["west", "east", "west"]),
    ],
)
def test_roster_reads_each_csv_once_and_profiles_only_for_selected_cities(
    cities, requested, expected, monkeypatch
):
    reads = Counter()
    read_text = Path.read_text

    def tracked_read(path, *args, **kwargs):
        if path.name == "profiles.md":
            reads["" if path.parent == cities else path.parent.name] += 1
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", tracked_read)
    with patch.object(csv, "DictReader", wraps=csv.DictReader) as reader:
        result = roster.roster(requested, axes=["district"])
    assert reader.call_count == 3
    assert reads == Counter(set(expected) - {"empty"})
    assert [(c["slug"], c["count"]) for c in result["cities"]] == [
        ("", 2),
        ("east", 2),
        ("empty", 0),
        ("west", 2),
    ]
    assert [g["slug"] for g in result["groups"]] == expected
    for group in result["groups"]:
        if group["slug"] == "empty":
            assert not group["agents"] and not group["cohorts"]
            continue
        assert [a["job"] for a in group["agents"]] == ["教师", "编辑"]
        assert [a["district"] for a in group["agents"]] == ["东区", "西区"]
        cohorts = roster.cohort_respondents(group["slug"], axes=["district"])
        assert group["cohorts"] == [cohort.to_dict() for cohort in cohorts]


def test_catalogue_reads_current_counts_without_loading_profiles(cities, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("unselected cities do not need profile processing")

    monkeypatch.setattr(roster, "_population_from_paths", unexpected)
    assert roster.city_catalogue()[0]["count"] == 2
    with (cities / "agents.csv").open("a", encoding="utf-8") as handle:
        handle.write("3,李明,24,,\n")
    assert roster.city_catalogue()[0]["count"] == 3


@pytest.fixture
def personal_worlds(cities, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", str(cities))
    monkeypatch.delenv("GAWORLD_CONFIG_OVERRIDES", raising=False)
    (bundle.city_root() / "east" / "city.json").write_text('{"display_name": "东城"}', encoding="utf-8")
    for world_id, name in (("w11111111", "小林"), ("w22222222", "小陈"), ("w33333333", "")):
        state, profile = (cities / p for p in worlds.seed_paths(world_id))
        state.parent.mkdir(parents=True)
        Path(worlds.config_path(str(cities), world_id)).write_text('{"city":"east"}', encoding="utf-8")
        if not name:
            continue
        state.write_text(f"id,name,age\n8,{name},28\n", encoding="utf-8-sig")
        profile.write_text(f"## Profile 08｜{name}\n**职业与工作节奏**：{name}的职业\n", encoding="utf-8")
    return cities


def test_picker_matches_child_for_each_world_without_duplicating_the_active_city(personal_worlds):
    for world_id, name in (("w11111111", "小林"), ("w22222222", "小陈")):
        token = WORLD.set({"id": world_id})
        try:
            result = roster.roster()
            assert [(c["slug"], c["count"]) for c in result["cities"]] == [("", 1), ("empty", 0), ("west", 2)]
            assert result["cities"][0]["world_city"] == "东城"
            assert [g["slug"] for g in result["groups"]] == ["", "empty", "west"]
            assert result["groups"][-1]["agents"][0]["name"] == "林青"
            assert [g["slug"] for g in roster.roster(["east", ""])["groups"]] == [""]
            for slug in ("", "east"):
                group = roster.roster([slug])["groups"][0]
                assert group["slug"] == slug
                assert group["world_city"] == "东城"
                assert [p["name"] for p in group["agents"]] == [name]
                assert group["agents"][0]["job"] == f"{name}的职业"
                assert group["cohorts"][0]["members"] == [8]
                child = json.loads(_child_env(slug)["GAWORLD_CONFIG_OVERRIDES"])
                assert (child["csv_path"], child["md_path"]) == worlds.seed_paths(world_id)
            assert "csv_path" not in json.loads(_child_env("west")["GAWORLD_CONFIG_OVERRIDES"])
            # The shared catalogue is used separately by the city and forecast dashboards.
            assert roster.city_catalogue()[0]["count"] == 2
        finally:
            WORLD.reset(token)
    assert roster.roster(["east"])["groups"][0]["agents"][0]["name"] == "林青"


def test_cohort_interviewer_uses_same_seed_as_individuals_in_child(personal_worlds, monkeypatch):
    token = WORLD.set({"id": "w11111111"})
    try:
        child = json.loads(_child_env("east")["GAWORLD_CONFIG_OVERRIDES"])
    finally:
        WORLD.reset(token)
    # The new process receives paths, without the parent's request context.
    for key in ("city", "csv_path", "md_path"):
        monkeypatch.setitem(CONFIG, key, child[key])
    assert [p["name"] for p in CityInterviewer().population()] == ["小林"]


def test_missing_world_seed_does_not_fall_back_to_public_bundle(personal_worlds):
    token = WORLD.set({"id": "w33333333"})
    try:
        for slug in ("", "east"):
            group = roster.roster([slug])["groups"][0]
            assert group["agents"] == group["cohorts"] == []
    finally:
        WORLD.reset(token)


def test_unbound_world_keeps_the_other_cities_visible(personal_worlds):
    config = Path(worlds.config_path(str(personal_worlds), "w11111111"))
    config.write_text('{"city": ""}', encoding="utf-8")
    token = WORLD.set({"id": "w11111111"})
    try:
        groups = roster.roster()["groups"]
        assert [g["slug"] for g in groups] == ["", "east", "empty", "west"]
        assert groups[0]["agents"][0]["name"] == "小林"
        assert groups[1]["agents"][0]["name"] == "林青"
    finally:
        WORLD.reset(token)
