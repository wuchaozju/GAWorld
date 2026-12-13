"""Local activities, trips and their narration should describe the same place."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gaworld.sim._stages import StepScope, _stage_move, _stage_select_action
from gaworld.world import location


@pytest.fixture
def resident():
    return {"id": 12, "locations": {"home": "家", "workplace": "店里", "current": "家"}}


@pytest.fixture
def runtime(monkeypatch):
    plan = Mock(return_value={"mode": "walk", "travel_minutes": 40, "distance_km": 3, "travel_cost": 2})
    monkeypatch.setattr(location, "build_travel_plan", plan)
    scope = StepScope(
        day=1,
        time_str="08:00",
        step_minutes=5,
        city_map={},
        resolve_location=Mock(return_value="商场"),
        hook_bus=Mock(),
    )
    scope.hook_bus.filter.side_effect = lambda _name, value, **kwargs: value
    sim = SimpleNamespace(controller=Mock())
    sim.controller.validate.return_value = SimpleNamespace(allowed=True, rewritten=None)
    return scope, sim, plan


def move(resident, runtime, activity, time="08:00", **step):
    scope, sim, _ = runtime
    scope.time_str = time
    step["_activity"] = activity
    _stage_move(resident, step, sim, scope=scope)
    if step["_travel"]["status"] in {"departed", "in_transit"} or step.get("_move_blocked"):
        _stage_select_action(resident, step, sim, scope=scope)
    return step


def test_one_destination_across_departure_arrival_and_pause(resident, runtime):
    scope, _, plan = runtime
    scope.resolve_location.side_effect = ["商场", "公园", "图书馆"]
    first = move(resident, runtime, "逛街")
    assert first["_travel"]["progress"] == 0
    assert "步行" in first["_act"] and "walk" not in first["_outcome"]
    again = move(resident, runtime, "逛街", "08:01")
    assert again["_travel"]["progress"] == pytest.approx(1 / 40)
    assert "39 分钟" in again["_outcome"]
    arrival = move(resident, runtime, "回复消息", "08:40")
    assert arrival["_resolved_location"] == "商场"
    assert arrival["_movement"]["just_arrived"]
    assert arrival["_travel"]["minutes"] == 40
    assert move(resident, runtime, "逛街", "08:50")["_travel"]["status"] == "stationary"
    scope.resolve_location.assert_called_once()
    plan.assert_called_once()
    assert resident["locations"]["daily_travel_cost"] == 2
    assert move(resident, runtime, "晨练", "09:00")["_movement"]["target_location"] == "公园"
    assert move(resident, runtime, "晨练", "09:40")["_resolved_location"] == "公园"
    scope.day += 1
    assert move(resident, runtime, "晨练", "09:00")["_movement"]["target_location"] == "图书馆"


def test_same_activity_keeps_place_after_short_trip_but_can_be_redirected(resident, runtime):
    scope, sim, plan = runtime
    scope.step_minutes = 60
    assert move(resident, runtime, "聚会")["_resolved_location"] == "商场"
    assert move(resident, runtime, "聚会", "09:00")["_travel"]["status"] == "stationary"
    scope.resolve_location.assert_called_once()
    plan.assert_called_once()
    scope.hook_bus.filter.side_effect = lambda _name, value, **kwargs: "公园"
    sim.controller.validate.return_value.rewritten = SimpleNamespace(params={"to": "茶馆"})
    assert move(resident, runtime, "聚会", "10:00")["_resolved_location"] == "茶馆"
    assert sim.controller.validate.call_args.args[0].params["to"] == "公园"
    scope.hook_bus.filter.side_effect = lambda _name, value, **kwargs: value
    sim.controller.validate.return_value.rewritten = None
    assert move(resident, runtime, "聚会", "11:00")["_resolved_location"] == "茶馆"


def test_arrival_check_does_not_advance_time_or_charge_for_the_trip(resident, runtime):
    move(resident, runtime, "逛街", "23:40")
    before = deepcopy(resident)
    assert location.still_in_transit(resident, "00:19", day=2)
    assert not location.still_in_transit(resident, "00:20", day=2)
    assert not location.still_in_transit(resident, "23:40", day=2)
    assert location.still_in_transit(resident, "00:19")
    assert not location.still_in_transit(resident, "00:20")
    assert resident == before


def test_new_activity_draws_only_when_previous_trip_finishes(resident, runtime):
    scope, _, _ = runtime
    scope.resolve_location.side_effect = ["商场", "公园"]
    move(resident, runtime, "逛街")
    assert move(resident, runtime, "散步", "08:30")["_movement"]["target_location"] == "商场"
    assert move(resident, runtime, "散步", "08:40")["_movement"]["target_location"] == "公园"


@pytest.mark.parametrize("activity", ["回复消息", "处理待办", "休息片刻", "小憩片刻", "刷手机", "午休"])
def test_brief_interruption_stays_put(resident, runtime, activity):
    resident["locations"]["current"] = "店里"
    assert move(resident, runtime, activity)["_resolved_location"] == "店里"
    runtime[0].resolve_location.assert_not_called()
    runtime[2].assert_not_called()


@pytest.mark.parametrize("activity", ["睡觉", "回家休息", "宅家充电", "居家办公"])
def test_home_activities_go_home(resident, runtime, activity):
    resident["locations"]["current"] = "店里"
    assert move(resident, runtime, activity)["_movement"]["target_location"] == "家"


def test_explicit_outing_can_leave_after_message(resident, runtime):
    assert move(resident, runtime, "回复消息后去买菜")["_movement"]["target_location"] == "商场"


def test_short_diversion_cannot_use_next_hours_to_arrive(resident, runtime):
    runtime[0].step_minutes = 120
    step = move(resident, runtime, "买杯咖啡", _activity_minutes=10)
    assert step["_travel"]["status"] == "departed"
    assert step["_resolved_location"] == "家"


def test_sleep_slot_includes_journey_home(resident, runtime):
    resident["locations"]["current"] = "店里"
    step = move(resident, runtime, "睡觉", "22:45", _overnight_minutes=480)
    assert step["_travel"]["status"] == "arrived"
    assert step["_resolved_location"] == "家"
    assert step["_travel"]["minutes"] == 40


def test_only_uninterrupted_sleep_gets_overnight_window(resident, runtime):
    resident["locations"]["current"] = "店里"
    step = move(resident, runtime, "睡觉", "22:45", _overnight_minutes=480, _activity_minutes=10)
    assert step["_travel"]["status"] == "departed"


@pytest.mark.parametrize(
    "activity", ["开门营业，照旧用纸账本记流水", "继续看店", "在店里吃午饭", "在单位午睡"]
)
def test_workplace_anchored_when_activity_specifies_it(resident, runtime, activity):
    assert move(resident, runtime, activity)["_movement"]["target_location"] == "店里"


def test_commute_and_work_share_the_assigned_workplace(resident, runtime):
    assert move(resident, runtime, "通勤")["_movement"]["target_location"] == "店里"
    assert move(resident, runtime, "工作", "09:00")["_resolved_location"] == "店里"
    assert move(resident, runtime, "通勤", "18:00")["_movement"]["target_location"] == "家"
    runtime[0].resolve_location.assert_not_called()


def test_arrival_cannot_be_narrated_as_delaying_departure(resident, runtime):
    scope, sim, _ = runtime
    scope.step_minutes = 60
    step = move(resident, runtime, "通勤")
    _stage_select_action(resident, step, sim, scope=scope)
    assert step["_act"] == "步行抵达店里"
    assert step["_available_minutes"] == 20
    assert step["_effective_activity"] == "抵达目的地"


def test_away_marker_overrides_unfinished_local_trip(resident, runtime):
    move(resident, runtime, "逛街")
    resident["locations"]["current"] = "异地（外市）"
    step = move(resident, runtime, "睡觉", "23:00")
    assert step["_resolved_location"] == "异地（外市）"
    assert step["_travel"]["status"] == "stationary"
    assert not resident["locations"]["in_transit"]
    runtime[2].assert_called_once()


@pytest.mark.parametrize("denied", [False, True])
def test_failed_trip_cannot_execute_destination_activity(resident, runtime, denied):
    scope, sim, plan = runtime
    if denied:
        sim.controller.validate.return_value = SimpleNamespace(allowed=False, reason="闭店")
    else:
        plan.return_value = {"status": "unreachable", "route": ["家"]}
    step = move(resident, runtime, "逛街购物")
    assert step["_effective_activity"] != "逛街购物"
    assert step["_resolved_location"] == "家"
    assert "商场" in step["_outcome"] and "商场" in resident["_action_denials"][0]
    assert "执行了" not in step["_outcome"]
    assert scope.hook_bus.filter.call_count == 1


@pytest.mark.parametrize("step_minutes", [5, 60])
def test_commute_arrival_recorded_once_even_across_midnight(resident, runtime, step_minutes):
    scope, _, _ = runtime
    scope.step_minutes = step_minutes
    scope.resolve_location.return_value = "店里"
    move(resident, runtime, "夜班", "23:40")
    scope.day += 1
    if step_minutes == 5:
        scope.resolve_location.return_value = "商场"
    move(resident, runtime, "夜班", "00:20")
    move(resident, runtime, "夜班", "00:25")
    assert resident["locations"]["current"] == "店里"
    assert not resident["locations"]["in_transit"]
    assert resident["locations"]["commute_route"]["trip_count"] == 1
    assert resident["locations"]["commute_route"]["avg_minutes"] == 40
