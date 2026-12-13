"""Exercise the dashboard routes, resident decisions and ledger as one workflow."""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from threading import Barrier
from unittest.mock import Mock

import pytest

from gaworld.accounts import policy
from gaworld.accounts.context import USER, WORLD
from gaworld.apps import job_board_api as api
from gaworld.apps.routes import Download, dispatch_get, dispatch_post
from gaworld.work.job_payouts import payouts_by_agent
from gaworld.worlds import paths

BOARD = "/api/job-board"
OWNER = {"id": 17, "role": "member"}
WORLD_A = {"id": "w000000aa", "owner_id": 17}
SPEC = {
    "scope": WORLD_A["id"],
    "title": "社区合唱团招募",
    "brief": "写一份周三晚七点在礼堂排练的招募启事。",
    "criteria": "写明时间和地点",
    "skills": ["文案", "合唱"],
    "reward": 240,
    "format": "txt",
}
ROSTER = [
    {"agent_id": 8, "name": "周青", "job": "店员", "skills": [], "interests": ["合唱"]},
    {"agent_id": 2, "name": "方宁", "job": "编辑", "skills": ["文案"], "interests": []},
]
YES = '{"accept":true,"reason":"我熟悉合唱排练，愿意接单。"}'
NO = '{"accept":false,"reason":"这周没有空。"}'
DRAFT = "一起来唱歌！周三晚七点，礼堂见。"


@pytest.fixture
def model(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(api.job_candidates, "roster", lambda: ROSTER)
    mock = Mock()
    monkeypatch.setattr(api, "call_llm", mock)
    spawn = api.ownership.spawn

    def wait_for_worker(*args, **kwargs):
        worker = spawn(*args, **kwargs)
        worker.join(timeout=5)
        assert not worker.is_alive()
        return worker

    monkeypatch.setattr(api.ownership, "spawn", wait_for_worker)
    user, world = USER.set(OWNER), WORLD.set(WORLD_A)
    try:
        yield mock
    finally:
        WORLD.reset(world)
        USER.reset(user)


def publish(model, *replies):
    model.side_effect = replies
    # A publisher cannot choose the worker, the owner or the paid state.
    body, code = dispatch_post(BOARD, {**SPEC, "owner_id": 42, "agent_id": 99, "status": "paid"})
    assert code == 202
    return BOARD + "/" + body["job_id"]


def read(path, **query):
    body, code = dispatch_get(path, {key: [str(value)] for key, value in query.items()})
    assert code == 200
    return body


def test_residents_choose_then_revise_with_the_same_worker_and_keep_each_file(model):
    assert read(BOARD)["jobs"] == []
    feedback = "补充无需报名"
    final = DRAFT + "无需报名。"
    path = publish(model, NO, YES, DRAFT, final)
    job = read(path)
    assert job["status"] == "delivered" and job["version"] == 1
    assert [(d["agent_id"], d["accepted"]) for d in job["decisions"]] == [(2, False), (8, True)]
    assert job["resident"]["agent_id"] == 8
    assert job["decisions"][1]["matched_interests"] == ["合唱"]
    assert job["content"] == DRAFT + "\n"
    assert not {"worker", "owner", "owner_id"} & job.keys()
    assert read(BOARD)["jobs"][0]["name"] == "周青"
    assert dispatch_post(path + "/revise", {"version": 1, "feedback": " "})[1] == 400
    assert dispatch_post(path + "/revise", {"version": 1, "feedback": feedback})[1] == 202
    revised = read(path)
    assert revised["content"] == final + "\n"
    assert [(d["version"], d["feedback"]) for d in revised["deliveries"]] == [(2, feedback), (1, "")]
    assert [c.kwargs["agent_id"] for c in model.call_args_list] == [2, 8, 8, 8]
    assert all(text in model.call_args.args[0] for text in (feedback, DRAFT, SPEC["brief"], SPEC["criteria"]))
    latest = read(path + "/download")
    assert isinstance(latest, Download) and latest.filename.endswith("-v2.txt")
    assert latest.content.decode() == revised["content"]
    assert read(path + "/download", version=1).content.decode() == job["content"]
    for version in ("0", "3", "../1", "1.5"):
        assert dispatch_get(path + "/download", {"version": [version]})[1] == 404
    for version in (1, 3, "2", None):
        assert dispatch_post(path + "/accept", {"version": version})[1] == 409
        assert dispatch_post(path + "/revise", {"version": version, "feedback": feedback})[1] == 409
    assert payouts_by_agent(paths.run_root()) == {}
    paid, code = dispatch_post(path + "/accept", {"version": 2})
    assert code == 200 and paid["status"] == "paid"
    assert payouts_by_agent(paths.run_root()) == {8: {job["id"]: 240}}


def test_unclaimed_is_not_delivered_or_paid_and_can_be_offered_again(model):
    path = publish(model, NO, NO, YES, DRAFT)
    job = read(path)
    assert job["status"] == "unclaimed" and not job["resident"]
    assert len(job["decisions"]) == 2 and model.call_count == 2
    assert not job["deliveries"] and dispatch_get(path + "/download", {})[1] == 404
    assert dispatch_post(path + "/accept", {"version": 0})[1] == 409
    assert payouts_by_agent(paths.run_root()) == {}
    assert dispatch_post(path + "/retry", {})[1] == 202
    assert read(path)["resident"]["agent_id"] == 2
    assert read(path)["status"] == "delivered"
    assert dispatch_post(path + "/retry", {})[1] == 409


def test_failed_choice_and_failed_revision_are_recoverable_without_replacing_the_draft(model):
    path = publish(model, "{}", YES, DRAFT, RuntimeError("private provider error"), "第二稿")
    failed = read(path)
    assert failed["status"] == "failed" and failed["error"] == "invalid"
    assert not failed["decisions"] and not failed["resident"]
    assert dispatch_post(path + "/retry", {})[1] == 202
    feedback = {"version": 1, "feedback": "改为两句"}
    assert dispatch_post(path + "/revise", feedback)[1] == 202
    failed = read(path)
    assert failed["status"] == "failed" and failed["error"] == "model"
    assert failed["version"] == 1 and failed["content"] == DRAFT + "\n"
    assert dispatch_post(path + "/accept", {"version": 1})[1] == 409
    assert dispatch_post(path + "/retry", {})[1] == 202
    assert feedback["feedback"] in model.call_args.args[0] and DRAFT in model.call_args.args[0]
    assert read(path)["content"] == "第二稿\n" and read(path)["version"] == 2
    assert model.call_count == 5 and not payouts_by_agent(paths.run_root())


def test_interrupted_worker_can_be_retried_and_cannot_overwrite_the_replacement(model, monkeypatch):
    pending = []
    with monkeypatch.context() as paused:
        paused.setattr(api.ownership, "spawn", lambda fn, *args, name: pending.append((fn, args)))
        path = publish(model, YES, DRAFT, NO, NO)
    old_worker, args = pending.pop()
    try:
        assert read(path)["status"] == "matching"
        assert dispatch_post(path + "/retry", {})[1] == 409
        monkeypatch.setattr(api.store, "_INSTANCE", "restarted-process")
        assert read(path)["error"] == "interrupted"
        assert dispatch_post(path + "/retry", {})[1] == 202
        assert read(path)["status"] == "delivered"
    finally:
        old_worker(*args)
    assert read(path)["status"] == "delivered" and read(path)["content"] == DRAFT + "\n"


def test_repeated_and_concurrent_accepts_have_one_receipt_and_lock_the_job(model):
    path = publish(model, YES, DRAFT)
    barrier = Barrier(4, timeout=5)

    def accept():
        barrier.wait()
        return dispatch_post(path + "/accept", {"version": 1, "agent_id": 99, "reward": 9999})

    with ThreadPoolExecutor(max_workers=4) as workers:
        calls = [workers.submit(copy_context().run, accept) for _ in range(4)]
        results = [call.result() for call in calls]
    job = read(path)
    assert job["status"] == "paid" and job["paid_at"] > 0
    assert all(result == (job, 200) for result in results)
    assert dispatch_post(path + "/accept", {"version": 1}) == (job, 200)
    assert dispatch_post(path + "/accept", {"version": True})[1] == 409
    assert dispatch_post(path + "/retry", {})[1] == 409
    assert dispatch_post(path + "/revise", {"version": 1, "feedback": "修改"})[1] == 409
    assert payouts_by_agent(paths.run_root()) == {2: {job["id"]: 240}}


def test_world_and_user_visibility_scope_and_quota(model):
    board = read(BOARD)
    assert board["can_post"] and board["scope"] == WORLD_A["id"]
    path = publish(model, YES, DRAFT)
    other = {"id": 42, "role": "member"}
    for endpoint in (BOARD, path + "/accept", path + "/retry", path + "/revise"):
        level = policy.required("POST", endpoint)
        assert level == "world" and policy.allows(OWNER, level, WORLD_A)
        assert not policy.allows(other, level, WORLD_A) and not policy.allows(OWNER, level, None)
        assert policy.quota_gated(endpoint) == (endpoint != path + "/accept")
    USER.set(other)
    assert not read(BOARD)["can_post"] and not read(BOARD)["jobs"]
    assert dispatch_get(path, {})[1] == dispatch_get(path + "/download", {})[1] == 404
    assert dispatch_post(path + "/accept", {"version": 1})[1] == 404
    USER.set({"role": "admin", "id": 1})
    assert read(path)["content"] == DRAFT + "\n"
    USER.set(OWNER)
    WORLD.set({**WORLD_A, "id": "w000000bb"})
    assert read(BOARD)["jobs"] == []
    assert dispatch_get(path, {})[1] == dispatch_get(path + "/download", {})[1] == 404
    assert dispatch_post(BOARD, SPEC)[1] == 409
    assert dispatch_post(path + "/accept", {"scope": board["scope"], "version": 1})[1] == 409
    assert model.call_count == 2


def test_reads_during_initial_publication_see_empty_board(model):
    with api.store.connection(api._path(), write=True) as db:
        job = api.store.start(db, SPEC)
        assert read(BOARD)["jobs"] == []
        assert dispatch_get(BOARD + "/" + job["id"], {})[1] == 404
    assert read(BOARD)["jobs"][0]["id"] == job["id"]


def test_one_refusal_survives_a_failed_second_invitation(model):
    path = publish(model, NO, RuntimeError("offline"), YES, DRAFT)
    job = read(path)
    assert job["status"] == "failed" and job["decisions"][0]["agent_id"] == 2
    assert dispatch_post(path + "/retry", {})[1] == 202
    assert [call.kwargs["agent_id"] for call in model.call_args_list] == [2, 8, 8, 8]
    assert read(path)["status"] == "delivered"


def test_paid_job_reports_when_simulation_saves_the_matching_receipt(model, monkeypatch):
    import json
    from pathlib import Path

    route = publish(model, YES, DRAFT)
    job, _ = dispatch_post(route + "/accept", {"version": 1})
    assert job["income_status"] == "income"
    config = paths.effective_config()
    monkeypatch.setattr(paths, "effective_config", lambda: config)
    config["economy"]["enabled"] = False
    assert read(route)["income_status"] == "economyOff"
    saved = Path(paths.memory_file(2, "_economy"))
    saved.parent.mkdir(exist_ok=True, parents=True)
    saved.write_text(json.dumps({"job_board_receipts": {job["id"]: 240}}), encoding="utf-8")
    assert read(route)["income_status"] == "credited"
    config["stateful"] = False
    assert read(route)["income_status"] == "stateless"
