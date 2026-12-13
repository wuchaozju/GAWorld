"""Round-bound seat actions and recovery through the serious-game HTTP delegate."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest

from gaworld.accounts.context import USER
from gaworld.apps import serious_game_api as api
from gaworld.research import serious_game as sg


@pytest.fixture
def table(tmp_path, monkeypatch):
    # Drive each request synchronously against an isolated session store.
    api.reset()
    monkeypatch.setattr(sg, "games_root", lambda: tmp_path)
    monkeypatch.setattr(api.ownership, "spawn", lambda run, *args, name: run(*args))
    monkeypatch.setattr(api, "_LLM_OVERRIDE", lambda *_: "{}")
    spec = sg.normalize_spec(
        {
            "schema_version": 2,
            "title": "公共空间协商",
            "roles": [{"id": "a", "name": "住户"}, {"id": "b", "name": "物业"}],
            "rounds": [{"prompt": "了解情况"}, {"prompt": "沟通方案"}],
        }
    )
    session = sg.new_session(
        {"id": "meeting", "spec": spec},
        [{"role_id": role, "kind": "human"} for role in ("a", "b")],
    )
    sg.save_session(session)
    yield api._get(session["id"])
    api.reset()


def post(table, endpoint, **body):
    return api.handle_post(f"{api.PREFIX}/sessions/{table['id']}/{endpoint}", body)


def test_double_submit_cannot_play_the_next_round(table):
    # The final human move can race another browser tab submitting the same draft.
    first, last = table["seats"]
    assert post(table, "act", seat=first["token"], action="支持")[1] == 200  # legacy body
    ready = Barrier(2)

    def send(_):
        ready.wait(timeout=5)
        return post(table, "act", seat=last["token"], action="先讨论", round_index=0)[1]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(send, range(2))) == [200, 400]
    assert table["round_index"] == 1
    assert table["rounds"][0]["actions"]["b"]["action"] == "先讨论"
    assert table["actions"] == {}
    assert post(table, "act", seat=last["token"], action="先讨论", round_index=0)[1] == 400
    assert post(table, "act", seat=last["token"], action="已讨论", round_index=1)[1] == 200


@pytest.mark.parametrize("stale", ["resolve", "pause", "resume", "finish", "intervene"])
def test_stale_host_requests_do_not_touch_the_next_round(table, stale):
    assert post(table, "resolve", round_index=0)[1] == 200
    if stale in {"resume", "finish"}:
        assert post(table, "pause", round_index=1)[1] == 200
    saved = sg.load_session(table["id"])
    body, status = post(table, stale, round_index=0, id="late", text="临时通知")
    assert status == 400 and "轮" in body["error"]
    assert table == saved == sg.load_session(table["id"])


def test_waiting_driver_cannot_strand_pause_or_hide_control_changes(table):
    # The driver has decided to wait, but has not yet relinquished its slot.
    api._DRIVING.add(table["id"])
    paused, _ = post(table, "pause", round_index=0)
    assert paused["status"] == "paused"
    api._DRIVING.clear()
    data, _ = post(table, "intervene", round_index=0, id="notice", text="临时通知")
    assert data["updated_at"] > paused["updated_at"]
    assert data["interventions"][0]["text"] == "临时通知"
    assert post(table, "resume", round_index=0)[0]["status"] == "acting"


def test_intervention_receipt_survives_round_change_without_applying_twice(table):
    event = {"round_index": 0, "id": "notice", "text": "临时通知"}
    assert post(table, "intervene", **event)[1] == 200
    assert post(table, "resolve", round_index=0)[1] == 200
    original = sg.load_session(table["id"])
    data, status = post(table, "intervene", **event)
    assert status == 200 and len(data["interventions"]) == 1
    assert table == original


@pytest.mark.parametrize(
    ("fails", "stage", "expected"),
    [
        ("act", "acting", ["act", "act", "resolve", "debrief"]),
        ("resolve", "resolving", ["act", "resolve", "resolve", "debrief"]),
        ("debrief", "debriefing", ["act", "resolve", "debrief", "debrief"]),
    ],
)
def test_host_retries_only_the_failed_call_after_restart(table, monkeypatch, fails, stage, expected):
    sid = table["id"]
    table["owner_id"] = 1
    table["spec"]["rounds"] = table["spec"]["rounds"][:1]
    player, resident = table["seats"]
    resident.update(kind="agent", persona={"agent_id": 5, "name": "居民"})
    tasks = []

    def model(prompt, task, provider):
        tasks.append(task)
        if task == fails and tasks.count(task) == 1:
            raise TimeoutError("PRIVATE_PROMPT_AND_CREDENTIALS")
        return '{"action":"同意协商","narration":"进行了协商","summary":"继续讨论"}'

    monkeypatch.setattr(api, "_LLM_OVERRIDE", model)
    mine, status = post(table, "act", seat=player["token"], action="原始行动", round_index=0)
    assert status == 200 and mine["status"] == "failed"
    assert "retry_stage" not in mine and "PRIVATE_PROMPT" not in str(mine)
    assert "PRIVATE_PROMPT" not in str(sg.load_session(sid))
    api.reset()
    host = api.view(sid, host=True)
    assert host["retry_stage"] == stage
    params = {"retry_stage": stage, "round_index": host["round_index"]}
    token = USER.set({"role": "member", "id": 2})
    try:
        assert post(table, "resume", **params)[1] == 404
    finally:
        USER.reset(token)
    assert post(table, "resume", retry_stage="wrong")[1] == 400
    final, status = post(table, "resume", **params)
    assert status == 200 and final["status"] == "finished"
    assert "retry_stage" not in final and not final["error"]
    assert len(final["rounds"]) == 1
    assert final["rounds"][0]["actions"]["a"]["action"] == "原始行动"
    assert post(table, "resume", **params)[1] == 400
    assert tasks == expected


def test_nonmodel_errors_are_not_replayed_or_exposed_to_seats(table, monkeypatch):
    monkeypatch.setattr(sg, "apply_resolution", Mock(side_effect=RuntimeError("PRIVATE_STATE")))
    data, _ = post(table, "resolve")
    assert data["status"] == "failed" and "retry_stage" not in data
    assert post(table, "resume", retry_stage="resolving")[1] == 400
    mine = api.view(table["id"], seat=table["seats"][0]["token"])
    assert "PRIVATE_STATE" not in str(mine)
    assert api.handle_get(f"{api.PREFIX}/sessions/{table['id']}", {"seat": "wrong"})[1] != 200


def test_skipped_human_is_not_a_decision_to_maintain(table):
    table["spec"]["indicators"] = [{"id": "trust", "name": "信任", "initial": 50, "min": 0, "max": 100}]
    table["spec"]["rules"] = [
        {
            "id": "delay",
            "actor": "a",
            "intent": "maintain",
            "target": "indicator:trust",
            "delta": -1,
            "source": "教学规则",
        }
    ]
    table["spec"] = sg.normalize_spec(table["spec"])
    table["indicators"]["trust"] = 50
    view, status = post(table, "resolve", round_index=0)
    assert status == 200 and view["indicators"]["trust"] == 50
    absent = view["rounds"][0]["actions"]["a"]
    assert absent.get("skipped") and "decision" not in absent
    assert post(table, "act", round_index=1, seat=table["seats"][0]["token"], action="我维持原条件")[1] == 200
    view, status = post(table, "resolve", round_index=1)
    assert status == 200 and view["indicators"]["trust"] == 49


@pytest.mark.parametrize("choice", ["不赞成12 晚全馆", "全馆"])
def test_agent_must_choose_an_exact_option_to_count_as_a_vote(table, choice, monkeypatch):
    table["spec"]["game_type"] = "scenario"
    table["spec"]["rounds"][0]["options"] = ["12 晚全馆", "8 晚阅览室和 8 晚全馆"]
    table["seats"][1].update(kind="agent", persona={"agent_id": 5, "name": "居民"})
    monkeypatch.setattr(
        api,
        "_LLM_OVERRIDE",
        lambda prompt, task, provider: '{"choice":"' + choice + '"}' if task == "act" else "{}",
    )
    data, status = post(table, "act", seat=table["seats"][0]["token"], action="需要更多信息")
    assert status == 200
    closed = data["rounds"][0]
    assert sum(closed["choice_counts"].values()) == 0
    assert choice in closed["actions"]["b"]["action"]
