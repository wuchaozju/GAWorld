"""Single-resident interviews use the selected conversation, without writing it back."""

import json
from copy import deepcopy
from unittest.mock import Mock

import pytest

from gaworld.interview.resident_voice import ResidentInterview
from gaworld.knowledge import place_library, store
from gaworld.memory import recall
from gaworld.personality import anchor_block


def _studio(profile="", background="", history=(), follow_up=None):
    return json.dumps(
        {
            "已保存的居民档案": profile,
            "采访背景": background,
            "最近的问答": list(history),
            "本次追问针对的问答": follow_up,
        },
        ensure_ascii=False,
    )


def test_selected_older_turn_guides_recall_but_does_not_become_a_memory(monkeypatch):
    import generative_city_sim as sim

    agent = {
        "id": 7,
        "name": "小林",
        "state": {"emotion": 0.4},
        "memory": [],
        "behavior_tendencies": "习惯先听",
    }
    before = deepcopy(agent)
    profile = """## Profile 07｜小林
**性格与情绪特征**：旧标签
**人格与行为倾向**：习惯先听
**研究增强变量初始化**：

- policy_sensitivity：0.84

- voice_propensity：0.77
**核心状态变量**：emotion 0.42
**说话方式**：先停一下再讲，短句居多。
*画像边界*：
- 未记录家庭情况。
"""
    recent = [{"question": "午饭呢？", "answer": "吃了碗面。"}]
    old = {"question": "之前怎么回家？", "answer": "我怕错过末班渡船。"}
    context = _studio(profile, "假设下周封路", recent, old)
    question = "那你会改坐地铁吗？"
    output = [{"question": question, "answer": "要是下周真封路，我再看看。"}]
    memory = Mock(return_value=[{"type": "plan", "text": "准备借辆车", "score": 0.9}])
    knowledge = Mock(return_value="知识通道《渡口公告》\n渡船提早收班。")
    library = Mock(return_value="【城市资料 · 地铁】地铁有夜班车。")
    model = Mock(return_value=json.dumps([{**output[0], "basis": "设想"}], ensure_ascii=False))
    monkeypatch.setattr(recall, "retrieve_relevant_memories", memory)
    monkeypatch.setattr(store, "recall", knowledge)
    monkeypatch.setattr(place_library, "context", library)
    monkeypatch.setattr(sim, "call_llm", model)
    monkeypatch.setattr(sim, "_goals_hint", lambda agent: "学会开车")

    assert sim.interview_agent(agent, [question], context=context) == output
    assert agent == before
    assert memory.call_count == knowledge.call_count == library.call_count == model.call_count == 1
    query = memory.call_args.args[1]
    assert "末班渡船" in query and question in query
    assert all(text not in query for text in ("习惯先听", "吃了碗面", "假设下周封路"))
    assert knowledge.call_args.args[-1] == query
    assert "地铁" in store.tokens(query)[:64]
    assert library.call_args.args[-1] == question
    assert model.call_args.kwargs == {"task": "interview", "agent_id": 7, "on_failure": "empty"}
    prompt = model.call_args.args[0]
    assert prompt.index("吃了碗面") < prompt.index("末班渡船") < prompt.index(question)
    assert all(
        text in prompt for text in ("短句居多", "未记录家庭情况", "习惯先听", "假设下周封路", "学会开车")
    )
    assert all(text not in prompt for text in ("voice_propensity", "emotion 0.42", "旧标签"))
    assert "先前的打算：准备借辆车" in prompt
    assert prompt.index("外部资料，仅供参考") < prompt.index("渡口公告") < prompt.index("地铁有夜班车")
    assert "假设就按假设回答" in prompt and "不能单独证明" in prompt
    assert "信息不足" in prompt and "不承认也不否认" in prompt


def test_plain_speech_fallback_does_not_read_broken_classifications_aloud(monkeypatch):
    import generative_city_sim as sim

    model = Mock(side_effect=['[{"question":"有吗？","basis":"信息不足",', "  不想聊这个。 "])
    monkeypatch.setattr(sim, "call_llm", model)
    monkeypatch.setattr(sim, "evoke_memory", Mock(return_value={}))
    agent = {"name": "小陈", "id": 7}
    assert sim.interview_agent(agent, "有吗？") == []
    assert sim.interview_agent(agent, "有吗？") == [{"question": "有吗？", "answer": "不想聊这个。"}]


def test_follow_up_in_recent_history_appears_once_and_latest_is_default():
    old = {"question": "为什么搬家？", "answer": "房租涨了。"}
    last = {"question": "后来住哪？", "answer": "住到了城北。"}
    history = [old, last]
    interview = ResidentInterview.from_context(_studio(history=history, follow_up=old))
    assert "房租涨了" in interview.recall_cue()
    prompt = interview.prompt({"name": "小陈"}, ["涨了多少？"], {}, "无", realism=False, personality={})
    assert prompt.count("房租涨了") == 1
    assert "住到了城北" in ResidentInterview.from_context(_studio(history=history)).recall_cue()


@pytest.mark.parametrize("context", ["最近聊聊通勤", '{"假设":"明天封路"}', "{不完整", "南门" * 1000])
def test_plain_cli_context_survives_while_recall_stays_short(context):
    interview = ResidentInterview.from_context(context)
    assert interview.background == context
    assert len(interview.recall_cue()) <= 36
    assert not interview.history and not interview.follow_up


def test_legacy_batch_uses_loaded_fields_and_accepts_both_answer_shapes(monkeypatch):
    import generative_city_sim as sim

    agent = {
        "id": 9,
        "name": "任姐",
        "daily_life": "下班去接孩子",
        "values": "看重守时",
        "personality": "话少",
    }
    memory = Mock(return_value={})
    model = Mock(return_value='[["忙吗？","忙。"],{"question":"赶时间吗？","answer":"得去接孩子。"}]')
    monkeypatch.setattr(sim, "evoke_memory", memory)
    monkeypatch.setattr(sim, "call_llm", model)
    answers = sim.interview_agent(agent, "忙吗？\n赶时间吗？\n住哪？", context="接送时间", max_questions=2)
    assert [row["answer"] for row in answers] == ["忙。", "得去接孩子。"]
    memory.assert_called_once_with(agent, "interview", "接送时间", ["忙吗？", "赶时间吗？"])
    prompt = model.call_args.args[0]
    assert all(text in prompt for text in ("下班去接孩子", "看重守时", "话少", "接送时间"))
    assert "住哪？" not in prompt


def test_voice_and_realism_can_be_switched_independently():
    agent = {
        "id": 1,
        "name": "何宁",
        "state": {"stress": 0.97},
        "ext": {"big_five": {"n": 2.4, "a": -2.4, "channels": ["voice"]}},
    }
    anchor = anchor_block(agent, "diary")
    assert anchor

    def render(realism=True, enabled=True, voice=True):
        return ResidentInterview().prompt(
            agent,
            ["怎么想？"],
            {},
            "无",
            realism=realism,
            personality={"enabled": enabled, "channels": {"voice": voice, "prompt": False}},
        )

    assert anchor in render(realism=False) and "语气参考" not in render(realism=False)
    assert "语气参考" in render(voice=False) and anchor not in render(voice=False)
    assert anchor not in render(enabled=False)
    assert "0.97" not in render()
    agent["ext"]["big_five"]["channels"] = ["rules"]
    assert anchor not in render()
