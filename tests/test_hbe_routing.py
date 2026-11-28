"""Controllable gate modes and executable emergency choices."""

import pytest

from gaworld.human_behavior import routing
from gaworld.human_behavior.config import resolve
from gaworld.human_behavior.contracts import HBEError


def test_gate_records_all_features_and_emergency_preempts_model():
    config = routing.DEFAULT_DECISION
    high = dict.fromkeys(routing.FEATURES, 1.0)
    assert routing.gate(high, config, emergency=False, cooldown=True, budget=True)["expected_mode"] == "llm"
    urgent = routing.gate(high, config, emergency=True, cooldown=True, budget=True)
    assert urgent["expected_mode"] == "heuristic"
    assert urgent["reason"] == "NEED"
    assert routing.gate(high, config, emergency=False, cooldown=False, budget=True)["reason"] == "COOLDOWN"
    assert routing.gate(high, config, emergency=False, cooldown=True, budget=False)["reason"] == "BUDGET"
    with pytest.raises(HBEError):
        routing.gate(high | {"novelty": float("nan")}, config, emergency=False, cooldown=True, budget=True)


def test_policy_is_pure_and_emergency_selects_affordable_local_meal(tmp_path):
    from gaworld.human_behavior.dynamics import initial_state, install
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.storage import Store

    config = resolve({"needs": {"enabled": True}})
    state = build_fixture(2, 1, 21)
    install(state, config)
    state["physiology:a0000"] = initial_state("a0000", hunger=0.9)
    state["physiology:a0000"]["urgent"] = ["hunger"]
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            before = store.head()
            policy = routing.RoutingPolicy(executor, config)
            intent = policy(executor.observe("a0000"), 21)
            assert (intent.activity, intent.urgency, intent.reason_code) == ("meal", 0, "NEED")
            assert executor.validate(intent)["valid"]
            assert store.head() == before
            assert policy.evidence()["routing"]["actual_mode"] == "heuristic"
            assert not policy.evidence()["model_call_refs"]
        finally:
            ctx.recorder.close()


def test_provider_none_uses_rules_without_loading_model_transport(tmp_path, monkeypatch):
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.storage import Store

    config = resolve({"decision": {"enabled": True, "threshold": 0.0}})
    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21)) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            policy = routing.RoutingPolicy(executor, config)
            intent = policy(executor.observe("a0000"), 21)
            assert intent.decision_mode == "habit"
            assert intent.activity == "sleep"
            assert policy.evidence()["routing"]["budget_available"] is False
            assert policy.evidence()["routing"]["provider"] == "none"
            assert executor.validate(intent)["valid"]
        finally:
            ctx.recorder.close()


def test_candidate_validation_reuses_supplied_observation(tmp_path, monkeypatch):
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.storage import Store

    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21)) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            observation = executor.observe("a0000")

            def forbidden(*args):
                raise AssertionError("pure candidate checks must not rebuild the same observation")

            monkeypatch.setattr(executor, "observe", forbidden)
            rows = routing.feasible_candidates(executor, observation, None)
            assert {row["activity_code"] for row in rows} >= {"sleep", "meal", "wait"}
        finally:
            ctx.recorder.close()


def test_batch_candidate_validation_is_pure_and_uses_fresh_scoped_reads(tmp_path, monkeypatch):
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.storage import Store

    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21)) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            observation = executor.observe("a0000")
            intents = [
                ActionIntent(
                    f"trip-{i}", "a0000", "commute", "work", 900, cost_minor=200, route_id="home0-work-main"
                )
                for i in range(3)
            ]
            before = store.snapshot()
            # Without a supplied observation, validation uses complete action preparation.
            expected = [executor.validate(intent) for intent in intents]
            assert [executor.validate(intent, observation) for intent in intents] == expected
            reads = []
            original = store.get

            def tracked(key):
                reads.append(key)
                return original(key)

            monkeypatch.setattr(store, "get", tracked)
            assert executor.validate_batch(intents, observation) == expected
            assert len(reads) == len(set(reads))
            assert store.snapshot() == before
            edge = original("edge:home0-work-main") | {"open": False}
            store.commit(
                "close-test",
                "ExternalChange",
                0,
                {"edge:home0-work-main": edge},
                payload={
                    "change_id": "close-test",
                    "target_ids": ["edge:home0-work-main"],
                    "rule_patch": {"open": False},
                    "effective_interval": [0, None],
                    "visibility_rule": "public-at-effective-time",
                    "edge_id": "home0-work-main",
                    "open": False,
                },
            )
            assert all(not row["valid"] for row in executor.validate_batch(intents, observation))
        finally:
            ctx.recorder.close()
