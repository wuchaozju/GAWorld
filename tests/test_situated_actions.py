"""Short interruptions, action-specific motivation and recent completions."""

import pytest

from gaworld.behavior.activities import meal_taken
from gaworld.cognition.realism import build_context_key
from gaworld.sim import _action
from gaworld.sim._memory_recall import _ensure_behavioral_action_balance


@pytest.fixture
def resident(monkeypatch):
    monkeypatch.setitem(_action.CONFIG, "stateful", False)
    monkeypatch.setitem(_action.CONFIG, "human_realism", {"enabled": True, "behavior": {"decision_noise": 0}})
    monkeypatch.setitem(_action.CONFIG, "spontaneity", {"enabled": False})
    return {
        "id": 7,
        "current_day": 2,
        "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5},
    }


def choose(resident, options, *, activity="工作", thought=None, provider=None, components=None):
    return _action.choose_action(
        resident,
        activity,
        {activity: options},
        location="Office",
        time_str="10:30",
        recall_context={},
        decision_refs={"transient_thought": thought, "score_components": components or {}},
        candidate_provider=provider,
        return_debug=True,
    )


@pytest.mark.parametrize(
    ("activity", "words"),
    [
        ("找点吃的", ("吃",)),
        ("处理待办", ("待办",)),
        ("回复消息", ("回复", "回消息")),
        ("小憩片刻", ("小憩", "休息")),
        ("休息片刻", ("休息", "放松")),
    ],
)
def test_brief_fallbacks_stay_on_task_and_are_not_cached(resident, activity, words):
    actions = _ensure_behavioral_action_balance(activity, [])
    assert len(actions) >= 2
    assert all(any(word in action for word in words) for action in actions)
    assert choose(resident, [], activity=activity)[0] in actions
    assert _action.strip_fallback_only_activities({activity: actions}) == {}
    supplied = ["按自己的习惯处理", "照常休息一下"]
    assert _ensure_behavioral_action_balance(activity, supplied) == supplied
    assert _action.strip_fallback_only_activities({activity: supplied}) == {activity: supplied}


@pytest.mark.parametrize("activity", ["做饭", "点外卖", "去咖啡店"])
def test_food_preparation_fallbacks_do_not_satisfy_hunger(resident, activity):
    resident["state"]["hunger"] = 0.95
    actions = _ensure_behavioral_action_balance(activity, [])
    _, meta = choose(resident, actions, activity=activity)
    assert all("hunger_need" not in row["components"] for row in meta["scores"].values())
    assert _action.strip_fallback_only_activities({activity: actions}) == {}


def test_each_meal_fallback_describes_eating_including_the_social_option():
    for activity in ("早餐", "午饭", "晚餐"):
        for action in _ensure_behavioral_action_balance(activity, []):
            assert meal_taken("", action), action


@pytest.mark.parametrize(
    ("source", "kind", "suggestion", "matching", "key"),
    [
        ("social", "inbox_message", "回复消息", "给同事回消息", "social_trigger"),
        ("task", "time_pressure", "处理待办", "处理最急的一项待办", "task_trigger"),
        ("need", "recovery", "休息片刻", "靠着椅背休息几分钟", "need_trigger"),
        ("external_event", "event_trigger", "查看通知", "查看路况", "external_trigger"),
    ],
)
def test_thought_must_match_the_candidate(resident, source, kind, suggestion, matching, key):
    thought = {"source": source, "kind": kind, "intensity": 0.8, "activity_suggestion": suggestion}
    _, meta = choose(resident, [matching, "翻杂志"], thought=thought)
    assert meta["scores"][matching]["components"][key] > 0
    assert key not in meta["scores"]["翻杂志"]["components"]


def test_hunger_drives_actual_eating_in_both_draws(resident, monkeypatch):
    resident["state"]["hunger"] = 0.95
    thought = {"source": "need", "kind": "hunger", "intensity": 0.9, "activity_suggestion": "找点吃的"}
    monkeypatch.setitem(_action.CONFIG, "spontaneity", {"enabled": True})
    monkeypatch.setattr(_action.random, "random", lambda: 0)
    monkeypatch.setattr(_action.random, "choice", lambda pool: pool[0])
    options = ["去买菜", "准备晚餐", "晚点再吃饭", "以后再吃饭", "先看书", "坐下来吃点东西"]
    choice, meta = choose(resident, options, thought=thought)
    assert choice == options[-1]
    for act in options:
        components = meta["scores"][act]["components"]
        assert ("hunger_need" in components) == (act == choice)
        assert ("need_trigger" in components) == (act == choice)


def remember(resident, act, **overrides):
    episode = {"day": 2, "time": "10:00", "final_activity": "工作", "location": "Office", "action": act}
    resident.update(last_action=act, last_activity="工作", episodes=[{**episode, **overrides}])


@pytest.mark.parametrize("act", ["已确认到场时间", "给同事发出会议通知", "提交申请表"])
def test_short_term_repeat_of_one_off_action_loses_inertia(resident, monkeypatch, act):
    remember(resident, act)
    monkeypatch.setitem(_action.CONFIG, "stateful", True)
    monkeypatch.setattr(_action, "load_recent_actions", lambda *args, **kwargs: [act])
    _, meta = choose(resident, [act, "整理下一份资料"])
    scores = meta["scores"]
    assert scores[act]["weight"] < scores["整理下一份资料"]["weight"]
    terms = scores[act]["components"]
    assert terms["recent_completion"] < 0
    assert "action_inertia" not in terms and "recent_repeat" not in terms


@pytest.mark.parametrize(
    "overrides",
    [
        {"day": 1},
        {"time": "07:30"},
        {"location": "Home"},
        {"final_activity": "晨会"},
        {"outcome": "提交失败"},
    ],
)
def test_recency_does_not_cross_contexts(resident, overrides):
    act = "提交申请表"
    remember(resident, act, **overrides)
    _, meta = choose(resident, [act, "看文件"])
    assert "recent_completion" not in meta["scores"][act]["components"]


def test_an_intervening_break_ends_the_previous_task(resident):
    act = "确认收到"
    remember(resident, act)
    episode = resident["episodes"][0]
    resident["episodes"].append({**episode, "time": "10:15", "action": "读文件"})
    _, meta = choose(resident, [act, "看资料"])
    assert "recent_completion" in meta["scores"][act]["components"]
    resident["episodes"][-1]["final_activity"] = "休息"
    _, meta = choose(resident, [act, "看资料"])
    assert "recent_completion" not in meta["scores"][act]["components"]


def test_continuing_activity_habit_and_plugin_options_remain_available(resident):
    for act in ("继续读书", "逐个确认订单", "继续提交下一份表格"):
        remember(resident, act)
        _, meta = choose(resident, [act, "翻杂志"])
        assert "recent_completion" not in meta["scores"][act]["components"]
        assert meta["scores"][act]["components"]["action_inertia"] > 0
    act = "提交签到记录"
    remember(resident, act)
    _, meta = choose(resident, ["翻杂志"], provider=lambda *_: [act])
    assert "recent_completion" not in meta["scores"][act]["components"]
    _, meta = choose(resident, ["翻杂志", act], components={act: {"explicit_request": 3}})
    assert "recent_completion" not in meta["scores"][act]["components"]
    key = build_context_key("10:30", "Office", "工作")
    resident["habits"] = {key: {"preferred_action": act, "strength": 0.9}}
    _, meta = choose(resident, [act, "翻杂志"])
    assert meta["scores"][act]["components"]["habit"] > 0
    assert "recent_completion" not in meta["scores"][act]["components"]
    assert choose(resident, [act], activity="睡觉")[0] == "睡觉"
