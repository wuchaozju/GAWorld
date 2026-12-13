"""Play the built-in teaching cases with no model, city or persistent game data."""

import time
from unittest.mock import Mock

import pytest

from gaworld.accounts.context import USER
from gaworld.apps import research_api, serious_game_api
from gaworld.apps.game_jobs import JobStore
from gaworld.research import serious_game as sg
from gaworld.research.game_casting import match_roles
from gaworld.research.game_templates import make_game


@pytest.mark.parametrize(
    ("template_id", "kind", "rounds"), [("lift", "negotiation", 4), ("library", "scenario", 3)]
)
def test_template_is_independent_editable_and_needs_no_special_resident(
    template_id, kind, rounds, monkeypatch
):
    monkeypatch.setattr(sg, "save_game", lambda _: pytest.fail("the caller owns persistence"))
    monkeypatch.setattr(sg, "design_game", lambda *a, **kw: pytest.fail("templates need no design model"))
    game = make_game(template_id)
    assert game["template_id"] == template_id
    assert game["id"].startswith("sg-")
    assert game["provider"] == "" and game["created_at"] > 0
    spec = game["spec"]
    assert spec["schema_version"] == 2 and spec["game_type"] == kind
    assert "虚构教学案例" in game["description"] and "虚构教学案例" in spec["setting"]
    assert len(spec["roles"]) == 3 and len(spec["rounds"]) == rounds
    assert spec == sg.normalize_spec(spec)
    matches = match_roles(spec["roles"], [{"id": n} for n in range(1, 4)])
    assert {m["agent_id"] for m in matches} == {1, 2, 3}
    spec["roles"][0]["goal"] = "只改这份副本"
    other = make_game(template_id)
    assert other["id"] != game["id"]
    assert other["spec"]["roles"][0]["goal"] != spec["roles"][0]["goal"]


def test_unknown_case_is_rejected():
    with pytest.raises(ValueError, match="模板"):
        make_game("unknown")


def test_template_design_jobs_save_independent_copies_for_the_requesting_user(tmp_path, monkeypatch):
    monkeypatch.setattr(sg, "games_root", lambda: tmp_path)
    monkeypatch.setattr(serious_game_api, "_JOBS", JobStore("template-test"))
    llm = Mock(side_effect=AssertionError("copying a template must not invoke a model"))
    monkeypatch.setattr(serious_game_api, "_llm", llm)
    base = "/api/research/games"

    def copy_lift():
        data, status = research_api.handle_post(f"{base}/design", {"template_id": "lift"})
        assert status == 202
        path = f"{base}/jobs/{data['job_id']}"
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job, status = research_api.handle_get(path)
            assert status == 200
            if job["status"] != "running":
                assert job["status"] == "done", job.get("error")
                saved = sg.load_game(job["result"]["game_id"])
                assert saved == job["result"]["game"]
                assert saved["template_id"] == "lift"
                assert saved["owner_id"] == 41 and saved["owner"] == "主持人"
                return saved, path
            time.sleep(0.01)
        pytest.fail("template job did not finish")

    token = USER.set({"id": 41, "nickname": "主持人", "role": "member"})
    try:
        assert research_api.handle_post(f"{base}/design", {"template_id": "missing"})[1] == 400
        assert sg.list_games() == []
        first, job_path = copy_lift()
        first_path = f"{base}/{first['id']}"
        first["spec"]["title"] = "本班的改编"
        assert research_api.handle_post(f"{first_path}/update", {"spec": first["spec"]})[1] == 200
        second, _ = copy_lift()
        assert first["id"] != second["id"]
        assert second["spec"]["title"] == "老楼加装电梯"
        assert research_api.handle_get(first_path)[0]["spec"]["title"] == "本班的改编"
        assert len(research_api.handle_get(base)[0]["games"]) == 2
        USER.set({"id": 42, "nickname": "另一位成员", "role": "member"})
        assert research_api.handle_get(base)[0]["games"] == []
        assert research_api.handle_get(first_path)[1] == 404
        assert research_api.handle_get(job_path)[1] == 404
        llm.assert_not_called()
    finally:
        USER.reset(token)


def _human_session(template_id):
    game = make_game(template_id)
    seats = [{"role_id": r["id"], "kind": "human"} for r in game["spec"]["roles"]]
    return sg.new_session(game, seats)


def test_lift_distinguishes_proposals_from_signatures_and_private_limits():
    session = _human_session("lift")
    roles = session["spec"]["roles"]
    assert session["spec"]["negotiation"]["issues"] == ["费用分摊与噪声补偿"]
    for role in roles:
        assert {fact["disclosable"] for fact in role["private_facts"]} == {False, True}
    with pytest.raises(ValueError, match="披露"):
        sg.record_action(session, "ground", "私下条件", decision={"disclose_fact_ids": ["limit"]})

    for terms in ("隔声另议", "高层分担隔声费用"):
        decision = {"intent": "propose", "issue": "费用分摊与噪声补偿", "proposal_id": "plan", "terms": terms}
        sg.record_action(session, "upper", terms, decision=decision)
        sg.record_action(session, "ground", "可以入户测噪", decision={"disclose_fact_ids": ["window"]})
        sg.record_action(session, "manager", "我核对报价")
        sg.apply_resolution(session, '{"indicator_changes":{"authors":3}}')
        assert session["indicators"]["authors"] == 1
        assert session["outcome"]["kind"] == "ongoing"
        assert set(session["disclosed_facts"]) == {"ground:window"}
    for role in roles:
        sg.record_action(
            session,
            role["id"],
            "接受第二版",
            decision={"intent": "accept", "proposal_id": "plan", "proposal_version": 2},
        )
    sg.apply_resolution(session, "{}")
    assert session["outcome"]["kind"] == "agreement"
    assert session["status"] == "debriefing"


def test_library_all_rounds_allow_choices_with_estimated_indicators():
    session = _human_session("library")
    for index in range(3):
        current = sg.current_round(session)
        assert len(set(current["options"])) == 3
        choice = current["options"][0]
        for seat in session["seats"]:
            sg.record_action(session, seat["role_id"], "", choice=choice)
        record = sg.apply_resolution(session, '{"narration":"讨论本轮排期与分座"}')
        assert record["index"] == index
        assert all(move["choice"] == choice for move in record["actions"].values())
        assert set(record["indicator_sources"].values()) == {"model_estimate"}
    assert session["status"] == "debriefing"
