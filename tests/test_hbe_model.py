"""Bounded model choices, durable budgets and no-network replay."""

import json

import pytest

from gaworld.human_behavior import model
from gaworld.human_behavior.config import resolve
from gaworld.human_behavior.contracts import HBEError
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.routing import feasible_candidates
from gaworld.human_behavior.runtime import assemble
from gaworld.human_behavior.scheduler import EventScheduler
from gaworld.human_behavior.storage import Store

IDENTITY = {
    "provider": "ollama",
    "model": "gemma3n:e4b",
    "digest": "sha256:test",
    "server_version": "test",
    "status": "ready",
}


@pytest.fixture
def engine(tmp_path):
    config = resolve(
        {
            "decision": {"enabled": True, "threshold": 0.0},
            "llm": {"provider": "ollama", "record_responses": True},
        }
    )
    state = build_fixture(1, 2, 21)
    model.install(state, IDENTITY)
    with Store.create(tmp_path / "state.sqlite", state) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            yield executor, config
        finally:
            ctx.recorder.close()


def choice(rows):
    row = next(row for row in rows if row["activity_code"] == "sleep")
    return {
        "candidate_id": row["candidate_id"],
        "duration_s": row["duration_bounds_s"][0],
        "reason_code": "NEED",
    }


def test_schema_rejects_extra_keys_forged_candidates_and_bool_duration():
    rows = [{"candidate_id": "sleep:home0", "duration_bounds_s": [60, 600]}]
    valid = {"candidate_id": "sleep:home0", "duration_s": 300, "reason_code": "NEED"}
    assert model.validate_choice(valid, rows) == valid
    for bad in (
        valid | {"money": 100},
        valid | {"candidate_id": "secret"},
        valid | {"duration_s": True},
        valid | {"duration_s": 601},
        valid | {"reason_code": "execute"},
    ):
        with pytest.raises(HBEError, match="MODEL_OUTPUT_INVALID"):
            model.validate_choice(bad, rows)


def test_invalid_then_valid_consumes_two_requests_and_cache_is_revalidated(engine):
    executor, config = engine
    obs = executor.observe("a0000")
    rows = feasible_candidates(executor, obs, None)
    calls = []

    def transport(request, timeout):
        calls.append(request)
        return {"content": "not json" if len(calls) == 1 else json.dumps(choice(rows))}

    client = model.ModelClient(executor, config, transport=transport)
    result = client.choose(obs, rows)
    assert result["choice"] == choice(rows)
    assert len(result["model_call_refs"]) == len(calls) == 2
    assert executor.store.get("meta:model")["requests"] == 2
    assert executor.store.get("meta:usage:a0000")["model_requests"] == 2
    assert client.choose(obs, rows)["choice"] == choice(rows)
    assert len(calls) == 2
    assert not client.available("a0000", 0)
    assert client.available("a0000", 86400)


def test_reservation_crash_does_not_resend_and_preserves_decision(engine):
    executor, config = engine
    scheduler = EventScheduler(executor, seed=21, horizon=172800)
    from gaworld.human_behavior.routing import RoutingPolicy

    def crash(*args):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        scheduler.step(RoutingPolicy(executor, config, model.ModelClient(executor, config, transport=crash)))
    assert executor.store.contains("queue:decision:a0000")
    assert executor.store.get("meta:model")["requests"] == 1

    def forbidden(*args):
        pytest.fail("pending request must not be retried after a crash")

    scheduler.step(RoutingPolicy(executor, config, model.ModelClient(executor, config, transport=forbidden)))
    assert executor.store.get("meta:model")["requests"] == 1
    assert executor.store.get("queue:start:a0000")["intent"]["decision_mode"] == "fallback"


def test_schema_compatibility_and_repair_share_attempt_budget(engine):
    executor, config = engine
    obs = executor.observe("a0000")
    rows = feasible_candidates(executor, obs, None)
    calls = []

    def transport(request, timeout):
        calls.append(request)
        return {"error": "SCHEMA_UNSUPPORTED"} if len(calls) == 1 else {"content": "invalid"}

    result = model.ModelClient(executor, config, transport=transport).choose(obs, rows)
    assert result["choice"] is None
    assert len(calls) == 2
    assert calls[0]["format"] != "json" and calls[1]["format"] == "json"


def test_recorded_response_missing_never_dispatches(engine):
    executor, config = engine
    obs = executor.observe("a0000")
    rows = feasible_candidates(executor, obs, None)

    def forbidden(*args):
        pytest.fail("recorded response mode must not dispatch")

    client = model.ModelClient(executor, config, transport=forbidden, recorded={})
    with pytest.raises(HBEError, match="RECORDED_RESPONSE_MISSING"):
        client.choose(obs, rows)
    assert executor.store.get("meta:model")["requests"] == 0


@pytest.mark.parametrize("after_response", [False, True])
def test_last_budget_reservation_is_recovered_before_gate(engine, monkeypatch, after_response):
    from gaworld.human_behavior.routing import RoutingPolicy

    executor, config = engine
    config["llm"]["max_requests_per_run"] = 1
    scheduler = EventScheduler(executor, seed=21, horizon=172800)
    original = executor._commit

    def fault(key, kind, changes, payload):
        result = original(key, kind, changes, payload)
        if kind == ("ModelResponseRecorded" if after_response else "ModelRequestReserved"):
            raise KeyboardInterrupt
        return result

    monkeypatch.setattr(executor, "_commit", fault)

    def transport(body, timeout):
        rows = json.loads(body["messages"][-1]["content"])["input"]["candidates"]
        row = next(row for row in rows if row["activity_code"] == "wait")
        return {
            "content": json.dumps(
                {"candidate_id": row["candidate_id"], "duration_s": 60, "reason_code": "COST"}
            )
        }

    with pytest.raises(KeyboardInterrupt):
        scheduler.step(
            RoutingPolicy(executor, config, model.ModelClient(executor, config, transport=transport))
        )
    monkeypatch.setattr(executor, "_commit", original)

    def forbidden(*args):
        pytest.fail("already reserved last request cannot be resent")

    scheduler.step(RoutingPolicy(executor, config, model.ModelClient(executor, config, transport=forbidden)))
    intent = executor.store.get("queue:start:a0000")["intent"]
    assert intent["decision_mode"] == ("llm" if after_response else "fallback")
    if after_response:
        assert intent["activity"] == "wait"
    statuses = {row["status"] for row in executor.store.snapshot("meta:model_request:").values()}
    assert statuses == ({"completed"} if after_response else {"indeterminate"})


def test_circuit_allows_only_one_next_day_probe(engine):
    executor, config = engine
    config["llm"]["max_requests_per_agent_day"] = 10
    client = model.ModelClient(executor, config, transport=lambda *args: {"error": "REQUEST_TIMEOUT"})
    for second in (0, 1, 2):
        executor.clock.advance_seconds(
            second, epoch=config["simulation"]["epoch"], timezone=config["simulation"]["timezone"]
        )
        observation = executor.observe("a0000")
        client.choose(observation, feasible_candidates(executor, observation, None))
    assert executor.store.get("meta:model")["requests"] == 3
    assert not client.available("a0000", 3)
    assert client.available("a0000", 86400)
    executor.clock.advance_seconds(
        86400, epoch=config["simulation"]["epoch"], timezone=config["simulation"]["timezone"]
    )
    observation = executor.observe("a0000")
    client.choose(observation, feasible_candidates(executor, observation, None))
    assert executor.store.get("meta:model")["requests"] == 4
    assert not client.available("a0000", 86401)


def test_semantic_cache_key_separates_actor_options_and_visible_context(engine):
    from gaworld.human_behavior.model import plain

    executor, config = engine
    client = model.ModelClient(executor, config)
    observation = plain(executor.observe("a0000"))
    rows = feasible_candidates(executor, observation, None)
    original = client.cache_key(observation, rows)
    for changed in (
        observation | {"agent_id": "another"},
        observation | {"visible_event_ids": ["new"]},
        observation | {"visibility_policy_version": "other"},
        observation | {"memory_version": 2},
    ):
        assert client.cache_key(changed, rows) != original
    config["llm"]["num_predict"] = 128
    assert model.ModelClient(executor, config).cache_key(observation, rows) != original


@pytest.mark.parametrize("attempt", [0, 1])
def test_recorded_timeout_between_requests_uses_saved_attempt(engine, monkeypatch, attempt):
    executor, config = engine
    observation = executor.observe("a0000")
    rows = feasible_candidates(executor, observation, None)
    client = model.ModelClient(executor, config, transport=lambda *_: {"content": "invalid"})
    config["llm"]["decision_timeout_s"] = 1
    from types import SimpleNamespace

    ticks = iter([0, 2] if attempt == 0 else [0, 0, 0, 0, 2])
    monkeypatch.setattr(model, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    result = client.choose(observation, rows)
    assert result["reason"] == "DECISION_TIMEOUT"
    assert len(result["model_call_refs"]) == attempt
    evidence = executor.store.snapshot("meta:model_timeout:")
    assert next(iter(evidence.values()))["attempt"] == attempt
    recorded = evidence | executor.store.snapshot("meta:model_request:")
    with Store.create(
        executor.store.path.parent / "fresh.sqlite",
        build_fixture(1, 2, 21)
        | {
            "meta:model": {
                "identity": IDENTITY,
                "requests": 0,
                "circuit_day": -1,
                "failures": 0,
                "probe_day": -1,
            }
        },
    ) as store:
        ctx, fresh = assemble(store, store.path.parent)
        try:
            monkeypatch.setattr(model, "time", SimpleNamespace(monotonic=lambda: 0))
            obs = fresh.observe("a0000")
            replayed = model.ModelClient(fresh, config, recorded=recorded).choose(
                obs, feasible_candidates(fresh, obs, None)
            )
            assert replayed == result
        finally:
            ctx.recorder.close()
