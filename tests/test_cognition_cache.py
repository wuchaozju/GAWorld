"""Exercise the tick pipeline, model router, accounting and run-local effect cache."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gaworld.kernel import build_kernel
from gaworld.llm import call_scope, providers
from gaworld.llm.run_state import ResearchBudgetExceeded
from gaworld.llm.stats import LLMCallStats
from gaworld.plugins import builtin_plugins
from gaworld.sim import _stages
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start

RAIN = {"id": "r", "type": "natural", "description": "持续降雨", "severity": 0.4}
POLICY = {"id": "p", "description": "公交补贴"}
REPLY = '{"stress": 0.02}'


@pytest.fixture
def router(monkeypatch):
    from gaworld.accounts import community, usage

    router = object.__new__(providers.LLMRouter)
    router.providers = {
        name: SimpleNamespace(model="m1", temperature=0.2, call=Mock(return_value=REPLY))
        for name in ("main", "backup")
    }
    router.routing = {"default": "main"}
    router.config = {}
    monkeypatch.setattr(providers, "LLM_ROUTER", router)
    monkeypatch.setattr(providers, "GLOBAL_STATS", LLMCallStats())
    monkeypatch.setattr(community, "begin_model_call", Mock(return_value=None))
    monkeypatch.setattr(usage, "record", Mock())
    return router


@pytest.fixture
def run(tmp_path, router):
    import generative_city_sim as sim

    contexts = []

    def create(*, fast=False, unit="day", metrics=False, **options):
        config = {
            "records": {"output_dir": str(tmp_path)},
            "long_run": {"enabled": fast, "unit": unit},
            "cognition_cache": {"enabled": True, **options},
            "performance": {"enabled": metrics},
        }
        ctx = build_kernel(config, llm=providers.call_llm, load_entry_points=False)
        contexts.append(ctx)
        for plugin in builtin_plugins():
            if plugin.id in {"performance", "cognition_cache"}:
                ctx.registry.register(plugin)
        ctx.registry.setup_all(ctx)
        ctx.bus.emit("agents.built")
        agent = {"id": 1, "job": "会计", "state": {"stress": 0.0}}
        scope = _stages.StepScope(
            day=1,
            hook_bus=ctx.bus,
            update_state=Mock(),
            infer_event_effect=sim.infer_event_effect,
        )

        def tick(*events, policy=None):
            scope.policy = policy
            step = {
                "_env_events": events,
                "policy_desc": policy["description"] if policy else None,
                "_sleeping": True,
            }
            _stages._stage_update_state(agent, step, ctx, scope=scope)

        return SimpleNamespace(
            ctx=ctx,
            agent=agent,
            scope=scope,
            tick=tick,
            model=router.providers["main"].call,
        )

    yield create
    for ctx in reversed(contexts):
        ctx.registry.teardown_all(ctx)
        ctx.recorder.close()


def test_hits_save_billed_calls_but_keep_tick_settlement_and_performance_report(run, tmp_path):
    from gaworld.accounts import community, usage

    r = run(metrics=True)
    observed = []
    r.ctx.bus.on("state.effects", lambda h: observed.append(h["agent"]["state"]["stress"]))
    r.tick(RAIN, policy=POLICY)
    r.tick(dict(reversed(list(RAIN.items()))), policy=POLICY)
    assert r.model.call_count == community.begin_model_call.call_count == usage.record.call_count == 2
    assert r.scope.update_state.call_count == 2
    assert observed == pytest.approx([0.02, 0.06])
    assert r.agent["state"]["stress"] == pytest.approx(0.08)
    emit_day_end(r.ctx.bus, DayBoundary.intra_day(1))
    r.scope.day = 2
    r.tick(RAIN, policy=POLICY)
    assert r.model.call_count == 4
    r.ctx.bus.emit("on_simulation_end")
    rows = [json.loads(line) for line in (tmp_path / "performance.summary.jsonl").read_text().splitlines()]
    assert [row["cognition_cache"]["misses"] for row in rows] == [2, 4]
    assert rows[0]["cognition_cache"]["hit_rate"] == 0.5
    report = rows[-1]["cognition_cache"]
    assert report["hits"] == 2
    assert report["by_task"]["event_effect"]["hits"] == report["by_task"]["policy_effect"]["hits"] == 1
    assert report["entries"] == 2
    assert rows[-1]["operations"]["llm.event_effect"]["calls"] == 4
    assert "持续降雨" not in str(rows)


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"enabled": False}, 4),
        ({"event_effect": False}, 3),
        ({"policy_effect": False}, 3),
        ({"fast": True}, 4),
        ({"unit": "month"}, 4),
        ({"unit": "year"}, 4),
        ({"max_entries": 0}, 4),
    ],
)
def test_switches_and_fast_forward(run, options, expected):
    r = run(**options)
    for _ in range(2):
        r.tick(RAIN, policy=POLICY)
    assert r.model.call_count == expected
    assert r.agent["state"]["stress"] == pytest.approx(0.08)


def test_separate_worlds_residents_events_profiles_routes_and_parameters(run, router):
    first, second = run(), run()
    first.tick(RAIN)
    second.tick(RAIN)
    first.tick(RAIN)
    assert first.model.call_count == 2
    first.agent["id"] = 2
    first.tick(RAIN)
    first.agent["job"] = "教师"
    first.tick(RAIN)
    for update in ({"id": "another"}, {"description": "暴雨"}, {"severity": 0.8}, {"type": "alert"}):
        first.tick(RAIN | update)
    assert first.model.call_count == 8
    router.providers["main"].temperature = 0.8
    first.tick(RAIN)
    router.routing["agents"] = {"2": {"provider": "main", "model": "m2"}}
    first.tick(RAIN)
    assert first.model.call_count == 10
    router.routing["agents"]["2"] = "backup"
    first.tick(RAIN)
    first.tick(RAIN)
    assert router.providers["backup"].call.call_count == 1


def test_empty_day_starts_without_stale_entries(run):
    r = run()
    r.tick(RAIN)
    emit_day_start(r.ctx.bus, DayBoundary.intra_day(2))
    report = r.ctx.extras["cognition_cache"].snapshot()
    assert report["entries"] == 0 and report["misses"] == 1


def test_injected_model_and_mutable_results_cannot_contaminate_cache(run):
    from gaworld.sim.event_effect import infer_event_effect

    r = run()
    inputs = {"cache": r.ctx.extras["cognition_cache"], "source": RAIN, "day": 1}
    model = Mock(return_value=REPLY)
    other = Mock(return_value='{"stress":-0.1}')
    for _ in range(3):
        result = infer_event_effect(r.agent, "持续降雨", llm=model, **inputs)
        assert result == {"stress": 0.02}
        result.clear()
    assert model.call_count == 1
    assert infer_event_effect(r.agent, "持续降雨", llm=other, **inputs) == {"stress": -0.1}


def test_policy_and_environment_are_separate_and_revision_invalidates(run):
    r = run()
    event = POLICY | {"type": "policy"}
    r.tick(event, policy=event)
    r.tick(event, policy=event | {"version": 2})
    r.tick(event, policy=event | {"description": "补贴减半"})
    assert r.model.call_count == 4


def test_reannouncing_same_policy_in_different_slots_reuses_its_assessment(run):
    r = run()
    for time in ("08:00", "12:00", "18:00"):
        r.tick(policy=POLICY | {"day": 1, "time": time})
    assert r.model.call_count == 1
    assert r.agent["state"]["stress"] == pytest.approx(0.06)


def test_lru_evicts_the_least_recently_used_across_tasks(run):
    r = run(max_entries=2)
    r.tick(RAIN, policy=POLICY)
    r.tick(RAIN)
    r.tick(RAIN | {"id": "other"})
    r.tick(RAIN, policy=POLICY)
    assert r.model.call_count == 4
    report = r.ctx.extras["cognition_cache"].snapshot()
    assert (report["evictions"], report["entries"]) == (2, 2)


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "invalid",
        "{}",
        '{"bad":0.1}',
        '{"stress":0.1,"bad":0.2}',
        '{"stress":NaN}',
        '{"stress":Infinity}',
        '{"stress":true}',
        '{"stress":0.8}',
        '{"stress":"0.1"}',
    ],
)
def test_invalid_reply_is_never_reused(run, reply):
    r = run()
    r.model.side_effect = [reply, REPLY]
    for _ in range(3):
        r.tick(RAIN)
    assert r.model.call_count == 2
    assert r.ctx.extras["cognition_cache"].snapshot()["rejected"] == 1


def test_backup_cannot_fill_primary_cache(run, router):
    r = run()
    router.routing.update(failure_policy="ordered_fallback", fallback_order=["backup"])
    r.model.side_effect = [ConnectionError("temporary"), REPLY]
    router.providers["backup"].call.return_value = '{"stress":-0.05}'
    for _ in range(3):
        r.tick(RAIN)
    assert r.model.call_count == 2
    assert router.providers["backup"].call.call_count == 1
    assert r.agent["state"]["stress"] == pytest.approx(-0.01)


def test_hit_observes_abort_and_deadline(run, monkeypatch):
    r = run()
    r.tick(RAIN)
    with pytest.raises(call_scope.ModelWaitTimeout), call_scope.limit(-1):
        r.tick(RAIN)
    ledger = SimpleNamespace(check=Mock(side_effect=ResearchBudgetExceeded("aborted")))
    monkeypatch.setattr("gaworld.llm.run_state.current_ledger", lambda: ledger)
    with pytest.raises(ResearchBudgetExceeded):
        r.tick(RAIN)
    assert r.model.call_count == 1
    assert r.agent["state"]["stress"] == pytest.approx(0.02)
