"""A passing thought, a message and an in-person meeting have different consequences."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from gaworld.kernel import build_kernel
from gaworld.sim import _stages
from gaworld.social.plugin import DynamicFriendshipsPlugin


@pytest.fixture
def residents(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("append_agent_episode", "vector_db_add_entry", "maybe_review_memories"):
        monkeypatch.setattr(_stages, name, Mock(return_value=""))
    return [
        {"id": aid, "locations": {"current": "公园"}, "current_day": 5, "state": {}, "relationships": {}}
        for aid in (1, 2)
    ]


def remember(residents, step, *, dynamic=True):
    cfg = {"enabled": True, "dynamic_friendships": dynamic}
    ctx = build_kernel({"human_realism": cfg}, load_entry_points=False)
    ctx.set_agents(residents)
    DynamicFriendshipsPlugin().setup(ctx)
    agent = residents[0]
    scope = _stages.StepScope(
        day=5,
        time_str="12:00",
        human_realism_enabled=True,
        human_realism_config=cfg,
        agents_by_id=ctx.agents_by_id,
        hook_bus=ctx.bus,
        state_history={1: {}},
        llm_budget_by_agent={},
    )
    _stages._stage_memorize(agent, step, ctx, scope=scope)
    assert not ctx.bus.emit(
        "on_agent_post_step", day=5, agent=agent, agents_by_id=ctx.agents_by_id, step=step
    )
    return agent["episodes"][-1]["social_partners"]


def meeting():
    interrupt = {
        "source": "social",
        "kind": "encounter",
        "activity": "和小林聊天",
        "extra": {"other_agent_id": 2},
    }
    return {
        "_transient_thought": {"dynamic_result": {"interrupt": interrupt}},
        "_effective_activity": interrupt["activity"],
        "_refl_text": "聊得很开心",
    }


@pytest.mark.parametrize("dynamic", [True, False])
def test_thinking_of_friends_is_not_contact(residents, dynamic):
    agent = residents[0]
    agent["_recent_social_partners"] = [2, 3]
    agent["relationships"]["2"] = {"closeness": 0.6, "last_contact_day": 1}
    before = deepcopy(agent["relationships"])
    assert remember(residents, {"_refl_text": "工作很顺利"}, dynamic=dynamic) == []
    assert agent["relationships"] == before


@pytest.mark.parametrize("reflection", ["工作很满意", "工作让我焦虑"])
def test_inbox_records_each_sender_once_without_transferring_work_mood(residents, reflection):
    step = {
        "_refl_text": reflection,
        "_inbox_messages": [{"from_agent": aid, "text": "在吗"} for aid in (3, 3, 4, 1)],
    }
    assert remember(residents, step) == [3, 4]
    ties = residents[0]["relationships"]
    assert set(ties) == {"3", "4"}
    for tie in ties.values():
        assert tie["last_contact_day"] == 5 and tie["trust"] == 0.5
        assert tie["closeness"] == pytest.approx(0.51)


@pytest.mark.parametrize("also_messaged", [False, True])
def test_actual_meeting_is_remembered_and_scored_once(residents, also_messaged):
    agent, peer = residents
    step = meeting()
    if also_messaged:
        step["_inbox_messages"] = [{"from_agent": 2, "text": "我到了"}]
    assert remember(residents, step) == [2]
    first = deepcopy(agent["relationships"])
    assert first["2"]["last_encounter_day"] == 5
    assert first["2"]["closeness"] == peer["relationships"]["1"]["closeness"]
    assert remember(residents, step) == [2]
    assert agent["relationships"] == first


@pytest.mark.parametrize("reason", ["overridden", "away", "sleeping"])
def test_unrealized_meeting_does_not_count(residents, reason):
    step = meeting()
    if reason == "overridden":
        step["_effective_activity"] = "回家"
    elif reason == "away":
        residents[1]["locations"]["current"] = "家"
    else:
        step.update(_sleeping=True, _inbox_messages=[{"from_agent": 3, "text": "醒了吗"}])
    assert remember(residents, step) == []
    assert all(not agent["relationships"] for agent in residents)


def test_existing_ties_still_get_feedback_without_dynamic_friendships(residents):
    agent, peer = residents
    agent["relationships"]["2"] = {"closeness": 0.6}
    assert remember(residents, meeting(), dynamic=False) == [2]
    assert agent["relationships"]["2"]["closeness"] == pytest.approx(0.63)
    assert not peer["relationships"]
