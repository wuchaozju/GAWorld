"""Paired awake-tick scenes with no network access or writes to a resident's world."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

import generative_city_sim as sim
from gaworld.cognition.attention import interrupted_action, perception_focus
from gaworld.kernel import build_kernel
from gaworld.sim import _cognition, _stages
from gaworld.sim._schedule import format_plan_text


@pytest.fixture
def resident(monkeypatch):
    monkeypatch.setitem(sim.CONFIG, "fos_fast_mode", {})
    monkeypatch.setattr(_stages, "evoke_memory", Mock(return_value={}))
    return {
        "name": "小杨",
        "id": 7,
        "state": {"hunger": 0.9, "energy": 0.25},
        "last_action": "给家里回消息",
        "episodes": [
            {"day": 3, "time": "10:00", "final_activity": "核账", "action": "对照第三张收据"},
            {
                "day": 3,
                "time": "10:30",
                "scheduled_activity": "核账",
                "final_activity": "回消息",
                "action": "给家里回消息",
            },
        ],
    }


def scope_for_tick(enabled=True):
    ctx = build_kernel({}, load_entry_points=False)
    ctx.bus.on("perception.sections", lambda hook: "收到提问：发票还在吗？")
    return _stages.StepScope(
        day=3,
        time_str="11:00",
        schedule_map={7: [("10:00", "核账"), ("11:30", "午餐")]},
        human_realism_enabled=enabled,
        planning=Mock(return_value={"plan": "核对这张收据"}),
        reflection=sim.reflection,
        hook_bus=ctx.bus,
        news_cache=[],
        policy={"name": "试行报销新规"},
    )


def test_attention_picks_one_need_and_planning_can_weigh_the_tradeoff(resident, monkeypatch):
    llm = Mock(return_value="我还记得核到第三张了。")
    monkeypatch.setattr(_cognition._llm_providers, "call_llm", llm)
    scope = scope_for_tick()
    step = {
        "scheduled_activity": "核账",
        "policy_desc": "试行报销新规",
        "_env_context": "停电了",
        "social_context": "收到同事的消息",
    }
    before = deepcopy(resident)
    _stages._stage_perceive(resident, step, None, scope=scope)
    prompt = llm.call_args.args[0]
    for cue in ("核账", "第三张收据", "饿", "停电了", "试行报销新规", "同事的消息", "发票还在吗"):
        assert cue in prompt
    assert "累" not in prompt and "0.9" not in prompt
    assert llm.call_count == 1 and resident == before

    _stages._stage_plan(resident, step, None, scope=scope)
    schedule = scope.planning.call_args.kwargs["decision_refs"]["location_time_text"]
    assert all(cue in schedule for cue in ("第三张收据", "给家里回消息", "饿", "累", "30 分钟后"))
    assert step["_plan_text"] == "打算：核对这张收据"

    resident["state"]["hunger"] = 0.2
    _stages._stage_perceive(resident, step, None, scope=scope)
    updated = llm.call_args.args[0]
    assert "饿" not in updated and "累" in updated


def test_off_switch_and_journeys_do_not_invent_work_in_progress(resident, monkeypatch):
    llm = Mock(return_value="我在路上。")
    monkeypatch.setattr(_cognition._llm_providers, "call_llm", llm)
    step = {"scheduled_activity": "核账"}
    _stages._stage_perceive(resident, step, None, scope=scope_for_tick(enabled=False))
    assert "第三张收据" not in llm.call_args.args[0] and "饿" not in llm.call_args.args[0]
    resident["locations"] = {"destination": "车站"}
    step["_en_route"] = True
    _stages._stage_perceive(resident, step, None, scope=scope_for_tick())
    prompt = llm.call_args.args[0]
    assert "车站" in prompt and "原定核账" not in prompt and "第三张收据" not in prompt


@pytest.mark.parametrize(
    ("index", "change"),
    [
        (0, {"day": 2}),
        (0, {"time": "08:00"}),
        (0, {"time": "10:45"}),
        (0, {"action": "", "plan": "对照第三张收据"}),
        (1, {"scheduled_activity": "回消息"}),
        (1, {"final_activity": "核账"}),
        (1, {"final_activity": "午睡"}),
        (1, {"time": "11:30"}),
    ],
)
def test_do_not_invent_a_resume_point(resident, index, change):
    resident["episodes"][index].update(change)
    assert interrupted_action(resident, "核账", 3, "11:00") == ""


def test_attention_honors_the_personality_prompt_channel(resident):
    record = {"c": 3.0, "channels": ["rules"]}
    resident["ext"] = {"big_five": record}
    assert "做事方式" not in perception_focus(resident, "核账", 3, "11:00", en_route=False)
    record["channels"].append("prompt")
    assert "做事方式" in perception_focus(resident, "核账", 3, "11:00", en_route=False)


@pytest.mark.parametrize("response", ["", "bad output", "{}", '{"feeling":"很得意"}'])
def test_invalid_reflections_keep_only_what_happened(resident, monkeypatch, response):
    llm = Mock(return_value=response)
    monkeypatch.setattr(sim, "call_llm", llm)
    step = {"_outcome": "发出了申请", "_plan_struct": {"expected_outcome": "顺利获批"}}
    _stages._stage_reflect(resident, step, None, scope=scope_for_tick())
    prompt = llm.call_args.args[0]
    assert "顺利获批" in prompt and "尚待核实" in prompt
    assert step["_refl_text"] == "结果：发出了申请"
    assert step["_refl_struct"] == {"result": "发出了申请", "feeling": "", "lesson": "", "next_bias": ""}


def test_plain_and_consequential_results_are_both_possible(resident, monkeypatch):
    llm = Mock(
        side_effect=[
            '{"result":"交了表"}',
            '{"result":"退回补件","feeling":"有点烦","lesson":"需要原件","next_bias":"先去拿原件"}',
        ]
    )
    monkeypatch.setattr(sim, "call_llm", llm)
    step = {"_outcome": "交了表"}
    scope = scope_for_tick()
    _stages._stage_reflect(resident, step, None, scope=scope)
    assert step["_refl_text"] == "结果：交了表"
    step["_outcome"] = "缺原件，退回补件"
    _stages._stage_reflect(resident, step, None, scope=scope)
    assert step["_refl_text"] == "结果：退回补件；感受：有点烦；教训：需要原件；后续倾向：先去拿原件"
    assert llm.call_count == 2
    assert format_plan_text({"goal": " ", "plan": "先去拿原件", "urge": None}) == "打算：先去拿原件"
