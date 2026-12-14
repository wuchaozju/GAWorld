"""Public facts and recorded decisions, from a simultaneous round to the debrief."""

import copy
import json

import pytest

from gaworld.research import game_interventions
from gaworld.research import serious_game as sg


def session(game_type="negotiation", rounds=4, rules=None):
    spec = sg.normalize_spec(
        {
            "schema_version": 2,
            "game_type": game_type,
            "roles": [
                {
                    "id": "a",
                    "name": "甲方",
                    "private": "保密底线",
                    "goal": "隐含目标",
                    "private_facts": [
                        {"id": "cost", "text": "报价三千元", "disclosable": True},
                        {"id": "secret", "text": "私人存款"},
                    ],
                },
                {"id": "b", "name": "乙方"},
            ],
            "indicators": [
                {"id": "access", "name": "通行率", "initial": 50},
                {"id": "trust", "name": "信任", "initial": 50},
            ],
            "rules": rules or [],
            "negotiation": {"required_roles": ["a", "b"], "issues": ["fee"]},
            "rounds": [{"title": f"第{i + 1}幕", "event": "说明情况"} for i in range(rounds)],
            "scoring": ["解释", "应对"],
        }
    )
    return sg.new_session({"id": "g", "spec": spec}, [{"role_id": role, "kind": "human"} for role in "ab"])


def move(s, role, intent="maintain", **fields):
    sg.record_action(s, role, "请查收", decision={"intent": intent, **fields}, thought="不想让别人知道")


def test_resolver_sees_effective_decisions_only_after_simultaneous_moves():
    s = session()
    s["status"] = "paused"
    game_interventions.enqueue(s, {"id": "pub", "text": "公开调价", "visibility": "public"})
    game_interventions.enqueue(s, {"id": "priv", "text": "私下通知甲方", "visibility": "a"})
    game_interventions.resume(s)
    move(s, "a", "propose", proposal_id="plan", issue="fee", terms="三户分摊", disclose_fact_ids=["cost"])
    agent = sg.agent_prompt(s, s["seats"][1])
    assert "必需签署方" in agent and "提案人" in agent
    assert "三户分摊" not in agent and "报价三千元" not in agent
    move(s, "b", "ask", target_role_id="a")
    before = copy.deepcopy(s)
    resolver = sg.resolve_prompt(s)
    assert s == before
    assert "target_role_id" in resolver and "三户分摊" in resolver
    assert '"version": 1' in resolver
    assert not sg.public_view(s)["disclosed_facts"]
    sg.apply_resolution(s, '{"narration":"继续讨论","indicator_changes":{"trust":2}}')
    move(s, "a", "accept", proposal_id="plan", proposal_version=1, disclose_fact_ids=["cost"])
    move(s, "b", "accept", proposal_id="plan", proposal_version=1)
    assert "agreement" in sg.resolve_prompt(s)
    sg.apply_resolution(s, '{"narration":"已确认"}')
    assert s["disclosed_facts"]["a:cost"]["round"] == 0
    for prompt in (resolver, sg.debrief_prompt(s)):
        assert "三户分摊" in prompt and "报价三千元" in prompt and "公开调价" in prompt
        assert "model_estimate" in prompt
        for secret in ("保密底线", "隐含目标", "私人存款", "不想让别人知道", "私下通知甲方"):
            assert secret not in prompt
    markdown = sg.export_markdown(s)
    assert "proposal_version" in markdown and "报价三千元" in markdown and "模型估计" in markdown
    assert all(seat["token"] not in markdown for seat in s["seats"])


@pytest.mark.parametrize("intent", ["accept", "reject"])
def test_same_round_revision_marks_invalid_decisions_and_does_not_trigger_payoffs(intent):
    s = session(
        rules=[
            {
                "id": "test",
                "actor": "b",
                "intent": intent,
                "target": "indicator:access",
                "delta": 10,
                "source": "设定",
            }
        ]
    )
    move(s, "a", "propose", proposal_id="p", issue="fee", terms="原版")
    move(s, "b")
    sg.apply_resolution(s, "{}")
    move(s, "b", intent, proposal_id="p", proposal_version=1)
    move(s, "a", "propose", proposal_id="p", issue="fee", terms="新版")
    prompt = sg.resolve_prompt(s)
    assert "v1" in prompt and "v2" in prompt and "未生效" in prompt
    assert "registered_rules" in prompt
    assert not s["decision_errors"] and s["proposals"]["p"]["version"] == 1
    record = sg.apply_resolution(s, '{"indicator_changes":{"access":30}}')
    assert record["decision_errors"][0]["role_id"] == "b"
    assert record["decision_errors"][0]["proposal_id"] == "p"
    assert record["indicator_changes"]["access"] == 0 and not record["rule_audit"]
    assert record["indicator_sources"]["access"] == "registered_rules"
    for text in (sg.agent_prompt(s, s["seats"][1]), sg.debrief_prompt(s), sg.export_markdown(s)):
        assert "v1" in text and "v2" in text and "未生效" in text


def test_scenario_has_no_negotiation_verdict_and_uses_all_extended_rounds():
    s = session("scenario", rounds=10)
    s["status"] = "paused"
    game_interventions.resume(s, extra_rounds=2)
    for i in range(12):
        move(s, "a", disclose_fact_ids=["cost"] if i == 0 else [])
        move(s, "b")
        sg.apply_resolution(s, '{"narration":"场景在变化"}')
    assert s["status"] == "debriefing" and s["outcome"]["kind"] == "completed"
    assert sg.public_view(s)["disclosed_facts"]["a:cost"]["text"] == "报价三千元"
    debrief = sg.debrief_prompt(s)
    assert "第1幕" in debrief and "第12轮" in debrief
    assert "甲方" in debrief and "role_id=a" in debrief
    assert "签约" not in debrief and "unresolved" not in debrief
    assert "协商结局" not in sg.export_markdown(s)


def test_incomplete_and_duplicate_scores_do_not_invent_performance():
    s = session("scenario", rounds=1)
    raw = json.dumps(
        {
            "summary": "课堂讨论",
            "scores": [
                {"role_id": "b", "scores": {"解释": "缺失", "应对": False}},
                {"role_id": "a", "scores": {"解释": 4}},
                {"role_id": "a", "scores": {"解释": 2, "应对": 1}},
                {"role_id": "unknown", "scores": {"解释": 3}},
            ],
        }
    )
    rows = sg.apply_debrief(s, raw)["scores"]
    assert len(rows) == 2
    by_role = {row["role_id"]: row for row in rows}
    assert by_role["a"]["scores"] == {"解释": 4, "应对": None}
    assert by_role["b"]["scores"] == {"解释": None, "应对": None}
    assert all(row["total"] is None for row in rows)
    assert "| 甲方 | 4 | — | — |" in sg.export_markdown(s)


def test_structured_replies_without_an_action_do_not_broadcast_private_fields():
    for raw in ('{"thought":"秘密"}', '{"thought":"秘密", "action":', '```json\n{"thought":"秘密"'):
        assert "秘密" not in sg.parse_agent_action(raw, [])["action"]


def test_choice_count_excludes_free_text_and_is_never_visible_to_a_pending_seat():
    s = session("scenario", rounds=1)
    s["spec"]["rounds"][0]["options"] = ["延长", "缩短"]
    sg.record_action(s, "a", "", choice="延长")
    assert not sg.public_view(s, seat_token=s["seats"][1]["token"])["rounds"]
    sg.record_action(s, "b", "我支持延长，但未作选择")
    assert '"延长": 1' in sg.resolve_prompt(s)
    sg.apply_resolution(s, '{"narration":"讨论中","choice_counts":{"延长":2}}')
    assert sg.public_view(s)["rounds"][0]["choice_counts"] == {"延长": 1, "缩短": 0}
    assert '"缩短": 0' in sg.debrief_prompt(s)
    assert "延长 1 票" in sg.export_markdown(s)


def test_host_may_end_before_first_action_and_after_loading_older_records():
    s = session()
    s["status"] = "debriefing"
    s["outcome"]["kind"] = "host_ended"
    assert "host_ended" in sg.debrief_prompt(s)
    assert "主持提前结束" in sg.export_markdown(s)
    s["status"] = "acting"
    move(s, "a")
    move(s, "b")
    sg.apply_resolution(s, '{"role_outcomes":{"a":"角色秘密"}}')
    del s["decision_errors"]
    assert "角色秘密" not in sg.debrief_prompt(s)
    assert "角色秘密" not in json.dumps(sg.public_view(s), ensure_ascii=False)
    assert "角色秘密" not in sg.agent_prompt(s, s["seats"][1])
    assert (
        "角色秘密" in sg.public_view(s, seat_token=s["seats"][0]["token"])["rounds"][0]["role_outcomes"]["a"]
    )


def test_visibility_requires_explicit_boolean_and_unique_fact_identifiers():
    spec = session()["spec"]
    role = spec["roles"][0]
    role["goal_public"] = "false"
    role["private_facts"][0]["disclosable"] = "false"
    normalized = sg.normalize_spec(spec)["roles"][0]
    assert not normalized["goal_public"] and not normalized["private_facts"][0]["disclosable"]
    role["private_facts"][1]["id"] = " cost "
    with pytest.raises(ValueError, match="重复"):
        sg.normalize_spec(spec)


def test_public_role_can_receive_private_events_without_broadcasting():
    spec = sg.normalize_spec(
        {
            "schema_version": 2,
            "roles": [{"id": "public", "name": "居民代表"}, {"id": "manager", "name": "经理"}],
            "rounds": [{"event": "公开听证"}],
        }
    )
    s = sg.new_session(
        {"id": "g", "spec": spec}, [{"role_id": r["id"], "kind": "human"} for r in spec["roles"]]
    )
    s["status"] = "paused"
    game_interventions.enqueue(s, {"id": "one", "text": "私下通知", "visibility": "role:public"})
    game_interventions.enqueue(s, {"id": "all", "text": "公告", "visibility": "public"})
    mine, other = [sg.public_view(s, seat_token=seat["token"]) for seat in s["seats"]]
    assert [e["text"] for e in mine["interventions"]] == ["私下通知", "公告"]
    assert [e["text"] for e in other["interventions"]] == ["公告"]
    assert "私下通知" not in sg.debrief_prompt(s)
    assert "私下通知" not in sg.agent_prompt(s, s["seats"][1])
