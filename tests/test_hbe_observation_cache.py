"""Public-route reuse must preserve complete observations and canonical events."""

import json

import pytest

from gaworld.human_behavior.contracts import digest, freeze
from gaworld.human_behavior.envelope import normalized_events
from gaworld.human_behavior.execution import WorldExecutor
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.runtime import assemble, run
from gaworld.human_behavior.storage import Store


def reference_observe(self, agent_id):
    agent = self.store.get(f"agent:{agent_id}")
    observation = {
        "agent_id": agent_id,
        "sim_time_s": self.clock.sim_time_s,
        "self": agent,
        "own_account": self.store.get(f"account:{agent['account_id']}"),
        "routes": self.store.snapshot("edge:"),
        "activity_rules": self.store.get("meta:rules")["activities"],
        "current_location": {
            key: value
            for key, value in self.store.get(f"location:{agent['location_id']}").items()
            if key in {"type", "opening_windows"}
        }
        if not agent["location_id"].startswith("edge:")
        else {"type": "transit"},
    }
    from gaworld.human_behavior.observations import decorate_observation

    return freeze(
        observation
        | {"observation_id": digest(observation)}
        | decorate_observation(
            self.store,
            observation,
            self.store.run_id,
            self.context.extras.get("human_behavior_world_id", self.store.run_id),
        )
    )


def test_reuses_public_graph_without_hiding_or_changing_any_route(tmp_path, monkeypatch):
    with Store.create(tmp_path / "state.sqlite", build_fixture(4, 2, 21)) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            calls = []
            original = store.snapshot

            def counted(prefix=""):
                calls.append(prefix)
                return original(prefix)

            monkeypatch.setattr(store, "snapshot", counted)
            first = executor.observe("a0000")
            second = executor.observe("a0001")
            assert first["routes"] is second["routes"]
            assert calls.count("edge:") == 1
            assert first == reference_observe(executor, "a0000")
            assert second == reference_observe(executor, "a0001")
            with pytest.raises(TypeError):
                first["routes"]["edge:home0-work-main"]["open"] = False
        finally:
            ctx.recorder.close()


def test_graph_invalidation_covers_rollback_commit_and_external_commit(tmp_path):
    path = tmp_path / "state.sqlite"
    with Store.create(path, build_fixture(2, 2, 21)) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            old = executor.observe("a0001")
            edge = store.get("edge:home0-work-main") | {"open": False}

            def fail(point):
                if point == "before_commit":
                    raise OSError("injected")

            with pytest.raises(OSError):
                store.commit("failed", "Closure", 0, {"edge:home0-work-main": edge}, fault=fail)
            assert executor.observe("a0001")["routes"] is old["routes"]
            store.commit("close", "Closure", 0, {"edge:home0-work-main": edge})
            closed = executor.observe("a0001")
            assert closed == reference_observe(executor, "a0001")
            assert not closed["routes"]["edge:home0-work-main"]["open"]
            assert old["routes"]["edge:home0-work-main"]["open"]
            with Store(path) as another:
                another.commit("reopen", "Closure", 0, {"edge:home0-work-main": edge | {"open": True}})
            assert executor.observe("a0001") == reference_observe(executor, "a0001")
            assert executor.observe("a0001")["routes"]["edge:home0-work-main"]["open"]
        finally:
            ctx.recorder.close()


def test_committed_fault_replay_and_route_recreation_preserve_cache_coherence(tmp_path):
    # Deletion is legal only when no future external event still references the edge.
    with Store.create(tmp_path / "state.sqlite", build_fixture(2, 2, 21, disruption=False)) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            edge_id = "edge:home0-work-main"
            original = executor.observe("a0001")
            edge = store.get(edge_id) | {"open": False}

            def fail_after_commit(point):
                if point == "after_commit":
                    raise OSError("committed but caller interrupted")

            with pytest.raises(OSError, match="caller interrupted"):
                store.commit("close", "Closure", 0, {edge_id: edge}, fault=fail_after_commit)
            closed = executor.observe("a0001")
            assert closed == reference_observe(executor, "a0001")
            assert not closed["routes"][edge_id]["open"]
            revision = store.route_revision()
            store.commit("close", "Closure", 0, {edge_id: edge})
            assert store.route_revision() == revision
            assert executor.observe("a0001")["routes"] is closed["routes"]

            store.commit("remove", "RouteRemoved", 0, {edge_id: None})
            removed = executor.observe("a0001")
            assert removed == reference_observe(executor, "a0001")
            assert edge_id not in removed["routes"]
            store.commit("restore", "RouteRestored", 0, {edge_id: edge | {"open": True}})
            restored = executor.observe("a0001")
            assert restored == reference_observe(executor, "a0001")
            assert restored["routes"][edge_id]["open"]
            assert original["routes"][edge_id]["open"]
            assert not closed["routes"][edge_id]["open"]
            assert edge_id not in removed["routes"]
        finally:
            ctx.recorder.close()


def test_cached_and_reference_runs_have_identical_state_events_and_metrics(tmp_path, monkeypatch):
    cached, reference = tmp_path / "cached", tmp_path / "reference"
    run(cached, agents=10, days=2, seed=21)
    monkeypatch.setattr(WorldExecutor, "observe", reference_observe)
    run(reference, agents=10, days=2, seed=21)
    for filename in ("state_final.json", "metrics.json", "validation.json"):
        assert json.loads((cached / filename).read_text()) == json.loads((reference / filename).read_text())
    assert normalized_events(
        json.loads(line) for line in (cached / "events.jsonl").read_text().splitlines()
    ) == normalized_events(json.loads(line) for line in (reference / "events.jsonl").read_text().splitlines())


def test_unchanged_large_graph_is_encoded_once_across_observations(tmp_path, monkeypatch):
    import gaworld.human_behavior.contracts as contracts

    with Store.create(tmp_path / "state.sqlite", build_fixture(100, 30, 21)) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            original = contracts._ENCODER.encode
            graph_encodings = []

            def counted(value):
                if isinstance(value, dict) and ("routes" in value or "edge:home0-work-main" in value):
                    graph_encodings.append(1)
                return original(value)

            with monkeypatch.context() as patch:
                patch.setattr(contracts._ENCODER, "encode", counted)
                first = executor.observe("a0000")
                second = executor.observe("a0099")
            assert first == reference_observe(executor, "a0000")
            assert second == reference_observe(executor, "a0099")
            assert len(graph_encodings) == 1
            with pytest.raises(TypeError):
                second["entity_versions"]["edge:home0-work-main"] = 99
        finally:
            ctx.recorder.close()
