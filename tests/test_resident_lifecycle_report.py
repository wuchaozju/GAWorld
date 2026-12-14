from pathlib import Path
from time import time

import pytest

from gaworld.accounts import context
from gaworld.apps import play_api, routes, world_paths
from gaworld.kernel import build_kernel
from gaworld.multiplayer.plugin import MultiplayerPlugin


def test_world_snapshot_and_permanent_record(tmp_path, monkeypatch):
    from gaworld.population import lifecycle_report as report

    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    alice = {
        "id": 4,
        "age": 31,
        "name": "安",
        "resident_lifecycle": {"death_day": 8, "death_age": 31},
        "ext": {"family": {"members": [{"role": "child", "kind": "agent", "agent_id": 9}]}},
    }
    child = {"id": 9, "age": 0, "name": "宁", "resident_lifecycle": {"birth_day": 8}}
    events = [{"kind": "illness_start", "label": "感冒", "severity": 0.7}]
    care = [{"kind": "clinic", "label": "就诊", "cost": 88}]
    report.capture_health(alice, 6, events, care)
    report.capture_health(alice, 6, events, care)
    report.capture_health(alice, 8, [{"kind": "illness_end", "label": "感冒"}], [])
    token = context.WORLD.set({"id": "waaaaaaaa"})
    try:
        moved = {"id": 10, "name": "徐", "resident_lifecycle": {"removed_day": 7}}
        report.write_snapshot(world_paths.records_dir(), 8, [child, alice, moved])
        snapshot, status = routes.dispatch_get("/api/resident-lifecycle", {})
        assert status == 200
        assert (snapshot["day"], snapshot["living"], snapshot["deceased"], snapshot["births"]) == (8, 1, 1, 1)
        assert [p["id"] for p in snapshot["residents"]] == [4, 9, 10]
        assert "health_history" not in snapshot["residents"][0]
        card, status = routes.dispatch_get("/api/resident-lifecycle", {"id": ["4"]})
        assert status == 200
        assert card["resident"]["family"]["members"][0]["agent_id"] == 9
        assert [row["kind"] for row in card["resident"]["health_history"]] == [
            "illness_start",
            "clinic",
            "illness_end",
        ]
        assert routes.dispatch_get("/api/resident-lifecycle", {"id": ["abc"]})[1] == 400
        assert routes.dispatch_get("/api/resident-lifecycle", {"id": ["11"]})[1] == 404
    finally:
        context.WORLD.reset(token)
    token = context.WORLD.set({"id": "wbbbbbbbb"})
    try:
        assert routes.dispatch_get("/api/resident-lifecycle", {})[0]["day"] is None
        assert not Path(world_paths.records_dir()).exists()
    finally:
        context.WORLD.reset(token)


def test_play_uses_living_roster_and_expires_deceased_claims(tmp_path, monkeypatch):
    from gaworld.population import lifecycle_report as report

    monkeypatch.setattr(
        world_paths,
        "current_world",
        lambda: {"id": "waaaaaaaa", "name": "A", "owner_id": 1, "visibility": "open"},
    )
    monkeypatch.setattr(world_paths, "effective_config", lambda: {"resident_lifecycle": {"enabled": True}})
    monkeypatch.setattr(world_paths, "records_dir", lambda: str(tmp_path))
    monkeypatch.setattr(play_api, "_running", lambda: True)
    monkeypatch.setattr(play_api, "_send", lambda *a, **kw: True)
    people = [{"id": 1, "name": "甲", "age": 30}, {"id": 8, "name": "乙", "age": 20}]
    people += [
        {"id": 22, "age": 0, "name": "丙", "resident_lifecycle": {"birth_day": 1}},
        {"id": 23, "age": 38, "name": "丁", "resident_lifecycle": {"removed_day": 1}},
    ]
    report.write_snapshot(tmp_path, 1, people)
    user = {"id": 1, "nickname": "王"}
    play_api.reset()
    play_api.claim(user, {"agent_id": 1})
    people[0]["resident_lifecycle"] = {"death_day": 2}
    report.write_snapshot(tmp_path, 2, people)
    assert play_api.state(user)["mine"] is None
    assert [r["id"] for r in play_api.state(user)["residents"]] == [8]
    assert play_api.handle_post(user, "/api/play/act", {"text": "去上班"})[1] == 409
    assert play_api.handle_post(user, "/api/play/claim", {"agent_id": 1})[1] == 404
    play_api.claim(user, {"agent_id": 8})
    assert play_api.handle_post(user, "/api/play/say", {"target_id": 1, "text": "早"})[1] == 404


def test_queued_multiplayer_speech_to_deceased_is_discarded(tmp_path):
    from types import SimpleNamespace

    ctx = build_kernel({"records": {"output_dir": str(tmp_path)}}, load_entry_points=False)
    speaker = {"id": 1, "name": "甲"}
    dead = {"id": 2, "name": "乙", "resident_lifecycle": {"death_day": 2}}
    ctx.set_agents([speaker])
    ctx.resident_registry = SimpleNamespace(residents={1: speaker, 2: dead})
    plugin = MultiplayerPlugin()
    plugin.setup(ctx)
    plugin.claim(ctx, 1, "王", time() + 60)
    with pytest.raises(ValueError):
        plugin.say(ctx, 1, 2, "你好", target_name="乙")
    assert not plugin._state(ctx)["heard"]
