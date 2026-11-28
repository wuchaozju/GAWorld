"""Real transaction, corruption and subprocess crash tests."""

import subprocess
import sys

import pytest


def seed():
    return {
        "account:a": {"balance_minor": 100, "reserved_minor": 0, "credit_limit_minor": 0},
        "account:b": {"balance_minor": 0, "reserved_minor": 0, "credit_limit_minor": 0},
    }


def test_transaction_rolls_back_every_entity_and_event(tmp_path):
    from gaworld.human_behavior.storage import Store

    store = Store.create(tmp_path / "state.sqlite", seed())
    before = store.snapshot()

    def fail(point):
        if point == "before_commit":
            raise OSError("disk full")

    with pytest.raises(OSError):
        store.commit(
            "pay",
            "Transfer",
            1,
            {
                "account:a": seed()["account:a"] | {"balance_minor": 90},
                "account:b": seed()["account:b"] | {"balance_minor": 10},
            },
            fault=fail,
        )
    assert store.snapshot() == before
    assert len(list(store.events())) == 1
    store.close()


def test_idempotency_stale_versions_and_replay(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.storage import Store, replay

    store = Store.create(tmp_path / "state.sqlite", seed())
    changes = {"account:a": seed()["account:a"] | {"balance_minor": 90}}
    receipt = store.commit("i1", "Test", 1, changes, expected={"account:a": 1})
    assert store.commit("i1", "Test", 1, changes, expected={"account:a": 1}) == receipt
    with pytest.raises(HBEError, match="IDEMPOTENCY_CONFLICT"):
        store.commit("i1", "Test", 1, {})
    with pytest.raises(HBEError, match="STALE_OBSERVATION"):
        store.commit("i2", "Test", 2, changes, expected={"account:a": 1})
    events = list(store.events())
    assert replay(events) == store.snapshot()
    events[-1]["state_deltas"][0]["value"]["balance_minor"] = 999
    with pytest.raises(HBEError, match="CORRUPT"):
        replay(events)
    store.close()


@pytest.mark.parametrize("point,expected", [("before_commit", 100), ("after_commit", 90)])
def test_process_crash_recovers_only_committed_transaction(tmp_path, point, expected):
    from gaworld.human_behavior.storage import Store, replay

    path = tmp_path / "state.sqlite"
    Store.create(path, seed()).close()
    script = """
import os, sys
from gaworld.human_behavior.storage import Store
s=Store(sys.argv[1])
a=s.get("account:a")
a["balance_minor"]=90
def crash(point):
    if point==sys.argv[2]: os._exit(77)
s.commit("crash", "Transfer", 1, {"account:a": a}, fault=crash)
"""
    result = subprocess.run([sys.executable, "-c", script, str(path), point], check=False)
    assert result.returncode == 77
    with Store(path) as recovered:
        assert recovered.get("account:a")["balance_minor"] == expected
        assert replay(recovered.events()) == recovered.snapshot()
        recovered.checkpoint(tmp_path / "checkpoint.sqlite")
    with Store(tmp_path / "checkpoint.sqlite") as checkpoint:
        assert checkpoint.get("account:a")["balance_minor"] == expected


def test_invalid_money_and_unknown_entity_fail_before_commit(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.storage import Store

    with Store.create(tmp_path / "state.sqlite", seed()) as store:
        before = store.snapshot()
        for changes in (
            {"account:a": seed()["account:a"] | {"balance_minor": float("nan")}},
            {"arbitrary:x": {"code": "anything"}},
        ):
            with pytest.raises(HBEError):
                store.commit("bad", "Invalid", 1, changes)
        assert store.snapshot() == before


def test_readonly_monitor_does_not_break_commits(tmp_path):
    import sqlite3

    from gaworld.human_behavior.storage import Store

    path = tmp_path / "state.sqlite"
    with Store.create(path, seed()) as store:
        reader = sqlite3.connect(path)
        try:
            reader.execute("BEGIN")
            reader.execute("SELECT value FROM entities").fetchone()
            store.commit("monitor", "Test", 1, {"account:a": seed()["account:a"] | {"balance_minor": 90}})
            assert store.get("account:a")["balance_minor"] == 90
        finally:
            reader.close()


@pytest.mark.parametrize(
    "field,value",
    [
        ("payload", {"invented": True}),
        ("event_type", "Invented"),
        ("sim_time_s", 999),
        ("idempotency_key", "invented"),
    ],
)
def test_replay_rejects_metadata_corruption(tmp_path, field, value):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.storage import Store, replay

    with Store.create(tmp_path / "state.sqlite", seed()) as store:
        events = list(store.events())
    events[0][field] = value
    with pytest.raises(HBEError, match="CORRUPT_LOG"):
        replay(events)


def test_batched_versions_include_read_only_preconditions_across_chunks(tmp_path):
    from gaworld.human_behavior.contracts import HBEError, canonical
    from gaworld.human_behavior.storage import Store

    accounts = {f"account:{i}": seed()["account:a"] for i in range(1003)}
    with Store.create(tmp_path / "state.sqlite", accounts) as store:
        updated = {"account:0": accounts["account:0"] | {"balance_minor": 101}}
        expected = dict.fromkeys(accounts, 1)
        with pytest.raises(HBEError, match="STALE_OBSERVATION"):
            store.commit("update", "Test", 1, updated, expected=expected | {"account:1002": 2})
        assert store.get("account:0")["balance_minor"] == 100
        store.commit("update", "Test", 1, updated, expected=expected)
        for encoded, event in store.event_records():
            assert encoded == canonical(event)


def test_read_snapshot_releases_for_durable_stale_version_check(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.storage import Store

    path = tmp_path / "state.sqlite"
    with Store.create(path, seed()) as reader, Store(path) as writer:
        with reader.read_snapshot():
            initial = reader.get("account:a")
            writer.commit("updated", "Test", 1, {"account:a": initial | {"balance_minor": 95}})
            assert reader.get("account:a") == initial
            with pytest.raises(HBEError, match="STALE_OBSERVATION"):
                reader.commit(
                    "stale", "Test", 1, {"account:b": seed()["account:b"]}, expected={"account:a": 1}
                )
        assert not reader.db.in_transaction
        with reader.read_snapshot():
            assert reader.get("account:a")["balance_minor"] == 95
            reader.commit("fresh", "Test", 1, {"account:b": seed()["account:b"]}, expected={"account:a": 2})
            assert writer.receipt("fresh") is not None
        assert not reader.db.in_transaction
