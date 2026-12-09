"""Resident identity and the life clock are properties of a world run."""

from copy import deepcopy

import pytest

from gaworld.kernel import build_kernel
from gaworld.plugins import builtin_plugins, validate_runtime_config
from gaworld.settings import build_default_config


def kernel(tmp_path, **overrides):
    cfg = build_default_config()
    cfg["records"] = {"output_dir": str(tmp_path)}
    cfg["resident_lifecycle"] = {"enabled": True, "annual_mortality": 0.0, **overrides}
    ctx = build_kernel(cfg, load_entry_points=False)
    plugin = next((p for p in builtin_plugins() if p.id == "resident_lifecycle"), None)
    assert plugin, "builtin lifecycle plugin missing"
    plugin.setup(ctx)
    return ctx


def settle(ctx, end, days=1):
    ctx.bus.emit("on_day_end", day=end, period_days=days, agents=ctx.agents)


def test_world_roster_birth_age_and_replay(tmp_path):
    ctx = kernel(tmp_path)
    a = {"id": 12, "age": 40, "_age_days": 363}
    ctx.bus.emit("agents.built", agents=[a])
    reg = ctx.resident_registry
    child = {"id": reg.next_id(), "name": "安", "age": 0}
    aid = reg.register_birth("house-a/delivery-1", child, 40)
    assert aid == child["id"] != 12
    assert reg.register_birth("house-a/delivery-1", {"id": reg.next_id()}, 40) == aid
    assert reg.active(40) == [a]
    assert reg.active(41) == [a, child]
    settle(ctx, 404, 404)
    assert (a["age"], child["age"]) == (42, 0)
    settle(ctx, 405)
    assert child["age"] == 1
    settle(ctx, 405)
    assert child["_age_days"] == 0
    restored = deepcopy(list(reg.residents.values()))
    reg.bind(restored)
    assert reg.births["house-a/delivery-1"] == aid
    assert reg.next_id() > max(12, aid)


def test_end_of_day_death_retires_social_targets_and_preserves_history(tmp_path):
    ctx = kernel(tmp_path, annual_mortality=1)
    a = {"id": 1, "age": 78, "name": "甲", "social_neighbors": [2], "memory": ["退休"]}
    child = {"id": 2, "age": 0, "social_neighbors": [1], "relationships": {"1": {"trust": 0.9}}}
    ctx.bus.emit("agents.built", agents=[a])
    reg = ctx.resident_registry
    reg.register_birth("birth", child, 4)
    settle(ctx, 4)
    assert reg.active(4) == [a]
    assert reg.active(5) == [child]
    assert reg.residents[1]["memory"] == ["退休"]
    assert child["social_neighbors"] == []
    assert "1" not in child["relationships"]
    assert a["resident_lifecycle"]["death_day"] == 4
    settle(ctx, 12, 8)
    assert not reg.active(13)
    assert child["resident_lifecycle"]["death_day"] == 5


def test_config_opt_in_and_dependencies():
    cfg = build_default_config()
    assert cfg.get("resident_lifecycle", {}).get("enabled") is False
    cfg["resident_lifecycle"]["enabled"] = True
    for key in ("family", "life_events", "health"):
        with pytest.raises(ValueError, match=key):
            validate_runtime_config({**cfg, key: {"enabled": False}})
    with pytest.raises(ValueError, match="annual_mortality"):
        validate_runtime_config({**cfg, "resident_lifecycle": {"enabled": True, "annual_mortality": -1}})


def test_child_id_reserves_unselected_seed_ids_and_reuses_world_seed(tmp_path):
    ctx = kernel(tmp_path)
    seed_file = tmp_path / "seed.csv"
    seed_file.write_text("id,name\n1,A\n1500005,B\n", encoding="utf-8")
    ctx.config.update(csv_path=str(seed_file), random_seed=123)
    parent = {"id": 1, "age": 30}
    ctx.bus.emit("agents.built", agents=[parent])
    reg = ctx.resident_registry
    assert reg.next_id() > 1500005
    child = {"id": reg.next_id(), "age": 0}
    reg.register_birth("B", child, 7)
    assert child["resident_lifecycle"]["world_seed"] == 123
    resumed = kernel(tmp_path)
    resumed.resident_registry.bind(deepcopy([parent, child]))
    assert resumed.resident_registry.seed == 123


def test_higher_age_and_lower_health_raise_daily_risk():
    from gaworld.population.lifecycle import daily_mortality

    def risk(age, health):
        return daily_mortality({"age": age, "state": {"phys_health": health}}, {})

    assert 0 < risk(30, 1) < risk(80, 1) < risk(80, 0.2) < 1


def test_death_ends_organization_membership_before_economic_checkpoint(tmp_path):
    from gaworld.organizations.plugin import OrganizationsPlugin

    ctx = kernel(tmp_path, annual_mortality=1)
    ctx.config.update(organizations={"enabled": True, "seeds": []}, memory_dir=str(tmp_path / "memory"))
    ctx.config["organizations"]["output_dir"] = str(tmp_path / "org")
    ctx.config["economy"]["output_dir"] = str(tmp_path / "econ")
    a = {"id": 1, "age": 52, "name": "甲"}
    ctx.set_agents([a])
    OrganizationsPlugin().setup(ctx)
    ctx.bus.emit("agents.built", agents=[a])
    state = {"economy_module": {"enabled": False}}
    ctx.bus.emit("on_simulation_start", day=1, agents=[a], extension_state=state)
    service = ctx.plugin_state("organizations")["service"]
    try:
        settle(ctx, 1)
        assert 1 not in service.agents
        assert service.store.get_meta("open_day") is None
    finally:
        service.close()


def test_queue_replay_identity_follows_restored_roster(tmp_path):
    one = kernel(tmp_path / "first")
    one.bus.emit("agents.built", agents=[{"id": 7}])
    child = {"id": 8, "age": 0}
    one.resident_registry.register_birth("a", child, 1)
    two = kernel(tmp_path / "second")
    two.bus.emit("agents.built", agents=[{"id": 7}])
    assert one.resident_registry.queue_run_id != two.resident_registry.queue_run_id
    two.resident_registry.bind([deepcopy(child)])
    assert two.resident_registry.queue_run_id == one.resident_registry.queue_run_id


def test_separate_cluster_writers_cannot_issue_ids_for_the_same_world():
    with pytest.raises(ValueError, match="cluster"):
        validate_runtime_config({"resident_lifecycle": {"enabled": True}, "cluster": {"enabled": True}})


def test_offscreen_calls_only_go_to_residents_who_can_act(tmp_path, monkeypatch):
    from gaworld.events.plugin import LifeEventsPlugin

    ctx = kernel(tmp_path)
    ctx.config["human_realism"] = {"enabled": True}
    events = LifeEventsPlugin()
    events.setup(ctx)
    contacted = []
    monkeypatch.setattr(
        events, "_maybe_inject_ghost_event", lambda sim, a, day, time: contacted.append(a["id"])
    )
    baby = {"id": 2, "resident_lifecycle": {"birth_day": 1}, "age": 1}
    ctx.bus.emit("on_day_start", day=400, agents=[{"id": 1, "age": 32}, baby])
    assert contacted == [1]
