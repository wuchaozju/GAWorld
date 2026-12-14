from gaworld.events import life


def test_rewind_replays_on_actual_delivery_tick_alongside_new_events(tmp_path):
    config = {"life_events": {"event_dir": str(tmp_path)}, "resident_lifecycle": {"enabled": True}}
    run = life.prepare_lifecycle_queue(config, "run-A", 0, restored=False)
    # One request arrived after its scheduled time. The original delivery is the replay boundary.
    birth = life.add_life_event(
        {"template_key": "childbirth", "agent_id": 1, "day": 2, "time": "08:00"}, config
    )
    due = life.drain_due_life_events(3, "11:00", config, run)
    assert [event["id"] for event in due] == [birth["id"]]

    other = life.prepare_lifecycle_queue(config, "other-run", 0, restored=False)
    elsewhere = life.add_life_event({"template_key": "chronic_condition", "agent_id": 1}, config)
    assert [e["id"] for e in life.drain_due_life_events(3, "09:00", config, other)] == [elsewhere["id"]]
    fresh = life.add_life_event({"template_key": "illness", "agent_id": 1, "day": 3, "time": "11:00"}, config)

    resumed = life.prepare_lifecycle_queue(config, "run-A", 1, restored=True)
    assert life.drain_due_life_events(2, "23:59", config, resumed) == []
    assert life.drain_due_life_events(3, "10:30", config, resumed) == []
    actual = life.drain_due_life_events(3, "11:00", config, resumed)
    assert [e["id"] for e in actual] == [birth["id"], fresh["id"]]
    assert life.drain_due_life_events(3, "11:00", config, resumed) == []
    assert len(life.list_life_events(config)) == 3

    # Simulate a second crash before that day's roster was committed: both return once.
    crashed = life.prepare_lifecycle_queue(config, "run-A", 2, restored=True)
    assert [e["id"] for e in life.drain_due_life_events(3, "23:59", config, crashed)] == [
        birth["id"],
        fresh["id"],
    ]
    after_commit = life.prepare_lifecycle_queue(config, "run-A", 3, restored=True)
    assert life.drain_due_life_events(4, "08:30", config, after_commit) == []


def test_legacy_consumed_queue_and_new_run_are_not_replayed(tmp_path):
    config = {"life_events": {"event_dir": str(tmp_path)}}
    old = life.add_life_event({"template_key": "childbirth"}, config)
    delivered = life.drain_due_life_events(2, "09:00", config)
    assert delivered[0]["id"] == old["id"]
    assert "consumed_run_id" not in delivered[0]
    run = life.prepare_lifecycle_queue(config, "run-C", 0, restored=True)
    assert life.drain_due_life_events(2, "09:00", config, run) == []


def test_dashboard_submission_only_reaches_request_world(tmp_path, monkeypatch):
    from gaworld.accounts.context import WORLD
    from gaworld.apps import dashboard_server as ds
    from gaworld.apps import world_paths

    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(ds, "_current_trace_frame", dict)
    monkeypatch.setattr(ds, "CONFIG", {"life_events": {"event_dir": str(tmp_path / "default")}})
    token = WORLD.set({"id": "waaaaaaaa"})
    try:
        added = ds._add_life_event({"template_key": "childbirth", "agent_id": 4})["event"]
        assert [e["id"] for e in ds._life_events_payload()["events"]] == [added["id"]]
    finally:
        WORLD.reset(token)
    token = WORLD.set({"id": "wbbbbbbbb"})
    try:
        assert ds._life_events_payload()["events"] == []
        assert ds._life_event_history(4) == []
    finally:
        WORLD.reset(token)


def test_explicit_request_id_delivers_once_per_run_with_concurrent_retries(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    cfg = {"resident_lifecycle": {"enabled": True}, "life_events": {"event_dir": str(tmp_path)}}
    event = {"template_key": "illness", "id": "clinic-admission", "agent_id": 4}
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: life.add_life_event(event, cfg), range(6)))
    assert len(life.list_life_events(cfg)) == 1
    run = life.prepare_lifecycle_queue(cfg, "first", 0, restored=False)
    assert len(life.drain_due_life_events(1, "11:00", cfg, run)) == 1
    # A client running the older producer can still persist two copies on disk.
    old_client = {"life_events": cfg["life_events"]}
    life.add_life_event(event, old_client)
    life.add_life_event(event, old_client)
    assert len(life.list_life_events(old_client, include_consumed=False)) == 2
    assert life.drain_due_life_events(2, "08:30", cfg, run) == []
    assert life.list_life_events(cfg, include_consumed=False) == []
    rewind = life.prepare_lifecycle_queue(cfg, "first", 0, restored=True)
    assert len(life.drain_due_life_events(1, "11:00", cfg, rewind)) == 1
    # A fresh world run on the same output path can receive the same external ID.
    life.add_life_event(event, cfg)
    other = life.prepare_lifecycle_queue(cfg, "second", 0, restored=False)
    assert len(life.drain_due_life_events(1, "11:00", cfg, other)) == 1
