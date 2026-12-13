"""A reviewed population belongs to its job. Appending it cannot resample or replace residents."""

from __future__ import annotations

import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from gaworld.accounts.context import USER, WORLD
from gaworld.apps import city_api, population_api, world_paths
from gaworld.city import bundle
from gaworld.city.agents import add_agent, city_districts
from gaworld.city.create import create_city
from gaworld.interview.roster import load_population, profile_block
from gaworld.sim.agents_loader import parse_profile

ROUTE = "/api/city/population"


@pytest.fixture
def town(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(city_api, "DASHBOARD_CONFIG", tmp_path / "dashboard_config.json")
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(world_paths, "DASHBOARD_CONFIG_PATH", str(city_api.DASHBOARD_CONFIG))
    monkeypatch.setattr(population_api, "_JOBS", {})
    monkeypatch.setattr(population_api, "_LAST_POPULATION", {})
    monkeypatch.setattr(population_api, "_SCOPED_POPULATIONS", {})
    monkeypatch.setattr(population_api.ownership, "spawn", lambda work, **kwargs: work())
    # Deliberately share the store across simulated scopes to exercise access checks.
    monkeypatch.setattr(population_api.job_store, "root", lambda: tmp_path / "jobs")
    user, world = USER.set(None), WORLD.set(None)
    try:
        yield create_city("示例镇", offline=True, scale="tiny", root=tmp_path)
    finally:
        USER.reset(user)
        WORLD.reset(world)


def generate(size=24, seed=3, *, write=False):
    job_id = population_api.start_population_job({"spec": {"size": size, "seed": seed}, "write": write})[
        "job_id"
    ]
    record = population_api.job_status(job_id)
    assert record["status"] == "done", record
    assert record["result"]["ok"]
    return job_id


def submit(town, job_id, **extra):
    return city_api.handle_post(ROUTE, {"city": town.slug, "population_job_id": job_id, **extra})


def test_exact_reviewed_job_is_appended_and_exported_after_another_generation(town):
    add_agent(town, name="原居民", age=35)
    old = load_population(town.slug)
    first = generate()
    reviewed = population_api.job_status(first)["result"]["people"]
    source = population_api.generated_population(first)
    second = generate(31, 7)
    population_api._JOBS.clear()
    reply, status = submit(town, first)
    assert status == 200, reply
    assert reply["population"] == {
        "population_job_id": first,
        "added": 24,
        "rehomed": 24,
        "total": 25,
        "duplicate": False,
    }
    assert reply["city"]["population"] == 25
    assert city_api.detail(town.slug)["population"] == 25
    assert not city_api.DASHBOARD_CONFIG.exists()
    people = load_population(town.slug)
    assert people[:1] == old
    homes = {}
    for actual, expected, person in zip(people[1:], reviewed, source.people, strict=True):
        assert actual["id"] == expected["id"] + 1
        for key in ("name", "gender", "age", "job", "state", "education", "student_status"):
            assert actual[key] == expected[key]
        assert actual["residence"].split("·")[0] in city_districts(town)
        assert actual["residence"] == homes.setdefault(person.household_id, actual["residence"])
        profile = parse_profile(profile_block(town.slug, actual["id"]))
        assert profile["name"] == expected["name"]
        assert profile["living"] == actual["residence"]

    for fmt in ("csv", "json", "md"):
        exported, status = population_api.handle_get(
            "/api/population/export", {"population_job_id": [first], "format": [fmt]}
        )
        assert status == 200 and exported["population_job_id"] == first
        if fmt == "json":
            assert json.loads(exported["content"])["counts"]["people"] == 24
        elif fmt == "csv":
            rows = list(csv.DictReader(exported["content"].splitlines()))
            assert [r["residence"] for r in rows] == [p["residence"] for p in reviewed]
        else:
            assert exported["content"].count("## Profile ") == 24
    assert population_api.handle_get("/api/population/last")[0] == {"count": 31, "job_id": second}


def test_retries_append_once_per_destination_under_concurrency_and_after_restart(town, tmp_path):
    job_id = generate()
    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(lambda _: submit(town, job_id), range(4)))
    assert all(status == 200 for _, status in replies)
    assert sorted(reply["population"]["added"] for reply, _ in replies) == [0, 0, 0, 24]
    assert len(load_population(town.slug)) == 24
    population_api._JOBS.clear()
    population_api._LAST_POPULATION.clear()
    reply, status = submit(town, job_id)
    assert status == 200 and reply["population"]["duplicate"]
    assert reply["population"]["total"] == 24
    history = [
        event for event in city_api.detail(town.slug)["history"] if event["action"] == "population.import"
    ]
    assert len(history) == 1 and history[0]["population_job_id"] == job_id
    other = create_city("另一镇", offline=True, scale="tiny", root=tmp_path)
    assert submit(other, job_id)[0]["population"]["added"] == 24


def test_save_or_regenerate_cannot_duplicate_people_until_the_roster_is_replaced(town):
    first = generate()
    assert submit(town, first)[0]["population"]["added"] == 24
    saved = generate(write=True)
    regenerated = generate()
    assert len({first, saved, regenerated}) == 3
    assert submit(town, generate(seed=7))[0]["population"]["total"] == 48
    for job_id in (saved, regenerated):
        reply, status = submit(town, job_id)
        assert status == 200 and reply["population"]["duplicate"]
        assert reply["population"]["added"] == 0 and reply["population"]["total"] == 48

    replacement = {"city": town.slug, "size": 20, "seed": 9, "replace": True}
    assert city_api.handle_post(ROUTE, replacement)[0]["population"]["total"] == 20
    assert submit(town, first)[0]["population"]["total"] == 44
    assert submit(town, saved)[0]["population"]["duplicate"]
    assert len(load_population(town.slug)) == 44


def test_import_rechecks_world_permission_with_the_exact_sample_size(town, monkeypatch):
    job_id = generate()
    sizes = []

    def deny(size=None):
        sizes.append(size)
        raise PermissionError("只读世界")

    monkeypatch.setattr(population_api.population_scope, "require_write", deny)
    assert submit(town, job_id)[1] == 403
    assert sizes == [24] and not town.state_csv_path.exists()


def test_reject_invalid_inputs_and_unavailable_source_without_falling_back_to_last(town):
    job_id = generate()
    for patch in ({"replace": True}, {"size": 24}, {"seed": 3}, {"city": ""}, {"city": str(town.directory)}):
        assert submit(town, job_id, **patch)[1] in {400, 404}
    for bad_id in ("", "missing", "pop-00000000", None):
        assert submit(town, bad_id)[1] == 400
    assert population_api.handle_get("/api/population/export", {"population_job_id": ["", job_id]})[1] == 400
    source = population_api.job_store.root() / f"{job_id}.population.json"
    source.unlink()
    assert submit(town, job_id)[1] == 400
    assert population_api.handle_get("/api/population/export", {"population_job_id": [job_id]})[1] == 400
    assert not town.state_csv_path.exists()


def test_incomplete_or_failed_jobs_cannot_supply_an_import(town):
    job_id = generate()
    store = population_api.job_store
    record = store.load(job_id, result=False)
    for change in ({"status": "running"}, {"kind": "group"}):
        store.save({**record, **change})
        assert submit(town, job_id)[1] == 400
    store.save(record)
    artifact = store.root() / f"{job_id}.population.json"
    sample = json.loads(artifact.read_text())
    sample["findings"].append({"level": "error", "code": "invalid", "message": "未通过校验"})
    artifact.write_text(json.dumps(sample))
    assert submit(town, job_id)[1] == 400
    assert not town.state_csv_path.exists()


def test_mismatched_roster_is_preserved_instead_of_assigning_a_duplicate_id(town):
    add_agent(town, name="原居民", age=35)
    text = town.profiles_md_path.read_text().replace("## Profile 01", "## Profile 02")
    town.profiles_md_path.write_text(text)
    before = town.state_csv_path.read_bytes()
    assert submit(town, generate())[1] == 400
    assert town.state_csv_path.read_bytes() == before
    assert town.profiles_md_path.read_text() == text


def test_owner_and_world_must_match_even_if_the_destination_is_writable(town):
    USER.set({"id": 1, "role": "admin"})
    WORLD.set({"id": "world-a", "owner_id": 1})
    job_id = generate()
    for user, world in ((1, "world-b"), (2, "world-a")):
        USER.set({"id": user, "role": "admin"})
        WORLD.set({"id": world, "owner_id": user})
        assert submit(town, job_id)[1] == 400
        assert population_api.handle_get("/api/population/export", {"population_job_id": [job_id]})[1] == 400
    assert not town.state_csv_path.exists()


def test_failed_publish_restores_existing_files_and_allows_a_retry(town, monkeypatch):
    add_agent(town, name="原居民", age=35)
    job_id = generate()
    paths = [town.state_csv_path, town.profiles_md_path, town.manifest_path]
    before = [path.read_bytes() for path in paths]
    original = Path.replace

    def fail_manifest(source, target):
        if target == town.manifest_path:
            raise OSError("simulated write failure")
        return original(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_manifest)
        assert submit(town, job_id)[1] == 500
    assert [path.read_bytes() for path in paths] == before
    assert submit(town, job_id)[0]["population"]["total"] == 25


def test_http_city_permissions_match_overview_and_world_scope(town, tmp_path):
    from tests import test_accounts as support

    other = create_city("另一镇", offline=True, scale="tiny", root=tmp_path)
    host = support.HttpTest()
    host.setUp()
    try:
        store = support._store(host.tmp.name)
        user = store.create_user("alice", support.PASSWORD, can_create_city=True)
        store.set_city_owner(town.slug, user["id"])
        world = store.create_world(user["id"], "测试世界")
        cookie = host._login("alice")
        response, _ = host._req("POST", "/api/worlds/select", {"id": world["id"]}, cookie=cookie)
        assert response.status == 200
        cookie += "; " + response.getheader("Set-Cookie").split(";", 1)[0]
        _, overview = host._req("GET", "/api/city/overview", cookie=cookie)
        assert overview["population_import"]
        assert {item["slug"] for item in overview["cities"] if item["can_populate"]} == {town.slug}
        response, started = host._req(
            "POST", "/api/population/generate", {"spec": {"size": 24}}, cookie=cookie
        )
        assert response.status == 202, started
        for target, expected in ((other.slug, 403), (town.slug, 200)):
            payload = {"city": target, "population_job_id": started["job_id"]}
            response, result = host._req("POST", ROUTE, payload, cookie=cookie)
            assert response.status == expected, result
        assert not other.state_csv_path.exists()
        assert len(load_population(town.slug)) == 24
    finally:
        host.tearDown()
