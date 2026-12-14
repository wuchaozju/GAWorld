"""Country membership and national transfer standards across isolated city runs."""

import json

import pytest

from gaworld.city.bundle import CityBundle, city_root, new_manifest
from gaworld.city.config import apply_city
from gaworld.economy.plugin import EconomyPlugin
from gaworld.kernel import build_kernel
from gaworld.public_sector.plugin import PublicSectorPlugin
from gaworld.settings.public_sector import public_sector_settings


def city(root, slug, population, code=""):
    place = {"country_code": code, "country": "中国" if code else ""}
    bundle = CityBundle(
        city_root(root) / slug,
        new_manifest(slug=slug, name=slug, display_name=slug, place=place, scale="small"),
    )
    bundle.manifest["population"]["count"] = population
    bundle.save()
    return bundle


def test_old_cities_group_by_code_and_manual_assignment_survives_reload(tmp_path):
    from gaworld.country import registry

    city(tmp_path, "绍兴", 3, "cn")
    city(tmp_path, "杭州", 2, "CN")
    city(tmp_path, "海港", 4)
    initial = registry.overview(tmp_path)
    assert [(c["id"], c["population"]) for c in initial["countries"]] == [("CN", 5)]
    assert [c["slug"] for c in initial["unassigned"]] == ["海港"]
    country = registry.create(tmp_path, "群岛国")
    registry.assign(tmp_path, "海港", country["id"])
    registry.assign(tmp_path, "杭州", country["id"])
    by_id = {c["id"]: c for c in registry.overview(tmp_path)["countries"]}
    assert by_id[country["id"]]["population"] == 6
    assert by_id["CN"]["population"] == 3
    registry.assign(tmp_path, "杭州", None)
    assert registry.overview(tmp_path)["countries"][0]["population"] == 5
    with pytest.raises(ValueError):
        registry.assign(tmp_path, "../海港", "CN")
    with pytest.raises(ValueError):
        registry.assign(tmp_path, "杭州", "missing")


def test_rates_are_versioned_and_retries_are_idempotent(tmp_path):
    from gaworld.country import registry

    city(tmp_path, "甲", 1, "cn")
    args = (tmp_path, "CN", "basic_income_daily")
    assert registry.publish(*args, 30)["revision"] == 1
    assert registry.publish(*args, 30)["revision"] == 1
    pinned = apply_city({"city": "甲"}, tmp_path)["country"]
    assert registry.publish(*args, 50)["revision"] == 2
    for invalid in [True, -1, float("inf"), 10001, "oops"]:
        with pytest.raises(ValueError):
            registry.publish(*args, invalid)
    assert registry.publish(*args, None)["revision"] == 3
    assert pinned["standards"] == [{"lever": "basic_income_daily", "daily": 30}]
    assert apply_city({"city": "甲"}, tmp_path)["country"]["standards"] == []


def test_two_member_cities_settle_and_an_outside_city_does_not(tmp_path):
    from gaworld.country import registry

    for slug in ("甲", "乙", "丙"):
        city(tmp_path, slug, 1, "" if slug == "丙" else "cn")
    registry.publish(tmp_path, "CN", "basic_income_daily", 35)
    for slug, local, expected in [("甲", 0, 35), ("乙", 50, 50), ("丙", 0, 0)]:
        cfg = apply_city({"city": slug, **public_sector_settings()}, tmp_path)
        config = cfg["public_sector"]
        config["governments"]["baseline"]["policies"]["basic_income_daily"] = local
        output = tmp_path / "runs" / slug
        cfg.update(
            stateful=False,
            memory_dir=str(output / "memory"),
            log_dir=str(output / "logs"),
            records={"output_dir": str(output / "records")},
            economy={"enabled": True, "output_dir": str(output / "economy"), "shocks": {"enabled": False}},
        )
        ctx = build_kernel(cfg, load_entry_points=False)
        EconomyPlugin().setup(ctx)
        PublicSectorPlugin().setup(ctx)
        agent = {"id": 1, "name": "A", "job": "研究员", "age": 35, "state": {}}
        ctx.set_agents([agent])
        hook = {"config": cfg, "agents": [agent], "extension_state": {}, "daily_logs": {1: ""}}
        ctx.bus.emit("on_simulation_start", **hook)
        old_income = agent["economy"]["lifetime_income"]
        ctx.bus.emit("on_day_start", day=1, **hook)
        ctx.bus.emit("on_day_end", day=1, period_days=3, **hook)
        assert agent["economy"]["lifetime_income"] - old_income == expected * 3
        ctx.recorder.close()
        path = output / "records" / "public_sector.daily.jsonl"
        if expected:
            receipt = json.loads(path.read_text().splitlines()[-1])
            assert receipt["country"]["id"] == "CN"
            assert receipt["country"]["revision"] == 1
            assert receipt["recipients"]["basic_income_daily"] == 1
            assert receipt["transfers"]["basic_income_daily"] == expected * 3
        else:
            assert not path.exists()


def test_api_permissions_and_scoped_settlement(tmp_path, monkeypatch):
    from gaworld.accounts import context, policy
    from gaworld.apps import routes, world_paths
    from gaworld.country import registry

    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    city(tmp_path, "甲", 8, "cn")
    city(tmp_path, "乙", 5, "cn")
    policy_url = "/api/countries/policy"
    assert policy.required("POST", policy_url) == "admin"
    assert policy.required("POST", "/api/countries/assign") == "admin"
    assert policy.required("GET", "/api/countries") == "member"
    response, status = routes.dispatch_post("/api/countries", {"name": "群岛国"})
    assert status == 200 and response["id"]
    assert routes.dispatch_post("/api/countries/assign", {"city": "乙", "country": "CN"})[1] == 200
    assert routes.dispatch_post(policy_url, {"country": "CN", "lever": "basic_income_daily"})[1] == 400
    assert routes.dispatch_post(policy_url, {"country": [], "lever": {}})[1] == 400
    assert (
        routes.dispatch_post(policy_url, {"country": "CN", "lever": "basic_income_daily", "daily": 9})[1]
        == 200
    )
    country = registry.snapshot(tmp_path, city(tmp_path, "甲", 8, "cn"))
    receipt = {
        "country": country,
        "day": 4,
        "period_days": 1,
        "economy_enabled": True,
        "run": "a",
        "recipients": {"basic_income_daily": 1},
        "transfers": {"basic_income_daily": 9},
    }
    shared = tmp_path / "output/cities/甲/records/public_sector.daily.jsonl"
    shared.parent.mkdir(parents=True)
    shared.write_text(json.dumps(receipt) + "\n")
    result, status = routes.dispatch_get("/api/countries", {})
    assert status == 200
    members = {c["slug"]: c for c in result["countries"][0]["cities"]}
    assert members["甲"]["settlement"]["transfers"]["basic_income_daily"] == 9
    assert members["乙"]["settlement"] is None
    token = context.WORLD.set({"id": "w12345678", "city": "甲"})
    user = context.USER.set({"role": "member"})
    try:
        private = tmp_path / "output/worlds/w12345678/records/public_sector.daily.jsonl"
        private.parent.mkdir(parents=True)
        private.write_text(json.dumps({**receipt, "day": 7}) + "\n")
        result, _ = routes.dispatch_get("/api/countries", {})
        members = {c["slug"]: c for c in result["countries"][0]["cities"]}
        assert members["甲"]["settlement"]["day"] == 7
        assert members["乙"]["settlement"] is None
        assert result["can_manage"] is False
    finally:
        context.WORLD.reset(token)
        context.USER.reset(user)


def test_default_roster_can_be_assigned_and_cleared(tmp_path):
    from gaworld.country import registry

    seed = tmp_path / "data/hangzhou_agents_state_init.csv"
    seed.parent.mkdir()
    seed.write_text("id,name\n1,A\n2,B\n", encoding="utf-8-sig")
    country = registry.create(tmp_path, "群岛国")
    registry.assign(tmp_path, "", country["id"])
    registry.publish(tmp_path, country["id"], "pension_daily", 20)
    assert registry.overview(tmp_path)["countries"][0]["population"] == 2
    assert apply_city({}, tmp_path)["country"]["standards"] == [{"lever": "pension_daily", "daily": 20}]
    registry.assign(tmp_path, "", None)
    assert not apply_city({}, tmp_path).get("country")


def test_distinct_concurrent_policy_updates_keep_both_programs(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from gaworld.country import registry

    city(tmp_path, "甲", 2, "cn")
    with ThreadPoolExecutor(2) as pool:
        futures = [
            pool.submit(registry.publish, tmp_path, "CN", key, 8)
            for key in ("pension_daily", "basic_income_daily")
        ]
        for future in futures:
            future.result()
    current = registry.overview(tmp_path)["countries"][0]
    assert current["revision"] == 2
    assert len(current["standards"]) == 2


def test_city_and_cluster_keep_same_standard_for_an_entire_run(tmp_path, monkeypatch):
    from gaworld.apps import cluster_api, world_paths
    from gaworld.cluster import bundle, hub

    world_id = "w12222222"
    base = tmp_path / "output/worlds" / world_id / "seed"
    base.mkdir(parents=True)
    (base / "agents.csv").touch()
    (base / "profiles.md").touch()
    live = {
        "agent_ids": [1, 2],
        "country": {
            "id": "CN",
            "revision": 1,
            "city": "",
            "standards": [{"lever": "pension_daily", "daily": 5}],
        },
    }
    monkeypatch.setattr(cluster_api, "_repo", lambda: str(tmp_path))
    monkeypatch.setattr(world_paths, "effective_config", lambda: live)
    node, _ = cluster_api.nodes.add(str(tmp_path), world_id, "test node", [2], {1, 2})
    try:
        launch = cluster_api.hub_overrides(world_id, "http://hub")
        assert hub.get(world_id).plan == {"hub": [1], node["id"]: [2]}
        assert launch["country"]["revision"] == 1
        live["country"] = {**live["country"], "revision": 2}
        package = cluster_api.world_bundle({"id": world_id})
        assert bundle.extract(package, str(tmp_path / "node"))["settings"]["country"] == launch["country"]
    finally:
        hub.get(world_id).end_run()


def test_switching_mutable_config_to_default_clears_foreign_law(tmp_path):
    from gaworld.country import registry

    city(tmp_path, "甲", 1, "cn")
    registry.publish(tmp_path, "CN", "basic_income_daily", 35)
    config = apply_city({"city": "甲"}, tmp_path)
    config["city"] = ""
    apply_city(config, tmp_path)
    assert not (config.get("country") or {}).get("standards")
