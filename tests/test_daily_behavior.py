"""Reproducible behavioural checks for the stepped simulation."""

import random
from copy import deepcopy
from unittest.mock import Mock

import pytest

from gaworld.behavior.activities import is_sleep_activity, meal_taken
from gaworld.behavior.dynamic import (
    detect_co_located_agents,
    evaluate_step_dynamics,
    generate_environment_interrupts,
    generate_local_physical_interrupts,
)
from gaworld.cognition.realism import advance_needs, update_needs
from gaworld.core.clock import minutes_to_time_str
from gaworld.sim import _stages, _step


def resident(**needs):
    return {
        "id": 1,
        "state": {
            "energy": 0.75,
            "hunger": 0.25,
            "social_need": 0.4,
            "fatigue_debt": 0.2,
            "self_control": 0.6,
            "time_pressure": 0.25,
            **needs,
        },
        "locations": {"current": "家", "home": "家"},
        "social_neighbors": [],
    }


@pytest.fixture(autouse=True)
def isolate_draws():
    state = random.getstate()
    yield
    random.setstate(state)


@pytest.mark.parametrize(
    ("time", "activity", "needs", "redundant"),
    [
        ("12:00", "午餐", {"hunger": 0.9}, "找点吃的"),
        ("12:00", "找点吃的", {"hunger": 0.9}, "找点吃的"),
        ("15:00", "休息片刻", {"fatigue_debt": 0.9}, "休息片刻"),
        ("10:00", "处理待办", {"time_pressure": 0.98}, "处理待办"),
    ],
)
def test_need_does_not_interrupt_its_own_solution(time, activity, needs, redundant):
    for seed in range(100):
        random.seed(seed)
        agent = resident(**needs)
        result = evaluate_step_dynamics(agent, time, activity, [], [agent], {1: agent})
        assert not result["changed"] or result["activity"] != redundant


def test_sleep_filters_ordinary_interrupts_but_retains_emergencies():
    agent = resident(hunger=0.9, fatigue_debt=0.9, time_pressure=0.9)
    for seed in range(100):
        random.seed(seed)
        result = evaluate_step_dynamics(
            agent, "23:00", "睡觉", [], [agent], {1: agent}, inbox_messages=[{"text": "有空聊聊吗"}]
        )
        assert not result["changed"] and not result["social_encounters"]
    event = {"type": "emergency", "description": "发生地震", "severity": 1}
    result = evaluate_step_dynamics(agent, "23:00", "睡觉", [event], [agent], {1: agent})
    assert result["changed"] and result["activity"] == "就地避险"
    assert not is_sleep_activity("哄孩子睡觉")
    assert not is_sleep_activity("睡前读书")
    assert not _step.maybe_generate_transient_thought(agent, "23:00", "睡觉", "")


@pytest.mark.parametrize(
    "description",
    [
        "局地交通受天气影响放缓（00:00）",
        "空气质量短时恶化",
        "今日主要天气为晴朗，将影响出行与情绪。",
        "多云，无明显降雨",
        "No rain expected",
        "Poor air quality warning",
        "Dense fog in the morning",
        "Cold front arrives, temperature drops",
        "Train service disruption",
        "Heat wave alert",
    ],
)
def test_unrelated_anomaly_does_not_trigger_rain_shelter_or_wake_resident(description):
    agent = resident()
    ev = {
        "type": "natural",
        "description": description,
        "severity": 0.95,
        "anomaly": True,
        "anomaly_score": 1,
    }
    candidates = generate_environment_interrupts(agent, [ev], current_activity="通勤")
    assert not any(c.kind == "weather_rain" for c in candidates)
    result = evaluate_step_dynamics(agent, "00:00", "睡觉", [ev], [agent], {1: agent})
    assert not result["changed"] and result["all_candidates"] == 0


def test_only_exposed_residents_shelter_from_ordinary_rain():
    agent = resident()
    rain = [{"type": "natural", "description": "Light rain in the afternoon"}]
    assert not generate_environment_interrupts(agent, rain, "家", "午餐")
    assert generate_environment_interrupts(agent, rain, "家", "出门散步")[0].kind == "weather_rain"
    assert not generate_local_physical_interrupts(agent, {"location": "家", "is_open": False})


def test_sleep_does_not_consume_messages_make_plans_or_broadcast(monkeypatch):
    agent = resident(energy=0.25, fatigue_debt=0.75)
    agent["_action_denials"] = ["上次没能成行"]
    other = dict(resident(), id=2, _sleeping=True)
    assert not detect_co_located_agents(agent, [other], {2: other})
    bus = Mock()
    bus.filter.side_effect = lambda name, value, **kw: value
    scope = _stages.StepScope(
        day=1,
        time_str="23:00",
        step_minutes=15,
        hook_bus=bus,
        planning=Mock(),
        reflection=Mock(),
        distributed_client=Mock(enabled=True),
        update_state=Mock(),
        human_realism_enabled=True,
    )
    step = {"scheduled_activity": "睡觉", "_overnight_minutes": 480}
    monkeypatch.setattr(_stages, "evoke_memory", Mock(side_effect=AssertionError("sleep recall")))
    monkeypatch.setattr(_stages, "perception", Mock(side_effect=AssertionError("sleep perception")))
    stages = _stages.builtin_stages(scope)
    for name in ("perceive", "plan", "select_action", "reflect", "update_state", "broadcast"):
        stages[name](agent, step, None)
    assert agent["_action_denials"] == ["上次没能成行"]
    assert step["_perception"] and step["_act"] == "睡觉"
    assert step["_plan_text"] == step["_refl_text"] == ""
    bus.collect.assert_not_called()
    scope.planning.assert_not_called()
    scope.reflection.assert_not_called()
    scope.distributed_client.send_agent_messages.assert_not_called()
    assert agent["state"]["energy"] > 0.8
    assert agent["state"]["fatigue_debt"] < 0.1


@pytest.mark.parametrize(
    ("activity", "action"),
    [
        ("买菜", ""),
        ("准备晚餐", "洗菜切菜"),
        ("去咖啡店", "喝了杯咖啡"),
        ("午餐", "先忙完再吃"),
        ("午餐", "点外卖，等送来再吃"),
        ("午餐", "在食堂排队"),
        ("找点吃的", "没胃口，晚点再吃饭"),
        ("个人时间", "吃药"),
    ],
)
def test_intention_alone_cannot_feed_a_resident(activity, action):
    agent = resident(hunger=0.8)
    assert not meal_taken(activity, action)
    update_needs(agent, "12:00", activity, action=action)
    assert agent["state"]["hunger"] > 0.8


@pytest.mark.parametrize(
    ("activity", "action", "key"),
    [
        ("找点吃的", "坐下来吃点东西", "hunger"),
        ("个人时间", "去食堂吃午餐", "hunger"),
        ("做饭", "做好晚饭，坐下来吃了两口", "hunger"),
        ("晚餐", "边刷手机边随便对付两口", "hunger"),
        ("工作", "先吃几口垫垫肚子", "hunger"),
        ("回复消息", "给对方回消息，确认收到", "social_need"),
        ("处理待办", "把手头的待办完成一项", "time_pressure"),
        ("小憩片刻", "闭眼小憩一会儿", "fatigue_debt"),
    ],
)
def test_actual_action_relaxes_its_need(activity, action, key):
    agent = resident(**{key: 0.8})
    update_needs(agent, "12:00", activity, action=action, changed=True)
    assert agent["state"][key] < 0.8


def test_failed_or_postponed_actions_do_not_grant_relief():
    agent = resident(social_need=0.8, time_pressure=0.8)
    update_needs(agent, "12:00", "处理待办", action="待办未能完成")
    assert agent["state"]["time_pressure"] >= 0.8
    update_needs(agent, "12:30", "回复消息", action="先不回复消息")
    assert agent["state"]["social_need"] >= 0.8


@pytest.mark.parametrize("activity", ["工作", "睡觉", "吃午饭"])
def test_elapsed_minutes_not_city_tick_count_control_the_needs(activity, monkeypatch):
    monkeypatch.setattr(random, "uniform", lambda low, high: 0.0)
    start = {"工作": 540, "睡觉": 1380, "吃午饭": 720}[activity]
    minutes = 480 if activity == "睡觉" else 120
    states = []
    for dt in (5, 15, 30, 60, minutes):
        agent = resident(energy=0.4, hunger=0.7, fatigue_debt=0.6)
        for offset in range(0, minutes, dt):
            advance_needs(agent, minutes_to_time_str(start + offset), activity, step_minutes=dt)
        states.append(agent["state"])
    for state in states[1:]:
        assert state == pytest.approx(states[0], abs=0.03)


def test_sparse_workday_does_not_recover_from_longer_exertion(monkeypatch):
    monkeypatch.setattr(random, "uniform", lambda low, high: 0.0)
    brief, long = resident(), resident()
    advance_needs(brief, "09:00", "工作", step_minutes=60)
    advance_needs(long, "09:00", "工作", step_minutes=480)
    assert brief["state"]["energy"] > long["state"]["energy"]
    assert brief["state"]["hunger"] < long["state"]["hunger"]
    assert brief["state"]["fatigue_debt"] < long["state"]["fatigue_debt"]


def test_commute_time_is_not_spent_eating_or_charged_again(monkeypatch):
    monkeypatch.setattr(random, "uniform", lambda low, high: 0.0)
    scope = _stages.StepScope(day=1, time_str="12:00", step_minutes=30)
    observed = {}
    for status in ("arrived", "stationary", "in_transit", "departed"):
        agent = resident(hunger=0.8)
        step = {
            "_travel": {"status": status, "minutes": 20},
            "_activity": "午饭",
            "_effective_activity": "午饭" if status in ("arrived", "stationary") else "前往餐厅",
            "_act": "吃完午饭",
        }
        _stages._advance_step_needs(agent, step, scope)
        observed[status] = agent["state"]["hunger"]
    assert observed["stationary"] < observed["arrived"] < 0.8
    assert observed["in_transit"] == observed["departed"] > 0.8


def test_street_replay_and_abstract_trip_home_allow_same_sleep(monkeypatch):
    monkeypatch.setattr(random, "uniform", lambda low, high: 0.0)
    scope = _stages.StepScope(day=1, time_str="23:00", step_minutes=15)
    results = []
    for status in ("departed", "arrived"):
        agent = resident(energy=0.25, fatigue_debt=0.7)
        step = {
            "_travel": {"status": status, "minutes": 15, "progress": 0 if status == "departed" else 1},
            "_activity": "睡觉",
            "_effective_activity": "睡觉" if status == "arrived" else "前往家",
            "_movement": {"target_location": "家"},
            "_overnight_minutes": 480,
        }
        _stages._advance_step_needs(agent, step, scope)
        results.append(agent["state"])
    assert results[0] == results[1]
    assert results[0]["energy"] > 0.8 and results[0]["fatigue_debt"] < 0.1


def test_break_does_not_last_until_next_city_tick(monkeypatch):
    monkeypatch.setattr(random, "uniform", lambda low, high: 0.0)
    agent = resident(energy=0.3)
    expected = deepcopy(agent)
    scope = _stages.StepScope(
        day=1,
        time_str="10:00",
        step_minutes=60,
        schedule_map={1: [("10:00", "休息片刻"), ("10:15", "工作"), ("12:00", "午餐")]},
    )
    step = {"_activity_minutes": 15, "_effective_activity": "休息片刻", "_travel": {"status": "stationary"}}
    _stages._advance_step_needs(agent, step, scope)
    advance_needs(expected, "10:00", "休息片刻", step_minutes=15)
    advance_needs(expected, "10:15", "工作", step_minutes=45)
    assert agent["state"] == expected["state"]


def test_schedule_and_body_inform_the_plan(monkeypatch):
    agent = dict(resident(hunger=0.85, energy=0.2), last_action="整理会议纪要")
    scope = _stages.StepScope(
        day=1,
        time_str="11:50",
        schedule_map={1: [("09:00", "工作"), ("12:00", "午餐")]},
        planning=Mock(return_value={"plan": "先收尾"}),
        human_realism_enabled=True,
    )
    monkeypatch.setattr(_stages, "evoke_memory", Mock(return_value={}))
    _stages._stage_plan(agent, {"scheduled_activity": "工作"}, None, scope=scope)
    facts = scope.planning.call_args.kwargs["decision_refs"]["location_time_text"]
    for fact in ("工作", "整理会议纪要", "10 分钟后", "午餐", "饿", "累"):
        assert fact in facts
