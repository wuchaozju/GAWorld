"""Classic games through the real session driver, using only a temporary game store."""

import json
from unittest.mock import Mock

import pytest

from gaworld.accounts import policy
from gaworld.accounts.context import USER
from gaworld.apps import serious_game_api as api
from gaworld.apps.game_jobs import JobStore
from gaworld.interview import roster
from gaworld.research import serious_game as sg
from gaworld.research.game_templates import make_game


@pytest.fixture(autouse=True)
def isolated_driver(tmp_path, monkeypatch):
    monkeypatch.setattr(sg, "games_root", lambda: tmp_path)
    monkeypatch.setattr(api, "_JOBS", JobStore("classic-test"))
    monkeypatch.setattr(api.ownership, "spawn", lambda run, *args, name: run(*args))
    monkeypatch.setattr(api, "_LLM_OVERRIDE", lambda *args: pytest.fail("unexpected model call"))
    monkeypatch.setattr(roster, "recruitment_population", lambda city: [{"id": 8, "name": "居民"}])
    monkeypatch.setattr(
        sg, "resident_persona", lambda city, agent_id, *, taken: {"agent_id": agent_id, "name": "居民"}
    )
    api.reset()
    yield
    api.reset()


def start(template, *, resident=None, step_mode=False):
    data, status = api.handle_post(f"{api.PREFIX}/design", {"template_id": template})
    assert status == 202
    job, status = api.handle_get(f"{api.PREFIX}/jobs/{data['job_id']}")
    assert status == 200 and job["status"] == "done"
    game = job["result"]["game"]
    assert game["spec"]["classic_id"] == template
    seats = [
        {"role_id": r["id"], "kind": "agent" if resident == r["id"] else "human"}
        for r in game["spec"]["roles"]
    ]
    preview, status = api.handle_post(f"{api.PREFIX}/{game['id']}/preview", {"seats": seats})
    assert status == 200
    table, status = api.handle_post(
        f"{api.PREFIX}/sessions",
        {
            "game_id": game["id"],
            "seats": seats,
            "step_mode": step_mode,
            "preview_hash": preview["preview_hash"],
        },
    )
    assert status == 200 and table["classic_id"] == template
    return table


def post(table, endpoint, index, expected=200, **fields):
    data, status = api.handle_post(
        f"{api.PREFIX}/sessions/{table['id']}/{endpoint}", {"round_index": index, **fields}
    )
    assert status == expected, data
    return data


def test_ultimatum_has_one_active_seat_at_a_time_even_after_restart():
    table = start("ultimatum", step_mode=True)
    first, second = (s["token"] for s in table["seats"])
    assert table["current_round"]["active_roles"] == ["p1"]
    assert table["current_round"]["options"] == [f"给乙 {n} 点" for n in range(11)]
    assert [s["active"] for s in table["seats"]] == [True, False]
    assert not api.view(table["id"], seat=second)["me"]["active"]
    post(table, "act", 0, 400, seat=second, choice="给乙 5 点")
    paused = post(table, "act", 0, seat=first, choice="给乙 5 点")
    assert paused["status"] == "paused"
    assert set(paused["rounds"][0]["actions"]) == {"p1"}
    api.reset()
    next_stage = post(table, "resume", 1)
    assert next_stage["current_round"]["active_roles"] == ["p2"]
    assert next_stage["rounds"][0]["actions"]["p1"]["choice"] == "给乙 5 点"
    post(table, "act", 0, 400, seat=second, choice="接受")
    post(table, "act", 1, 400, seat=first, choice="接受")
    done = post(table, "act", 1, seat=second, choice="接受")
    assert done["status"] == "finished"
    assert done["indicators"] == {"p1": 5, "p2": 5}
    assert set(done["rounds"][1]["actions"]) == {"p2"}
    assert done["debrief"]["summary"] and not done["debrief"]["scores"]
    assert sg.load_session(table["id"])["indicators"] == done["indicators"]
    markdown = api.export(table["id"])["markdown"]
    assert done["debrief"]["summary"] in markdown
    assert all(r["classic_result"]["narration"] in markdown for r in done["rounds"])
    assert first not in markdown and second not in markdown


def test_choice_required_and_unrevealed_until_everyone_acts():
    table = start("prisoners_dilemma")
    first, second = (s["token"] for s in table["seats"])
    post(table, "act", 0, 400, seat=first, action="合作")
    post(table, "act", 0, 400, seat=first, choice="不合作")
    mine = post(table, "act", 0, seat=first, choice="合作", action="SIDE_CHANNEL")
    assert mine["me"]["my_action"]["choice"] == "合作"
    assert "SIDE_CHANNEL" not in str(sg.load_session(table["id"]))
    other = api.view(table["id"], seat=second)
    assert "open_actions" not in other and not other["rounds"] and not other["me"]["my_action"]
    assert first not in str(other)
    assert other["indicators"] == {"p1": 0, "p2": 0}
    closed = post(table, "act", 0, seat=second, choice="背叛")
    assert closed["rounds"][0]["actions"]["p1"]["choice"] == "合作"
    assert closed["rounds"][0]["classic_result"]["payoffs"] == closed["indicators"]
    post(table, "act", 0, 400, seat=second, choice="合作")
    before = closed["indicators"]
    for index in range(1, 5):
        post(table, "act", index, seat=first, choice="合作")
        closed = post(table, "act", index, seat=second, choice="合作")
    assert closed["status"] == "finished"
    assert closed["indicators"] == {rid: value + 12 for rid, value in before.items()}


def test_skipping_a_contributor_does_not_count_as_a_zero_contribution():
    table = start("public_goods")
    for seat in table["seats"][:3]:
        post(table, "act", 0, seat=seat["token"], choice="投入 10 点")
    view = post(table, "resolve", 0)
    assert view["round_index"] == 1 and view["status"] == "acting"
    record = view["rounds"][0]
    assert record["actions"]["p4"]["skipped"]
    assert not record["classic_result"]["valid"]
    assert not any(view["indicators"].values())
    assert record["choice_counts"]["投入 0 点"] == 0


@pytest.mark.parametrize("template", ["trust", "ultimatum"])
def test_missing_transfer_never_creates_a_fictional_second_stage(template):
    table = start(template)
    done = post(table, "resolve", 0)
    assert done["status"] == "finished"
    assert len(done["rounds"]) == 1 and set(done["rounds"][0]["actions"]) == {"p1"}
    assert not done["rounds"][0]["classic_result"]["valid"]
    assert done["indicators"] == {"p1": 0, "p2": 0}


def test_zero_transfer_is_complete_without_calling_the_resident_or_pausing():
    table = start("trust", resident="p2", step_mode=True)
    done = post(table, "act", 0, seat=table["seats"][0]["token"], choice="转出 0 点")
    assert done["status"] == "finished" and done["outcome"]["kind"] == "completed"
    assert len(done["rounds"]) == 1 and done["rounds"][0]["classic_result"]["valid"]
    assert done["indicators"] == {"p1": 10, "p2": 0}


def test_dictator_passive_resident_cannot_block_the_split_or_require_a_model():
    table = start("dictator", resident="p2")
    assert table["current_round"]["options"] == [f"给乙 {n} 点" for n in range(11)]
    result = post(table, "act", 0, seat=table["seats"][0]["token"], choice="给乙 9 点")
    assert result["status"] == "finished"
    assert result["indicators"] == {"p1": 1, "p2": 9}
    assert set(result["rounds"][0]["actions"]) == {"p1"}


def test_a_model_ruling_cannot_change_either_the_split_or_the_debrief():
    session = sg.new_session(
        make_game("dictator"), [{"role_id": rid, "kind": "human"} for rid in ("p1", "p2")]
    )
    sg.record_action(session, "p1", "", choice="给乙 2 点")
    raw = '{"indicator_changes":{"p1":0,"p2":10},"narration":"FAKE_RESULT","summary":"FAKE_SUMMARY"}'
    record = sg.apply_resolution(session, raw)
    assert record["indicator_changes"] == {"p1": 8, "p2": 2}
    assert set(record["indicator_sources"].values()) == {"registered_rules"}
    assert "FAKE_RESULT" not in record["narration"]
    sg.apply_debrief(session, raw)
    assert "FAKE_SUMMARY" not in session["debrief"]["summary"]
    assert session["debrief"]["questions"] == session["spec"]["debrief_questions"]


def test_resident_only_called_after_transfer_and_cannot_add_a_public_message(monkeypatch):
    model = Mock(return_value='{"choice":"返还 40%", "action":"SIDE_CHANNEL", "thought":"PRIVATE_NOTE"}')
    monkeypatch.setattr(api, "_LLM_OVERRIDE", model)
    table = start("trust", resident="p2")
    model.assert_not_called()
    done = post(table, "act", 0, seat=table["seats"][0]["token"], choice="转出 6 点")
    assert done["status"] == "finished"
    assert model.call_count == 1
    prompt, task, _ = model.call_args.args
    assert task == "act" and "转出 6 点" in prompt
    assert done["rounds"][1]["actions"]["p2"]["choice"] == "返还 40%"
    assert "SIDE_CHANNEL" not in str(done) and "PRIVATE_NOTE" not in str(done)


def test_invalid_resident_response_requires_host_retry_and_preserves_the_offer(monkeypatch):
    model = Mock(side_effect=['{"choice":"不接受", "action":"PRIVATE_NOTE"}', '{"choice":"拒绝"}'])
    monkeypatch.setattr(api, "_LLM_OVERRIDE", model)
    table = start("ultimatum", resident="p2")
    failed = post(table, "act", 0, seat=table["seats"][0]["token"], choice="给乙 8 点")
    assert failed["status"] == "failed" and "retry_stage" not in failed
    assert "PRIVATE_NOTE" not in str(sg.load_session(table["id"]))
    api.reset()
    host = api.view(table["id"], host=True)
    assert host["retry_stage"] == "acting" and not host["open_actions"]
    assert len(host["rounds"]) == 1 and host["indicators"] == {"p1": 0, "p2": 0}
    done = post(table, "resume", 1, retry_stage="acting")
    assert done["status"] == "finished" and len(done["rounds"]) == 2
    assert done["rounds"][0] == host["rounds"][0]
    assert done["rounds"][1]["actions"]["p2"]["choice"] == "拒绝"
    assert done["indicators"] == {"p1": 0, "p2": 0}
    assert model.call_count == 2


def test_host_cannot_rewrite_a_fixed_payoff_schedule_or_extend_it():
    table = start("stag_hunt")
    saved = sg.load_session(table["id"])
    post(table, "intervene", 0, 400, id="raise", text="临时加分", indicator_changes={"p1": 6})
    assert saved == sg.load_session(table["id"])
    post(table, "pause", 0)
    post(table, "resume", 0, 400, extra_rounds=2)
    resumed = post(table, "resume", 0)
    assert resumed["round_count"] == 3 and resumed["status"] == "acting"


def test_design_update_cannot_add_or_remove_classic_rules():
    scenario = make_game("library")
    classic = make_game("dictator")
    for game, replacement in ((classic, scenario), (scenario, classic)):
        sg.save_game(game)
        update = f"{api.PREFIX}/{game['id']}/update"
        assert api.handle_post(update, {"spec": replacement["spec"]})[1] == 400
        assert sg.load_game(game["id"]) == game


def test_generated_design_cannot_claim_the_identity_of_a_fixed_template():
    model = Mock(return_value=json.dumps({"spec": make_game("dictator")["spec"]}))
    with pytest.raises(ValueError):
        sg.design_game("自定义场景", model)
    assert not sg.list_games()


def test_quota_gate_uses_saved_rules_and_actual_decision_makers():
    design = api.PREFIX + "/design"
    path = api.PREFIX + "/sessions"
    assert policy.model_free_request(design, {"template_id": "trust"})
    assert not policy.model_free_request(design, {"description": "trust"})
    token = USER.set({"id": 15, "role": "member"})
    try:
        games = {}
        for name in ("trust", "dictator", "library"):
            game = make_game(name)
            game["owner_id"] = 15
            sg.save_game(game)
            games[name] = game["id"]
        first = {"role_id": "p1", "kind": "human"}
        second = {"role_id": "p2", "kind": "human"}
        request = {"game_id": games["trust"], "seats": [first, second]}
        assert policy.model_free_request(path, request)
        assert not policy.model_free_request(path, {**request, "seats": [first], "classic_id": "dictator"})
        assert not policy.model_free_request(path, {**request, "game_id": games["library"]})
        assert not policy.model_free_request(path, {**request, "seats": [first, second, {"role_id": "p2"}]})
        assert policy.model_free_request(path, {"game_id": games["dictator"], "seats": [first]})
        USER.set({"id": 20, "role": "member"})
        assert not policy.model_free_request(path, request)
    finally:
        USER.reset(token)
