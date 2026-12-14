"""The organization desk reads the current world's media and queues real interventions."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from gaworld.accounts.context import WORLD
from gaworld.apps import media_api, world_paths
from gaworld.kernel import build_kernel, remote
from gaworld.media.plugin import MediaPlugin
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start


@pytest.fixture
def world(tmp_path, monkeypatch):
    config = {
        "output_root": str(tmp_path),
        "records": {"output_dir": str(tmp_path / "records")},
        "kernel": {"interventions_path": str(tmp_path / "queue.json")},
        "media": {
            "auto_digest": {"enabled": False},
            "outlets": [
                {"id": "city_tv", "kind": "tv", "enabled": False},
                {"id": "campus", "kind": "tv", "name": "大学电视台", "reach": 0.0},
            ],
        },
    }
    monkeypatch.setattr(world_paths, "effective_config", lambda: config)
    (tmp_path / "media").mkdir()
    return config


def campus():
    return next(row for row in media_api.outlets_payload()["outlets"] if row["id"] == "campus")


def start(config, day):
    ctx = build_kernel(config, load_entry_points=False)
    MediaPlugin().setup(ctx)
    ctx.clock.start_day(day)
    emit_day_start(ctx.bus, DayBoundary.intra_day(day))
    remote.publish(ctx)
    return ctx


def publish(**kwargs):
    return media_api.handle_post("/api/media/publish", {"outlet": "campus", "title": "开放日", **kwargs})


def test_live_queue_settlement_and_reads_are_world_scoped(world):
    assert not media_api.outlets_payload()["publish_ready"]
    ctx = start(world, 3)
    resident = {"id": 7, "name": "学生", "state": {}}
    try:
        data = media_api.outlets_payload()
        assert data["enabled"] and not data["auto_digest"] and data["publish_ready"]
        assert "民生" in data["topics"] and campus()["name"] == "大学电视台"
        pending, status = publish(title="  开放日  ", broadcast=True, topic="民生", tone=0.3)
        assert status == 202 and pending["status"] == "pending"
        assert campus()["published"] == 0
        assert remote.drain(ctx) == 1
        applied = remote.lookup(remote.path_for(world), pending["id"])
        assert applied["status"] == "applied"
        message = applied["result"]
        assert message["title"] == "开放日" and message["outlet_id"] == "campus"
        assert media_api.messages_payload({})["messages"][0]["stats"] is None
        assert campus()["settled"] == 0
        with patch("gaworld.memory.store.append_memory_record"):
            ctx.bus.collect("perception.compose", agent=resident, day=3, time_str="12:00")
        emit_day_end(ctx.bus, DayBoundary.intra_day(3), agents=[resident])
        assert media_api.messages_payload({"day": ["3"]})["messages"][0]["stats"] == {
            "day": 3,
            "reached": 1,
            "population": 1,
            "reach_rate": 1.0,
        }
        assert campus()["settled"] == campus()["reached"] == 1
        reads = media_api.reads_payload({"outlet_id": ["campus"], "message_id": [message["id"]]})
        assert reads["total"] == 1 and reads["reads"][0]["agent_name"] == "学生"
        assert media_api.reads_payload({"outlet_id": ["city_tv"]})["total"] == 0
        assert media_api.messages_payload({"outlet_id": ["city_tv"]})["total"] == 0
    finally:
        remote.close(ctx)
        ctx.recorder.close()
    assert not media_api.outlets_payload()["publish_ready"]


def test_switch_world_moves_the_station_queue_and_history(tmp_path, monkeypatch):
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GAWORLD_CONFIG_OVERRIDES", raising=False)
    token = WORLD.set({"id": "w00000001"})
    try:
        station = {"id": "campus", "kind": "tv", "name": "大学电视台"}
        world_paths.atomic_write_json(world_paths.config_path(), {"media": {"outlets": [station]}})
        ctx = start(world_paths.effective_config(), 1)
        try:
            assert publish()[1] == 202
            assert remote.drain(ctx) == 1
            ctx.recorder.record("media.read", {"outlet_id": "campus", "message_id": "m00001"})
            assert campus()["published"] == 1
            assert media_api.reads_payload({})["total"] == 1
            WORLD.set({"id": "w00000002"})
            other = media_api.outlets_payload()
            assert all(row["id"] != "campus" for row in other["outlets"])
            assert not other["publish_ready"]
            assert not media_api.reads_payload({})["total"]
            assert not media_api.messages_payload({})["total"]
            assert publish()[1] == 404
            assert publish(outlet="city_tv")[1] == 409
            assert not remote.read(remote.path_for(ctx.config))["pending"]
        finally:
            remote.close(ctx)
            ctx.recorder.close()
    finally:
        WORLD.reset(token)


def test_new_day_queue_drain_precedes_the_next_day_start_hook(world):
    ctx = start(world, 1)
    try:
        assert publish()[1] == 202
        ctx.clock.start_day(2)
        remote.drain(ctx)
        emit_day_start(ctx.bus, DayBoundary.intra_day(2))
        row = media_api.messages_payload({})["messages"][0]
        assert row["day"] == 2
    finally:
        remote.close(ctx)
        ctx.recorder.close()


@pytest.mark.parametrize(
    ("entry", "status"),
    [
        ({"outlet": "missing"}, 404),
        ({"outlet": "city_tv"}, 409),
        ({"title": " "}, 400),
        ({"title": []}, 400),
        ({"title": "a" * 161}, 400),
        ({"body": "a" * 4001}, 400),
        ({"tone": -1.1}, 400),
        ({"tone": float("nan")}, 400),
        ({"importance": True}, 400),
        ({"importance": 1.01}, 400),
        ({"topic": "??"}, 400),
        ({"broadcast": "false"}, 400),
        ({"surprise": 1}, 400),
    ],
)
def test_invalid_publish_never_queued(world, entry, status):
    with patch.object(remote, "enqueue") as enqueue:
        error, code = publish(**entry)
        assert code == status and error["error"]
        enqueue.assert_not_called()


def test_disabled_and_stale_runs(world):
    world["media"]["enabled"] = False
    ctx = start(world, 1)
    try:
        assert publish()[1] == 409
        world["media"]["enabled"] = True
        # The settings have changed but the live process still has no media plugin.
        assert not media_api.outlets_payload()["publish_ready"]
        assert publish()[1] == 409
    finally:
        remote.close(ctx)
        ctx.recorder.close()


def test_direct_intervention_still_checks_station_and_numbers(world):
    ctx = start(world, 1)
    try:
        for kwargs in ({"outlet": "city_tv"}, {"tone": 2}, {"broadcast": "false"}):
            with pytest.raises(ValueError):
                ctx.controller.intervene("media.publish", ctx, title="节目", **kwargs)
        assert not media_api.messages_payload({})["total"]
    finally:
        remote.close(ctx)
        ctx.recorder.close()


def test_continuation_keeps_manual_message_and_read_ids_distinct(world):
    for day in [1, 2]:
        ctx = start(world, day)
        try:
            assert publish(title=f"第 {day} 期")[1] == 202
            assert remote.drain(ctx) == 1
            emit_day_end(ctx.bus, DayBoundary.intra_day(day), agents=[{"id": day}])
        finally:
            remote.close(ctx)
            ctx.recorder.close()
    rows = media_api.messages_payload({})["messages"]
    assert len({row["id"] for row in rows}) == 2
    assert [row["stats"]["day"] for row in rows] == [2, 1]
    assert [row["stats"]["reached"] for row in rows] == [0, 0]


def test_snapshot_join_handles_repeated_quiet_days_and_coarse_settlement(world):
    media = Path(world["output_root"]) / "media"
    items = [
        {"id": "m1", "day": 1, "outlet_id": "campus", "title": "广播"},
        {"id": "m2", "day": 4, "outlet_id": "campus", "title": "专访"},
        {"id": "m3", "day": 6, "outlet_id": "campus", "title": "活动"},
        {"id": "m4", "day": 7, "outlet_id": "campus", "title": "晚间新闻"},
    ]
    (media / "messages.jsonl").write_text("\n".join(json.dumps(i) for i in items) + "\n{", encoding="utf8")
    snapshot = {"message_id": "m1", "outlet_id": "campus", "reached": 2}
    stats = {
        "3": {"population": 5, "messages": [snapshot]},
        "2": {"population": 5, "messages": [snapshot]},
        "5": {
            "population": 3,
            "messages": [
                {"message_id": "m2", "outlet_id": "campus", "reached": 0},
                {"message_id": "m4", "outlet_id": "city_tv", "reached": 2},
            ],
        },
        "6": {"population": 0, "messages": [{"message_id": "m3", "outlet_id": "campus", "reached": 0}]},
    }
    (media / "stats.json").write_text(json.dumps(stats), encoding="utf8")
    filtered = media_api.messages_payload({"outlet_id": ["campus"]})
    assert filtered["total"] == 4
    last, empty, zero, first = [item["stats"] for item in filtered["messages"]]
    assert last is None and empty["reach_rate"] is None and zero["reach_rate"] == 0
    assert first == {"day": 3, "population": 5, "reached": 2, "reach_rate": 0.4}
    assert campus()["settled"] == 3 and campus()["reached"] == 2
    assert media_api.messages_payload({"limit": ["1"]})["messages"] == filtered["messages"][:1]


@pytest.mark.parametrize(
    ("publication_days", "read_days", "requested", "expected"),
    [
        ([2, 5], [2, 3, 5, 7], 2, [2, 1]),
        ([2, 5], [2, 3, 5, 7], 5, [4, 3]),
        ([2], [None], 2, [1]),
        ([2, 5], [2, None, 5], 2, None),
        ([2, 2], [2, 3], 2, None),
        ([5, 2], [2, 5], 2, None),
        ([None, 2], [2, 3], 2, None),
    ],
)
def test_reused_legacy_ids_never_mix_audiences(world, publication_days, read_days, requested, expected):
    root = Path(world["output_root"])
    (root / "records").mkdir()
    publications = [
        {"id": "m1", "day": day, "outlet_id": "campus", "title": "重播"} for day in publication_days
    ]
    (root / "media/messages.jsonl").write_text("\n".join(json.dumps(p) for p in publications))
    audience = [
        {"message_id": "m1", "outlet_id": "campus", "_day": day, "agent_id": i + 1}
        for i, day in enumerate(read_days)
    ]
    (root / "records/media.read.jsonl").write_text("\n".join(json.dumps(r) for r in audience))
    query = {"message_id": ["m1"], "outlet_id": ["campus"]}
    assert media_api.reads_payload(query)["total"] == len(read_days)
    query["published_day"] = [str(requested)]
    data, code = media_api.handle_get("/api/media/reads", query)
    assert code == 200
    if expected is None:
        assert data == {"total": None, "reads": [], "ambiguous": True}
    else:
        assert data["ambiguous"] is False
        assert data["total"] == len(expected)
        assert [r["agent_id"] for r in data["reads"]] == expected


def test_published_day_requires_the_message_identity(world):
    path = "/api/media/reads"
    assert media_api.handle_get(path, {"published_day": ["1"]})[1] == 400
    query = {"message_id": ["missing"], "outlet_id": ["campus"]}
    assert media_api.handle_get(path, {**query, "published_day": ["oops"]})[1] == 400
    assert media_api.handle_get(path, {**query, "published_day": ["1"]})[1] == 404


def test_legacy_snapshot_only_credits_an_identifiable_programme(world):
    media = Path(world["output_root"]) / "media"
    entries = [{"id": "m1", "day": day, "title": "民生", "outlet_id": "campus"} for day in [1, 4, 4, 7]]
    (media / "messages.jsonl").write_text("\n".join(json.dumps(e) for e in entries))
    stats = {
        str(day): {
            "population": 10,
            "messages": [{"message_id": "m1", "outlet_id": "campus", "title": "民生", "reached": day}],
        }
        for day in [1, 4, 7]
    }
    (media / "stats.json").write_text(json.dumps(stats))
    newest, second, third, oldest = media_api.messages_payload({})["messages"]
    assert newest["stats"]["reached"] == 7
    assert oldest["stats"]["reached"] == 1
    assert second["stats"] is third["stats"] is None
    assert campus()["reached"] == 8
