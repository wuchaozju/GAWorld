"""Offline integration checks for the action catalogue and location cache."""

import json
from collections import Counter
from unittest.mock import Mock

import pytest

from gaworld.kernel import build_kernel
from gaworld.llm import providers
from gaworld.plugins import builtin_plugins
from gaworld.sim import _action, _stages, action_cache
from gaworld.sim.action_cache import ActionCache, prepare_daily_actions
from gaworld.sim.resident_roster import initialize_schedule

SCHEDULE = [("07:00", "通勤"), ("08:00", "工作"), ("11:00", "工作"), ("12:00", "吃饭"), ("22:00", "睡觉")]
NEUTRAL = {"prefer": [], "avoid": []}


def config(root, **switches):
    return {
        "cognition_cache": {"enabled": True, "action_space": True, "location_bias": True, **switches},
        "memory_dir": str(root),
        "stateful": True,
        "records": {"output_dir": str(root / "records")},
    }


def resident(aid=1):
    return {"id": aid, "job": "教师", "name": "甲", "state": {}, "memory": []}


def answer(prompt, *, task, **kwargs):
    if task == "actions":
        names = prompt.split("活动列表：")[1].splitlines()[0].split(", ")
        return json.dumps({name: [name + "的具体动作"] for name in names})
    assert task == "location_actions"
    actions = json.loads(prompt.split("活动与可选动作（仅可从下列动作中选择）：")[1].split("要求：")[0])
    return json.dumps({name: {"prefer": choices[:1], "avoid": []} for name, choices in actions.items()})


@pytest.fixture
def model(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_action, "_activities_per_call", lambda: 3)
    model = Mock(side_effect=answer)
    monkeypatch.setattr(providers, "call_llm", model)
    return model


def test_daily_batch_ignores_base_and_legacy_and_reuses_across_days_and_runs(tmp_path, model, monkeypatch):
    from gaworld.memory import store

    monkeypatch.setattr(store, "MEMORY_DIR", str(tmp_path))
    store.save_agent_actions(1, {"工作": ["old"]})
    cache = ActionCache(config(tmp_path))
    schedules, actions = {}, {}
    agent = resident()
    initialize_schedule(
        agent,
        schedules,
        actions,
        stateful=True,
        cache=cache,
        generate_schedule=lambda _: [("08:00", "排练"), ("22:00", "睡觉")],
    )
    space = actions[1]
    assert list(space) and not model.called
    assert not prepare_daily_actions(agent, space, SCHEDULE, cache)
    assert model.call_count == 1
    assert "活动列表：工作, 吃饭\n" in model.call_args.args[0]
    assert space["工作"][0] == "工作的具体动作"
    assert not space["睡觉"] and not space["通勤"]
    space["工作"].clear()
    agent["memory"].append("changed")
    prepare_daily_actions(agent, space, SCHEDULE, cache)
    assert space["工作"] and model.call_count == 1
    warm = ActionCache(config(tmp_path))
    warm.ensure(agent, {}, ["工作", "吃饭"])
    assert model.call_count == 1
    warm.ensure(agent, {}, ["工作", "阅读"])
    assert "活动列表：阅读\n" in model.call_args.args[0]
    assert model.call_count == 2
    assert store.load_agent_actions(1) == {"工作": ["old"]}
    assert not _action.ensure_action_space_for_activity(agent, space, "临时拜访")
    assert model.call_count == 2


def test_profile_route_world_capacity_and_stateless_isolation(tmp_path, model, monkeypatch):
    cache, agent = ActionCache(config(tmp_path)), resident()
    monkeypatch.setattr(action_cache, "_LIMIT", 2)
    cache.ensure(agent, {}, ["工作", "买菜", "阅读"])
    assert cache.snapshot()["action_space"]["evictions"] == 1
    cache.ensure(agent, {}, ["工作"])
    cache.ensure(resident(2), {}, ["工作"])
    cache.ensure(agent | {"job": "司机"}, {}, ["工作"])
    assert model.call_count == 4
    monkeypatch.setitem(
        providers.LLM_ROUTER.routing, "agents", {"1": {"provider": "fixture", "model": "new"}}
    )
    cache.ensure(agent, {}, ["工作"])
    ActionCache(config(tmp_path / "world2")).ensure(agent, {}, ["工作"])
    assert model.call_count == 6
    saved = (tmp_path / "agent_1_action_cache.json").read_bytes()
    cfg = config(tmp_path) | {"stateful": False}
    ephemeral = ActionCache(cfg)
    ephemeral.ensure(agent, {}, ["工作"])
    ephemeral.ensure(agent, {}, ["工作"])
    assert model.call_count == 7 and (tmp_path / "agent_1_action_cache.json").read_bytes() == saved


def test_only_missing_locations_and_activities_are_requested(tmp_path, model):
    agent = resident()
    cache = ActionCache(config(tmp_path))
    space = {"工作": ["备课"], "吃饭": ["吃面"], "旧活动": ["历史活动"]}

    def bias(activity, place="家", city="地图一"):
        return cache.bias(agent, place, city, space, activity, SCHEDULE)

    first = bias("工作")
    first["工作"]["prefer"].clear()
    assert bias("工作")["工作"]["prefer"] == ["备课"]
    assert bias("吃饭")["吃饭"]["prefer"] == ["吃面"]
    assert model.call_count == 1 and "历史活动" not in model.call_args.args[0]
    space["吃饭"] = ["喝汤"]
    bias("工作")
    assert bias("吃饭")["吃饭"]["prefer"] == ["喝汤"]
    assert model.call_count == 2 and "备课" not in model.call_args.args[0]
    bias("工作", city="地图二")
    bias("工作", place="学校")
    assert model.call_count == 4
    cache = ActionCache(config(tmp_path))
    assert bias("工作")["工作"]["prefer"] == ["备课"] and model.call_count == 4
    agent["values"] = "改变"
    bias("工作")
    assert model.call_count == 5
    assert bias("工作", city="") == {}


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "{}",
        "bad",
        '{"工作":{"prefer":["不存在"],"avoid":[]}}',
        '{"工作":{"prefer":["备课"],"avoid":["备课"]}}',
        '{"工作":{"prefer":[]}}',
    ],
)
def test_neutral_is_reusable_but_bad_answers_are_retried(tmp_path, model, bad):
    model.side_effect = [bad, json.dumps({"工作": NEUTRAL})]
    c = ActionCache(config(tmp_path))
    args = resident(), "学校", "地图", {"工作": ["备课"]}, "工作", []
    assert c.bias(*args) == {}
    assert c.bias(*args) == c.bias(*args) == {"工作": NEUTRAL}
    assert model.call_count == 2
    assert c.snapshot()["location_bias"]["rejected"] == 1


@pytest.mark.parametrize("damaged", [b"{", b"\xff"])
def test_failure_filler_and_damaged_file_do_not_poison_next_attempt(tmp_path, model, monkeypatch, damaged):
    monkeypatch.setattr("gaworld.sim._fallback.record_action_fallback", Mock())
    path = tmp_path / "agent_1_action_cache.json"
    path.write_bytes(damaged)
    model.side_effect = ['{"工作":[null]}', "{}", '{"工作":["备课"]}']
    cache = ActionCache(config(tmp_path))
    space = {}
    cache.ensure(resident(), space, ["工作"])
    assert not json.loads(path.read_text())["action_space"]
    assert cache.bias(resident(), "学校", "地图", space, "工作", []) == {}
    cache.ensure(resident(), space, ["工作"])
    cache.ensure(resident(), space, ["工作"])
    assert space["工作"][0] == "备课" and model.call_count == 3


def test_backup_model_not_reused(tmp_path, model, monkeypatch):
    monkeypatch.setattr(action_cache, "primary_reply", lambda *args: False)
    cache, agent, space = ActionCache(config(tmp_path)), resident(), {}
    for _ in range(2):
        cache.ensure(agent, space, ["工作"])
        cache.bias(agent, "学校", "地图", space, "工作", [])
    assert model.call_count == 4
    assert all(v["rejected"] == 2 for v in cache.snapshot().values())


def test_candidates_alone_keep_partial_preferences_out_of_legacy_files(tmp_path, model):
    cache = ActionCache(config(tmp_path, location_bias=False))
    agent, space = resident(), _action.DeferredActions()
    agent["location_action_bias"] = {"家": {"工作": NEUTRAL}}
    cache.ensure(agent, space, ["工作"])
    for _ in range(2):
        assert _action.get_location_action_bias(agent, "家", "地图", space)["工作"]["prefer"]
    assert model.call_count == 2
    cache.ensure(agent, space, ["阅读"])
    assert "阅读" in _action.get_location_action_bias(agent, "家", "地图", space)
    assert agent["location_action_bias"] == {"家": {"工作": NEUTRAL}}
    assert set(cache.snapshot()) == {"action_space"}
    assert not json.loads((tmp_path / "agent_1_action_cache.json").read_text())["location_bias"]


def test_locations_alone_use_existing_candidates(tmp_path, model):
    cache = ActionCache(config(tmp_path, action_space=False))
    agent, space = resident(), {"工作": ["备课"]}
    assert not prepare_daily_actions(agent, space, [("08:00", "工作")], cache)
    assert not model.called
    assert cache.bias(agent, "家", "地图", space, "工作", [])["工作"]["prefer"] == ["备课"]
    assert set(cache.snapshot()) == {"location_bias"}
    assert not json.loads((tmp_path / "agent_1_action_cache.json").read_text())["action_space"]


def test_tick_still_recalls_memory_and_selects_live_actions(tmp_path, model, monkeypatch):
    ctx = build_kernel(config(tmp_path), load_entry_points=False)
    for plugin in builtin_plugins():
        if plugin.id in {"performance", "cognition_cache"}:
            ctx.registry.register(plugin)
    ctx.registry.setup_all(ctx)
    ctx.bus.emit("agents.built")
    recall = Mock(return_value={})
    choose = Mock(side_effect=[("甲", {}), ("乙", {})])
    monkeypatch.setattr(_stages, "evoke_memory", recall)
    monkeypatch.setattr(_stages, "choose_action", choose)
    scope = _stages.StepScope(
        actions={1: _action.DeferredActions()},
        hook_bus=ctx.bus,
        city_map_text="地图",
        day=1,
        time_str="09:00",
        step_minutes=30,
    )
    agent = resident()
    try:
        for expected in ("甲", "乙"):
            step = {"_activity": "临时拜访", "_resolved_location": "学校"}
            _stages._stage_select_action(agent, step, ctx, scope=scope)
            assert step["_act"] == expected
        assert recall.call_count == choose.call_count == 2
        assert Counter(c.kwargs["task"] for c in model.call_args_list) == {
            "actions": 1,
            "location_actions": 1,
        }
        ctx.bus.emit("on_simulation_end")
    finally:
        ctx.registry.teardown_all(ctx)
        ctx.recorder.close()
    report = json.loads((tmp_path / "records/performance.summary.jsonl").read_text())
    assert all(report["action_cache"][t]["hits"] == 1 for t in ("action_space", "location_bias"))


@pytest.mark.parametrize("options", [{"enabled": False}, {"action_space": False, "location_bias": False}])
def test_disabled_does_not_attach_new_cache(tmp_path, options):
    ctx = build_kernel(config(tmp_path, **options), load_entry_points=False)
    next(p for p in builtin_plugins() if p.id == "cognition_cache").setup(ctx)
    assert "action_cache" not in ctx.extras
