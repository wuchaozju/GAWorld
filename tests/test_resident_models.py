"""Model assignments must survive launch and concurrent provider I/O."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from gaworld.accounts.context import WORLD
from gaworld.apps import dashboard_server as dashboard
from gaworld.apps import runs, world_paths
from gaworld.core.run_manifest import _curate_config
from gaworld.llm import credentials, providers
from gaworld.settings import overrides
from gaworld.settings.defaults import build_default_config
from gaworld.sim.resident_calls import map_residents


@pytest.fixture
def dashboard_file(monkeypatch):
    path = Path(world_paths.DASHBOARD_CONFIG_PATH)
    presets = {
        "local": {"type": "ollama", "model": "local-model"},
        "remote": {"type": "openai", "model": "remote-model", "api_key": "test-placeholder"},
    }
    routes = {"default": "local", "tasks": {"schedule": "local"}, "fallback": ["local"]}
    path.write_text(json.dumps({"agent_ids": [2, 7, 31], "llm": {"providers": presets, "routing": routes}}))
    monkeypatch.setenv("GAWORLD_IGNORE_LOCAL_CONFIG", "0")
    monkeypatch.delenv("GAWORLD_CONFIG_OVERRIDES", raising=False)
    monkeypatch.delenv("GAWORLD_LLM_SECRETS_PATH", raising=False)
    monkeypatch.setattr(overrides, "PROJECT_ROOT", path.parent)
    return path


def test_save_replace_clear_and_launch(dashboard_file):
    def save(ids, pins):
        return dashboard._save_config_patch({"agent_ids": ids, "llm": {"routing": {"agents": pins}}})

    summary = save([2, 7, 31], {"7": "remote", "31": "local"})
    assert "test-placeholder" not in json.dumps(summary)
    assert summary["llm"]["models"]["remote"] == "remote-model"
    assert summary["llm"]["routing"]["agents"] == {"7": "remote", "31": "local"}
    for cfg in [world_paths.effective_config(), overrides.apply_runtime_overrides(build_default_config())]:
        assert cfg["concurrency"]["enabled"]
        credentials.validate_launch(cfg)
        assert cfg["llm"]["routing"]["agents"] == {"7": "remote", "31": "local"}
    assert save([2, 7], {})["llm"]["routing"]["agents"] == {"31": "local"}
    assert not world_paths.effective_config()["concurrency"]["enabled"]
    assert save([31], {})["llm"]["routing"]["agents"] == {}


@pytest.mark.parametrize(
    "pins", [{"7": "missing"}, {"07": "remote"}, {"999": "remote"}, {"7": {"api_key": "x"}}, []]
)
def test_reject_bad_routes_before_write(dashboard_file, pins):
    before = dashboard_file.read_bytes()
    with pytest.raises(ValueError):
        dashboard._save_config_patch({"agent_ids": [2, 7], "llm": {"routing": {"agents": pins}}})
    assert before == dashboard_file.read_bytes()


def test_isolate_equal_ids_in_other_world_and_city(dashboard_file, monkeypatch):
    dashboard._save_config_patch({"llm": {"routing": {"agents": {"7": "remote"}}}})
    original = dashboard_file.read_bytes()
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(dashboard_file.parent))
    token = WORLD.set({"id": "w00000001"})
    try:
        assert not world_paths.effective_config()["llm"]["routing"].get("agents")
        dashboard._save_config_patch({"agent_ids": [7], "llm": {"routing": {"agents": {"7": "local"}}}})
        child = runs.simulation_env(cluster_overrides={})
        monkeypatch.setenv("GAWORLD_CONFIG_OVERRIDES", child["GAWORLD_CONFIG_OVERRIDES"])
        assert overrides.apply_runtime_overrides(build_default_config())["llm"]["routing"]["agents"] == {
            "7": "local"
        }
        assert dashboard_file.read_bytes() == original
    finally:
        WORLD.reset(token)
    monkeypatch.delenv("GAWORLD_CONFIG_OVERRIDES")
    monkeypatch.setattr(dashboard, "_validated_city", str)
    monkeypatch.setattr("gaworld.city.config.apply_city", lambda *args, **kwargs: None)
    assert not dashboard._save_config_patch({"city": "other"})["llm"]["routing"].get("agents")
    dashboard._save_config_patch({"agent_ids": [7], "llm": {"routing": {"agents": {"7": "local"}}}})
    assert dashboard._save_config_patch({"city": ""})["llm"]["routing"]["agents"] == {"7": "remote"}
    assert dashboard._save_config_patch({"city": "other"})["llm"]["routing"]["agents"] == {"7": "local"}


def test_structured_assignment_and_explicit_serial_mode(dashboard_file, monkeypatch):
    pin = {"provider": "remote", "model": "special"}
    config = json.loads(dashboard_file.read_text())
    config["llm"]["routing"]["agents"] = {"7": pin}
    config["concurrency"] = {"enabled": False}
    dashboard_file.write_text(json.dumps(config))
    dashboard._save_config_patch({"agent_ids": [2, 7], "llm": {"routing": {"agents": {"7": "remote"}}}})
    cfg = world_paths.effective_config()
    credentials.validate_launch(cfg)
    assert not cfg["concurrency"]["enabled"]
    assert _curate_config(cfg)["llm"]["routing"]["agents"] == {"7": pin}
    assert _curate_config({**cfg, "agent_ids": 7})["llm"]["routing"]["agents"] == {"7": pin}
    cfg["llm"]["providers"]["remote"].pop("api_key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="resident 7"):
        credentials.validate_launch(cfg)


@pytest.mark.parametrize("task", ["daily_routine", "fast_forward_day", "fast_forward_period"])
def test_concurrent_mixed_backends_keep_order_and_separate_attempts(dashboard_file, monkeypatch, task):
    dashboard._save_config_patch({"agent_ids": [2, 7, 31], "llm": {"routing": {"agents": {"31": "remote"}}}})
    cfg = overrides.apply_runtime_overrides(build_default_config())
    router = providers.LLMRouter(cfg)
    pending = threading.Barrier(2, timeout=4)

    def respond(url, **kwargs):
        body = kwargs["json"]
        if "prompt" in body:
            assert body["model"] == "local-model"
            prompt = body["prompt"]
        else:
            assert body["model"] == "remote-model"
            prompt = body["messages"][0]["content"]
        if prompt in ("2", "31"):
            pending.wait()
        response = MagicMock(status_code=200)
        response.__enter__.return_value = response
        response.iter_lines.return_value = [json.dumps({"response": prompt, "done": True})]
        response.json.return_value = {"choices": [{"message": {"content": prompt}}]}
        return response

    monkeypatch.setattr(providers, "http_post", respond)

    def job(agent):
        answer = router.call(str(agent["id"]), task=task, agent_id=agent["id"])
        return answer, router.last_call

    results = map_residents(job, [{"id": aid} for aid in cfg["agent_ids"]], cfg, task=task, label=task)
    assert [answer for answer, _ in results] == ["2", "7", "31"]
    for answer, meta in results:
        assert meta["agent_id"] == int(answer)
        assert len(meta["attempts"]) == 1
        assert meta["attempts"][0]["provider"] == ("remote" if answer == "31" else "local")
    assert router.last_call is None


def test_mixed_task_routes_respect_explicit_concurrency(dashboard_file):
    cfg = world_paths.effective_config()
    routing = cfg["llm"]["routing"]
    routing["agents"] = {"2": "local"}
    routing["tasks"]["daily_routine"] = "remote"
    overrides.apply_agent_concurrency(cfg, {"concurrency": {"enabled": False}})
    assert not cfg["concurrency"]["enabled"]
    overrides.apply_agent_concurrency(cfg)
    assert cfg["concurrency"]["enabled"]
    assert cfg["concurrency"]["day_routine_workers"] == 4


def test_shared_endpoint_can_run_two_models_together(dashboard_file, monkeypatch):
    cfg = world_paths.effective_config()
    cfg["agent_ids"] = [2, 7]
    cfg["llm"]["routing"]["agents"] = {
        str(aid): {"provider": "local", "model": f"model-{aid}"} for aid in cfg["agent_ids"]
    }
    overrides.apply_agent_concurrency(cfg)
    router = providers.LLMRouter(cfg)
    pending = threading.Barrier(2, timeout=4)

    def response(backend, prompt):
        pending.wait()
        return backend.model

    monkeypatch.setattr(providers.OllamaProvider, "call", response)
    results = map_residents(
        lambda agent: router.call("hello", task="daily_routine", agent_id=agent["id"]),
        [{"id": aid} for aid in cfg["agent_ids"]],
        cfg,
        task="daily_routine",
        label="day_routine",
    )
    assert results == ["model-2", "model-7"]
    assert router.providers["local"].model == "local-model"


def test_per_call_model_pin_is_local_and_never_applies_to_fallback(dashboard_file, monkeypatch):
    cfg = world_paths.effective_config()
    cfg["llm"]["routing"]["agents"] = {"7": {"provider": "remote", "model": "special"}}
    router = providers.LLMRouter(cfg)
    calls = []

    def remote(backend, prompt):
        calls.append(backend.model)
        if prompt == "fail":
            raise RuntimeError("unavailable")
        return backend.model

    monkeypatch.setattr(providers.OpenAIProvider, "call", remote)
    monkeypatch.setattr(providers.OllamaProvider, "call", lambda backend, prompt: backend.model)
    assert router.call("ok", agent_id=7, task="schedule") == "special"
    assert router.providers["remote"].model == "remote-model"
    assert router.call("fail", agent_id=7, on_failure="empty") == ""
    assert len(router.last_call["attempts"]) == 1
    assert (
        router.call("fail", agent_id=7, failure_policy="ordered_fallback", fallback_order=["local"])
        == "local-model"
    )
    assert [a["model"] for a in router.last_call["attempts"]] == ["special", "local-model"]
    assert calls == ["special"] * 3


def test_identity_reaches_bootstrap_consolidation_and_work(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from gaworld.goals_plugin import GoalsPlugin
    from gaworld.interests_plugin import InterestsPlugin
    from gaworld.kernel import build_kernel
    from gaworld.memory import consolidation as memory
    from gaworld.skills import consolidation as skills
    from gaworld.work.adapters.base import AdapterContext
    from gaworld.work.capabilities import derive_one
    from gaworld.work.worker import WorkerPool

    monkeypatch.chdir(tmp_path)
    calls = []

    def routed(prompt, *, agent_id, task=None):
        calls.append((agent_id, task))
        return ""

    kernel = build_kernel({"stateful": False}, llm=routed, load_entry_points=False)
    agents = [{"id": 2, "name": "A"}, {"id": 7, "name": "B"}]
    GoalsPlugin().setup(kernel)
    InterestsPlugin().setup(kernel)
    kernel.bus.emit("agents.built", agents=agents, config=kernel.config)
    assert sorted(calls) == [(aid, task) for aid in (2, 7) for task in ("goals_bootstrap", "growth_profile")]

    calls.clear()
    for mod in (memory, skills):
        monkeypatch.setattr(mod, "fetch_recent_episodes", lambda *args, **kwargs: [{"text": "test"}] * 4)
    monkeypatch.setattr(memory, "_consolidation_config", lambda: {"enabled": True})
    memory.consolidate_recent(agents[0], llm=routed)
    skills.summarize_experience_to_skill(agents[1], llm=routed, registry=MagicMock())
    derive_one(agents[0], llm=routed)
    shared = AdapterContext(artifacts_root=str(tmp_path), llm=routed, config={})
    pool = WorkerPool(queue=MagicMock(), adapters={}, ctx_factory=lambda _: shared)
    pool._context_for(SimpleNamespace(adapter="code", agent_id=7)).llm("prompt")
    assert shared.llm is routed
    assert calls == [(2, None), (7, None), (2, None), (7, None)]
