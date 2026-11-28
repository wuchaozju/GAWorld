"""Reject malformed persistent objects before they become committed facts."""

from copy import deepcopy

import pytest

from gaworld.human_behavior.contracts import ActionIntent, HBEError, validate_entity
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.storage import Store, replay


@pytest.mark.parametrize(
    "key,patch",
    [
        ("account:household0", {"schema_version": True}),
        ("account:household0", {"version": True}),
        ("account:household0", {"balnce_minor": 12}),
        ("location:work", {"occupants": ["a0000", "a0000"]}),
        ("location:work", {"incoming": []}),
        ("location:work", {"opening_windows": [[400, 200]]}),
        ("edge:home0-work-main", {"duration_s": 0}),
        ("edge:home0-work-main", {"open": 1}),
        ("edge:home0-work-main", {"fare_minor": 1.2}),
        ("agent:a0000", {"agent_id": "someone-else"}),
        ("agent:a0000", {"care_obligation": 1}),
        ("agent:a0000", {"provenance": {"kind": "invented", "source_ref": ""}}),
        ("queue:decision:a0000", {"phase": 3}),
        ("queue:decision:a0000", {"kind": "invented"}),
        ("queue:decision:a0000", {"extra": True}),
        ("meta:time", {"sim_time_s": False}),
    ],
)
def test_malformed_object_is_rejected_atomically(tmp_path, key, patch):
    with Store.create(tmp_path / "state.sqlite", build_fixture(2, 1, 21)) as store:
        before = store.snapshot()
        head = store.head()
        with pytest.raises(HBEError):
            store.commit("bad", "Malformed", 0, {key: store.get(key) | patch})
        assert store.snapshot() == before
        assert store.head() == head


@pytest.mark.parametrize(
    "key,field",
    [
        ("agent:a0000", "account_id"),
        ("location:work", "occupants"),
        ("edge:home0-work-main", "duration_s"),
        ("queue:decision:a0000", "agent_id"),
    ],
)
def test_required_fields_cannot_disappear(key, field):
    value = build_fixture(1, 1, 21)[key]
    del value[field]
    with pytest.raises(HBEError):
        validate_entity(key, value)


@pytest.mark.parametrize(
    "patch",
    [
        {"route_id": 12},
        {"reason_code": ""},
        {"activity": []},
        {"expected_versions": []},
        {"expected_versions": {"bad": 1}},
        {"extra": 1},
    ],
)
def test_intent_record_errors_have_stable_codes(patch):
    record = ActionIntent("i", "a", "sleep", "home", 60).record() | patch
    with pytest.raises(HBEError):
        ActionIntent.from_record(record)


def test_missing_reference_and_referenced_deletion_rollback(tmp_path):
    with Store.create(tmp_path / "state.sqlite", build_fixture(2, 1, 21)) as store:
        before = store.snapshot()
        for changes in (
            {"agent:a0000": store.get("agent:a0000") | {"account_id": "missing"}},
            {"account:household0": None},
            {"edge:home0-work-main": None},
            {"edge:home0-work-main": store.get("edge:home0-work-main") | {"to_id": "missing"}},
        ):
            with pytest.raises(HBEError, match="REFERENCE_MISSING"):
                store.commit("bad", "BadReference", 0, changes)
            assert store.snapshot() == before


def test_references_resolve_against_whole_transaction(tmp_path):
    with Store.create(tmp_path / "state.sqlite", build_fixture(2, 1, 21)) as store:
        changes = {
            "account:household0": None,
            "account:new": store.get("account:household0"),
            "household:household0": store.get("household:household0") | {"shared_account_id": "new"},
        }
        for agent in ("a0000", "a0001"):
            changes[f"agent:{agent}"] = store.get(f"agent:{agent}") | {"account_id": "new"}
        store.commit("move", "AccountMoved", 0, changes)
        assert not store.contains("account:household0")
        assert replay(store.events()) == store.snapshot()


def test_p3_objects_require_their_declared_schema():
    for kind in ("memory", "relation", "interaction"):
        with pytest.raises(HBEError, match="CONFIG_INVALID"):
            validate_entity(f"{kind}:x", {})


def test_replay_rejects_rehashed_but_invalid_shape(tmp_path):
    from gaworld.human_behavior.contracts import digest
    from gaworld.human_behavior.storage import _leaf

    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21)) as store:
        events = deepcopy(list(store.events()))
    event = events[0]
    root = int(event["after_state_hash"], 16)
    delta = next(d for d in event["state_deltas"] if d["entity_id"] == "edge:home0-work-main")
    root ^= _leaf(delta["entity_id"], delta["after_hash"])
    delta["value"]["open"] = "false"
    delta["after_hash"] = digest(delta["value"])
    root ^= _leaf(delta["entity_id"], delta["after_hash"])
    event["after_state_hash"] = f"{root:064x}"
    event["event_hash"] = digest({k: v for k, v in event.items() if k != "event_hash"})
    with pytest.raises(HBEError):
        replay(events)


@pytest.fixture(scope="module")
def executed_state(tmp_path_factory):
    from gaworld.human_behavior.runtime import run

    directory = tmp_path_factory.mktemp("schema-run") / "run"
    run(directory, agents=2, days=1, seed=21)
    with Store(directory / "state.sqlite") as store:
        return store.snapshot()


@pytest.mark.parametrize(
    "kind,patch",
    [
        ("action", {"status": "invented"}),
        ("action", {"settled_until_s": -1}),
        ("action", {"cost_paid": 1.2}),
        ("action", {"total_reward": True}),
        ("action", {"terminal_key": ""}),
        ("action", {"remaining_s": -1}),
        ("action", {"account_key": "not-an-account"}),
        ("action", {"unknown": 1}),
        ("episode", {"primary": 1}),
        ("episode", {"end_s": 0}),
        ("episode", {"activity": []}),
        ("episode", {"status": "planned"}),
        ("decision", {"intent": {}}),
        ("decision", {"observation_hash": "fake"}),
    ],
)
def test_executed_records_reject_invalid_nested_values(executed_state, kind, patch):
    key, value = next(
        (k, v)
        for k, v in executed_state.items()
        if k.startswith(f"{kind}:") and (kind != "action" or v["status"] == "completed")
    )
    with pytest.raises(HBEError):
        validate_entity(key, value | patch)


@pytest.mark.parametrize(
    "patch",
    [
        {"intent": {}},
        {"urgency": True},
        {"waiting_since_s": 1},
        {"fairness_version": "future"},
        {"observation_hash": "bad"},
    ],
)
def test_pending_intent_rejected_before_arbitration(tmp_path, patch):
    from gaworld.human_behavior.routine import propose
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.scheduler import EventScheduler

    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21)) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            EventScheduler(executor, seed=21).step(propose)
            key = "queue:start:a0000"
            before = store.snapshot()
            with pytest.raises(HBEError):
                store.commit("bad", "BadPending", 0, {key: store.get(key) | patch})
            assert store.snapshot() == before
        finally:
            ctx.recorder.close()


def test_intents_cannot_version_internal_queue_entries():
    record = ActionIntent("i", "a", "sleep", "home", 60).record()
    record["expected_versions"] = {"queue:decision:a": 1}
    with pytest.raises(HBEError, match="INTENT_INVALID"):
        ActionIntent.from_record(record)


def test_oversized_quality_fraction_has_stable_validation_error():
    from gaworld.human_behavior.contracts import digest

    value = build_fixture(1, 1, 21)["meta:quality_gate"]
    value["definition"]["daily"]["max_wait_fraction"] = 10**400
    value["hash"] = digest(value["definition"])
    with pytest.raises(HBEError, match="CONFIG_INVALID"):
        validate_entity("meta:quality_gate", value)
