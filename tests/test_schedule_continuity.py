"""A short diversion should leave the resident a readable rest of the day."""

from unittest.mock import Mock

import pytest

from gaworld.behavior.dynamic import insert_activity_into_schedule
from gaworld.settings import CONFIG
from gaworld.sim import _stages
from gaworld.sim._schedule import apply_schedule_override, ensure_sleep_in_schedule, get_activity_for_time

DAY = [("09:00", "工作"), ("12:00", "午餐"), ("14:00", "会议"), ("22:00", "睡觉")]


def test_old_dict_slots_are_readable_and_rewritten_as_tuples():
    schedule = [{"time": "09:00", "activity": "工作"}, *DAY[1:]]
    assert get_activity_for_time(schedule, "09:15") == "工作"
    assert apply_schedule_override(schedule, "12:00", "聚餐") == [DAY[0], ("12:00", "聚餐"), *DAY[2:]]


@pytest.mark.parametrize("bedtime", ["睡前", "就寝", "睡觉"])
def test_night_sleep_continues_until_first_morning_slot(bedtime):
    schedule = [("07:00", "起床"), ("22:30", bedtime)]
    assert get_activity_for_time(schedule, "03:00") == bedtime
    assert get_activity_for_time(schedule, "07:00") == "起床"


def test_no_sleep_guessed_from_a_nap_or_a_night_shift():
    assert get_activity_for_time([("13:00", "午睡")], "03:00") == "个人时间"
    assert get_activity_for_time([("22:00", "值夜班")], "03:00") == "个人时间"
    assert get_activity_for_time([("00:00", "值夜班"), *DAY], "03:00") == "值夜班"
    assert ensure_sleep_in_schedule({}, [("13:00", "午睡")])[-1] == ("23:30", "睡前")
    night_shift = [("00:00", "值夜班"), ("08:00", "交班"), ("13:00", "午睡"), ("22:00", "上夜班")]
    assert ensure_sleep_in_schedule({}, night_shift) == night_shift


@pytest.mark.parametrize("duration", [10, 20, 150])
def test_resume_never_displaces_the_next_commitment(duration):
    schedule = insert_activity_into_schedule(DAY, "11:50", "接电话", duration, original_activity="工作")
    assert schedule == [DAY[0], ("11:50", "接电话"), *DAY[1:]]


def test_resume_at_start_of_slot_or_after_final_slot():
    assert insert_activity_into_schedule(DAY, "09:00", "接电话", 15, original_activity="工作") == [
        ("09:00", "接电话"),
        ("09:15", "工作"),
        *DAY[1:],
    ]
    assert insert_activity_into_schedule(DAY, "22:10", "接电话", 15, original_activity="睡觉") == [
        *DAY,
        ("22:10", "接电话"),
        ("22:25", "睡觉"),
    ]


@pytest.fixture
def resident(monkeypatch):
    agent = {"id": 1, "state": {"emotion": 0.5}, "social_neighbors": []}
    bus = Mock()
    bus.collect.return_value = []
    scope = _stages.StepScope(
        day=1,
        step_minutes=60,
        schedule_map={1: DAY.copy()},
        daily_logs={1: ""},
        hook_bus=bus,
        actions={1: {}},
        distributed_inbox={},
        distributed_config={},
        life_event_reshape_enabled=True,
        life_event_reshape_window=300,
    )
    monkeypatch.setattr(_stages, "append_agent_log", Mock())
    monkeypatch.setattr(_stages, "ensure_action_space_for_activity", Mock(return_value=False))
    return agent, scope


def _interrupt(resident, monkeypatch, time="10:00", *, choice=None, forced=None, illness=False):
    agent, scope = resident
    scope.time_str = time
    step = {}
    _stages._stage_prepare(agent, step, None, scope=scope)
    scheduled = step["scheduled_activity"]
    step["_transient_thought"] = {
        "dynamic_result": {
            "changed": True,
            "activity": "散步",
            "mood_delta": 0.1,
            "schedule_insert": {
                "insert_time": time,
                "activity": "散步",
                "duration_minutes": 15,
                "original_activity": scheduled,
            },
        }
    }
    if forced:
        step.update(activity=forced, change_reason="临时值班")
    if illness:
        step["life_events"] = [{"template_key": "illness", "impact_tags": ["health"], "severity": 1.0}]
    monkeypatch.setattr(_stages, "maybe_adjust_activity", Mock(return_value=choice or (scheduled, "", False)))
    _stages._stage_adjust_activity(agent, step, None, scope=scope)
    return step


def test_actual_break_resumes_and_subsequent_ticks_keep_their_schedule(resident, monkeypatch):
    agent, scope = resident
    step = _interrupt(resident, monkeypatch)
    assert step["_activity"] == "散步"
    assert step["_activity_minutes"] == 15
    assert agent["state"]["emotion"] == pytest.approx(0.6)
    assert scope.schedule_map[1] == [DAY[0], ("10:00", "散步"), ("10:15", "工作"), *DAY[1:]]
    for scope.time_str, expected in [
        ("10:15", "工作"),
        ("12:10", "午餐"),
        ("14:15", "会议"),
        ("22:30", "睡觉"),
    ]:
        later = {}
        _stages._stage_prepare(agent, later, None, scope=scope)
        assert later["scheduled_activity"] == expected


@pytest.mark.parametrize(("time", "tick", "expected"), [("11:50", 60, 10), ("23:55", 60, 5), ("10:00", 5, 5)])
def test_actual_break_minutes_stop_at_next_slot_midnight_and_tick(
    resident, monkeypatch, time, tick, expected
):
    _, scope = resident
    scope.step_minutes = tick
    step = _interrupt(resident, monkeypatch, time, choice=("散步", "临时散步", True))
    assert step["_activity_minutes"] == expected
    if time == "23:55":
        assert scope.schedule_map[1] == [*DAY, ("23:55", "散步")]


@pytest.mark.parametrize(
    ("choice", "forced", "expected"),
    [
        (("工作", "今天不方便", False), None, "工作"),
        (("回家", "接孩子", True), None, "回家"),
        (("回家", "接孩子", True), "值班", "值班"),
    ],
)
def test_declined_diversion_leaves_no_return_slot_or_mood_effect(
    resident, monkeypatch, choice, forced, expected
):
    agent, scope = resident
    step = _interrupt(resident, monkeypatch, choice=choice, forced=forced)
    assert step["_activity"] == expected
    assert step["_change_reason"] == ("临时值班" if forced else choice[1])
    assert "_activity_minutes" not in step
    assert get_activity_for_time(scope.schedule_map[1], "10:30") == expected
    assert "10:15" not in dict(scope.schedule_map[1])
    assert agent["state"]["emotion"] == 0.5
    assert scope.hook_bus.emit.call_args.kwargs["dyn_result"] is None


def test_illness_reshapes_the_original_day_without_spurious_break(resident, monkeypatch):
    agent, scope = resident
    step = _interrupt(resident, monkeypatch, illness=True)
    assert step["_activity"] == "就医处理"
    assert "_activity_minutes" not in step
    assert agent["state"]["emotion"] == 0.5
    assert scope.schedule_map[1] == [DAY[0], ("10:00", "就医处理"), DAY[1], ("14:00", "在家休养"), DAY[3]]


def test_unasked_model_does_not_bypass_the_clock_gate(resident, monkeypatch):
    agent, scope = resident
    scope.schedule_map[1] = [("00:00", "值夜班"), *DAY]
    monkeypatch.setitem(CONFIG, "time_plausibility", {"deviation_chance": 0.0})
    step = _interrupt(resident, monkeypatch, "03:00")
    assert step["_activity"] == "值夜班"
    assert not step["_changed"]
    assert agent["state"]["emotion"] == 0.5


def test_emergency_can_wake_a_sleeping_resident(resident):
    agent, scope = resident
    scope.time_str = "03:00"
    step = {
        "_transient_thought": {
            "dynamic_result": {
                "changed": True,
                "activity": "就地避险",
                "interrupt": {"resumable": False, "extra": {"event_type": "emergency"}},
            }
        }
    }
    _stages._stage_prepare(agent, step, None, scope=scope)
    _stages._stage_adjust_activity(agent, step, None, scope=scope)
    assert step["scheduled_activity"] == "睡觉"
    assert step["_activity"] == "就地避险"
    assert step["_changed"]
    assert scope.schedule_map[1] == [("03:00", "就地避险"), *DAY]
