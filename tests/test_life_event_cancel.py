"""Life event cancellation shares the delivery lock and preserves the dashboard history."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from gaworld.accounts import policy
from gaworld.accounts.context import WORLD
from gaworld.apps import analytics, openapi, resident_dossier, routes
from gaworld.events import life
from gaworld.sim._summary import summarize_simulation
from gaworld.worlds import paths

CANCEL_PATH = "/api/life-events/cancel"


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", str(tmp_path))
    return paths.life_event_queue_config()


def test_cancel_preserves_history_but_never_delivers_or_replays(queue):
    event = life.add_life_event({"template_key": "lottery", "day": 4, "time": "13:00"}, queue)
    other = life.add_life_event({"template_key": "illness"}, queue)
    result, status = routes.dispatch_post(CANCEL_PATH, {"id": event["id"]})
    assert status == 200
    cancelled = result["event"]
    assert cancelled["cancelled_at"]
    assert cancelled == {**event, "status": "cancelled", "cancelled_at": cancelled["cancelled_at"]}
    assert result["events"] == life.list_life_events(queue) == [cancelled, other]
    assert life.list_life_events(queue, include_consumed=False) == [other]
    run = life.prepare_lifecycle_queue(queue, "run", 0, restored=False)
    assert [ev["id"] for ev in life.drain_due_life_events(5, "23:59", queue, run)] == [other["id"]]
    restored = life.prepare_lifecycle_queue(queue, "run", 0, restored=True)
    assert [ev["id"] for ev in life.drain_due_life_events(5, "23:59", queue, restored)] == [other["id"]]
    assert life.drain_due_life_events(6, "23:59", queue) == []


def test_invalid_missing_ambiguous_or_finished_event_is_unchanged(queue):
    life.add_life_event({"id": "done"}, queue)
    life.drain_due_life_events(1, "08:00", queue)
    life.add_life_event({"id": "cancelled"}, queue)
    life.cancel_life_event("cancelled", queue)
    for agent_id in (1, 2):
        life.add_life_event({"id": "ambiguous", "agent_id": agent_id}, queue)
    before = life.list_life_events(queue)
    for event_id, expected in (
        (None, 400),
        ("   ", 400),
        (["ambiguous"], 400),
        ("unknown", 404),
        ("ambiguous", 409),
        ("done", 409),
        ("cancelled", 409),
    ):
        body, status = routes.dispatch_post(CANCEL_PATH, {"id": event_id})
        assert status == expected
        assert body["error"]
    assert life.list_life_events(queue) == before


def test_delivery_and_cancellation_cannot_both_win(queue):
    event = life.add_life_event({"template_key": "illness"}, queue)
    gate = Barrier(2, timeout=10)

    def cancel():
        gate.wait()
        try:
            return life.cancel_life_event(event["id"], queue)
        except life.LifeEventConflict:
            return None

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(cancel)
        gate.wait()
        due = life.drain_due_life_events(1, "08:00", queue)
        cancelled = future.result(timeout=10)
    if cancelled is None:
        assert len(due) == 1 and due[0]["status"] == "consumed"
        assert life.list_life_events(queue) == due
    else:
        assert due == []
        assert life.list_life_events(queue) == [cancelled]


def test_cancellation_is_scoped_to_request_world(queue):
    event = life.add_life_event({"id": "shared-id", "agent_id": 4}, queue)
    token = WORLD.set({"id": "waaaaaaaa"})
    try:
        assert routes.dispatch_post(CANCEL_PATH, {"id": event["id"]})[1] == 404
        world_config = paths.life_event_queue_config()
        life.add_life_event({"id": event["id"], "agent_id": 8}, world_config)
        stale = {"id": event["id"], "resident_scope": {"world": "wbbbbbbbb", "city": ""}}
        assert routes.dispatch_post(CANCEL_PATH, stale)[1] == 400
        assert life.list_life_events(world_config)[0]["status"] == "pending"
        body, status = routes.dispatch_post(CANCEL_PATH, {"id": event["id"]})
        assert status == 200
        assert body["event"]["agent_ids"] == [8]
        assert body["events"] == [body["event"]]
    finally:
        WORLD.reset(token)
    assert life.list_life_events(queue) == [event]


def test_cancel_requires_the_same_access_as_queuing():
    expected = policy.required("POST", "/api/life-events")
    assert policy.required("POST", CANCEL_PATH) == expected
    assert openapi.allowed_methods(CANCEL_PATH) == {"POST"}
    operation = openapi.spec()["paths"][CANCEL_PATH]["post"]
    assert operation["x-gaworld-access"] == expected
    assert operation["requestBody"]["content"]["application/json"]["schema"]["required"] == ["id"]
    assert routes.dispatch_post(CANCEL_PATH + "/unknown", {})[1] == 404


def test_cancelled_events_are_not_counted_or_written_into_a_life(queue, tmp_path, monkeypatch, capsys):
    cancelled = life.add_life_event({"title": "取消事项"}, queue)
    life.cancel_life_event(cancelled["id"], queue)
    life.add_life_event({"title": "未来事项", "day": 8, "agent_ids": [7]}, queue)
    life.add_life_event({"title": "全城事项", "agent_ids": []}, queue)
    life.add_life_event({"title": "个人事项", "agent_ids": [7]}, queue)
    life.add_life_event({"title": "他人事项", "agent_ids": [8]}, queue)
    life.drain_due_life_events(1, "08:00", queue)
    assert analytics._city_metrics(str(tmp_path / "output"))["life_events_count"] == 4
    monkeypatch.setattr(resident_dossier.residents, "agent_detail", lambda _: {})
    monkeypatch.setattr(resident_dossier.residents, "agent_big5", lambda _: {})
    materials = resident_dossier.gather(7)
    assert [ev["title"] for ev in materials["life_events"]] == ["全城事项", "个人事项"]
    assert "个人事项" in resident_dossier.format(materials)
    events = life.list_life_events(queue)
    events.extend([{"resident_id": 7, "title": "旧记录"}, {"agent_id": 8, "title": "非本人"}])
    summarize_simulation([{"id": 7}], {}, None, 1, 1, life_events=events)
    recap = capsys.readouterr().out
    assert all(title in recap for title in ("全城事项", "个人事项", "旧记录"))
    assert all(title not in recap for title in ("取消事项", "未来事项", "他人事项", "非本人"))
