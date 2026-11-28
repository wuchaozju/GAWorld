"""Event identity and pure validation contracts are actual run evidence."""

from gaworld.human_behavior.runtime import run
from gaworld.human_behavior.storage import Store


def test_event_envelopes_bind_run_actor_and_versions(tmp_path):
    path = tmp_path / "run"
    manifest = run(path, agents=2, days=1, seed=21)
    with Store(path / "state.sqlite") as store:
        for event in store.events():
            assert event["run_id"] == manifest["run_id"]
            for key in (
                "microstep",
                "phase",
                "sequence",
                "actor_ids",
                "causation_id",
                "correlation_id",
                "expected_versions",
                "payload_schema_version",
            ):
                assert key in event
            assert event["payload_schema_version"] == 1
            if event["event_type"] == "ActionStarted":
                assert event["actor_ids"] == [event["payload"]["intent"]["agent_id"]]


def test_typed_business_payloads_fail_before_commit(tmp_path):
    import pytest

    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.fixture import build_fixture

    with Store.create(tmp_path / "db", build_fixture(1, 1, 21)) as s:
        before = s.head()
        for event_type in (
            "ExternalChange",
            "IntentProposed",
            "ActionStarted",
            "ActionCompleted",
            "ActionInterrupted",
            "ActionRejected",
        ):
            with pytest.raises(HBEError):
                s.commit(event_type, event_type, 0, {}, payload={})
        assert s.head() == before


def test_public_change_decision_start_chain_is_resolvable(tmp_path):
    path = tmp_path / "run"
    run(path, agents=2, days=1, seed=21)
    with Store(path / "state.sqlite") as s:
        events = list(s.events())
    seen = {}
    for event in events:
        if event["causation_id"]:
            assert event["causation_id"] in seen
        seen[event["event_id"]] = event
    closure = next(e for e in events if e["event_type"] == "ExternalChange")
    proposed = next(
        e
        for e in events
        if e["event_type"] == "IntentProposed" and closure["event_id"] in e["payload"]["trigger_ids"]
    )
    assert any(
        e["event_type"] == "ActionStarted" and e["causation_id"] == proposed["event_id"] for e in events
    )
