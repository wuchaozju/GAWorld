"""Exercise the real research dispatcher and worker without network or city writes."""

import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gaworld.accounts import policy, usage
from gaworld.accounts.context import USER, WORLD
from gaworld.apps import governance_api as api
from gaworld.apps import openapi, routes
from gaworld.llm import providers
from gaworld.worlds import paths

BASE = api.PREFIX
DESIGN = {"scenario": "coordination", "interventions": ["owner"], "team_size": 3, "trials": 1, "seed": 0}


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(paths, "DASHBOARD_CONFIG_PATH", str(tmp_path / "dashboard_config.json"))
    monkeypatch.setattr(api, "_JOBS", api.JobStore("governance"))
    fake = SimpleNamespace(model="v1", base_url="secret-url")
    router = SimpleNamespace(providers={"local": fake}, routing={"default": "local"}, config={})
    monkeypatch.setattr(providers, "LLM_ROUTER", router)
    monkeypatch.setattr(
        api.base_config,
        "providers",
        lambda: [{"name": "local", "model": "v1", "base_url": "secret-url", "is_default": True}],
    )
    call = Mock(return_value='{"action":"wait"}')
    monkeypatch.setattr(providers, "call_llm", call)
    user = USER.set({"id": "alice", "role": "member"})
    world = WORLD.set({"id": "w00000001"})
    try:
        yield call
    finally:
        WORLD.reset(world)
        USER.reset(user)


def _get(path=BASE):
    body, status = routes.dispatch_get(path, {})
    assert status == 200, body
    json.dumps(body, allow_nan=False)
    return body


def _submit(**fields):
    body, status = routes.dispatch_post(BASE + "/run", {**DESIGN, **fields})
    assert status == 202, body
    return BASE + "/jobs/" + body["job_id"]


def _wait(job_url, expected="done"):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = _get(job_url)
        if job["status"] != "running":
            assert job["status"] == expected, job
            return job
        time.sleep(0.01)
    pytest.fail("Governance worker did not finish")


def test_offline_run_is_private_persistent_and_deletable(workspace, tmp_path):
    initial = _get()
    assert initial["scenarios"] == api.governance.catalog()
    assert initial["max_calls"] == 240
    assert initial["runs"] == []
    assert "secret-url" not in json.dumps(initial)
    job_url = _submit(owner_id="other", world_id="w00000002")
    identifier = _wait(job_url)["result"]["run_id"]
    url = BASE + "/" + identifier
    result = _get(url)
    workspace.assert_not_called()
    assert result["owner_id"] == "alice" and result["world_id"] == "w00000001"
    assert result["config"]["mode"] == "offline"
    assert set(result["summary"]) == {"control", "owner"}
    assert result["trials"][0]["traces"]["owner"]
    folder = tmp_path / "output/worlds/w00000001/research/governance"
    assert json.loads((folder / f"{identifier}.json").read_text()) == result
    (folder / ("gov-" + "0" * 24 + ".json")).write_text("{")
    [row] = _get()["runs"]
    assert row["id"] == identifier and row["seed"] == 0 and row["trials"] == 1
    assert "summary" not in row and "custom_rule" not in row
    assert routes.dispatch_post(job_url + "/stop", {})[1] == 409
    for variable, value in ((USER, {"id": "bob", "role": "member"}), (WORLD, {"id": "w00000002"})):
        token = variable.set(value)
        try:
            assert _get()["runs"] == []
            assert routes.dispatch_get(job_url, {})[1] == 404
            assert routes.dispatch_get(url, {})[1] == 404
            assert routes.dispatch_post(url + "/delete", {})[1] == 404
        finally:
            variable.reset(token)
    api._JOBS.reset()
    assert _get(url) == result
    assert routes.dispatch_get(BASE + "/../etc", {})[1] == 404
    assert routes.dispatch_post(url + "/delete", {}) == ({"deleted": True, "run_id": identifier}, 200)
    assert routes.dispatch_get(url, {})[1] == 404
    assert _get()["runs"] == []


def test_model_pinned_and_recorded_with_custom_arm(workspace):
    job = _wait(_submit(mode="llm", interventions=["custom"], custom_rule="测试约定"))
    run = _get(BASE + "/" + job["result"]["run_id"])
    assert run["model"]["model"] == "v1" == _get()["runs"][0]["model"]
    assert run["config"]["provider"] == "local"
    assert "secret-url" not in json.dumps(run)
    assert workspace.call_count == run["config"]["max_decisions"] == run["decisions"]
    assert all(
        c.kwargs["provider"] == "local" and not c.kwargs["allow_fallback"] for c in workspace.call_args_list
    )
    assert sum("测试约定" in c.args[0] for c in workspace.call_args_list) * 2 == workspace.call_count


@pytest.mark.parametrize(
    "change",
    [
        {"scenario": "invalid"},
        {"interventions": ["control"]},
        {"mode": "llm", "provider": "unknown"},
        {"mode": "llm", "trials": 100},
        {"interventions": ["custom"], "custom_rule": "offline"},
    ],
)
def test_invalid_run_rejected_before_spending(workspace, change):
    assert routes.dispatch_post(BASE + "/run", {**DESIGN, **change})[1] == 400
    assert routes.dispatch_post(BASE + "//run", {**DESIGN, "mode": "llm"})[1] == 404
    workspace.assert_not_called()


def test_failure_is_sanitized_and_does_not_publish_partial_results(workspace):
    workspace.side_effect = RuntimeError("secret-url")
    job = _wait(_submit(mode="llm"), "failed")
    assert "secret-url" not in json.dumps(job)
    assert not job["result"] and _get()["runs"] == []
    workspace.assert_called_once()


def test_model_reconfiguration_cannot_mix_two_models_in_one_comparison(workspace):
    def drift(*args, **kwargs):
        providers.LLM_ROUTER.providers["local"].model = "v2"
        return '{"action":"wait"}'

    workspace.side_effect = drift
    job = _wait(_submit(mode="llm", provider="local"), "failed")
    assert "配置" in job["error"]
    workspace.assert_called_once()
    assert _get()["runs"] == []


def test_stop_is_authorized_and_prevents_next_decision(workspace):
    called = threading.Event()
    release = threading.Event()

    def answer(*args, **kwargs):
        called.set()
        assert release.wait(timeout=5)
        return '{"action":"wait"}'

    workspace.side_effect = answer
    url = _submit(mode="llm")
    try:
        assert called.wait(timeout=5)
        for variable, value in ((USER, {"id": "bob", "role": "member"}), (WORLD, {"id": "w00000002"})):
            token = variable.set(value)
            try:
                assert routes.dispatch_post(url + "/stop", {})[1] == 404
            finally:
                variable.reset(token)
        assert not _get(url)["stop_requested"]
        assert routes.dispatch_post(url + "/stop", {}) == ({"stop_requested": True}, 202)
    finally:
        release.set()
    job = _wait(url, "failed")
    assert job["stop_requested"] and "停止" in job["error"]
    workspace.assert_called_once()
    assert _get()["runs"] == []


def test_member_access_quota_and_openapi(monkeypatch):
    from gaworld.apps.dashboard_server import DashboardHandler

    run = BASE + "/run"
    for suffix in ("/run", "/jobs/xxx/stop", "/xxx/delete"):
        url = BASE + suffix
        assert policy.required("POST", url) == "member"
        assert policy.quota_gated(url) is (url == run)
        assert "POST" in openapi.allowed_methods(url)
    assert set(openapi.spec()["paths"][run]) == {"post"}
    assert policy.required("POST", BASE + "/extra") == "admin"
    accounts = SimpleNamespace(get_setting=lambda key, default: int(key == "daily_llm_calls_per_user"))
    handler = SimpleNamespace(user=USER.get(), accounts=accounts)
    monkeypatch.setattr(usage.TALLY, "today", lambda user: 1)
    assert DashboardHandler._quota_refusal(handler, run, DESIGN) is None
    assert DashboardHandler._quota_refusal(handler, run, {**DESIGN, "mode": "llm"})


def test_subscription_default_does_not_claim_unsupported_sampling_settings(workspace, monkeypatch):
    from gaworld.llm.chatgpt_subscription import ChatGPTSubscriptionProvider
    from gaworld.research.organization_intelligence import common

    cfg = {"type": "chatgpt_subscription", "model": ""}
    monkeypatch.setattr(common, "base_config", lambda: {"llm": {"providers": {"local": cfg}}})
    monkeypatch.setitem(providers.LLM_ROUTER.providers, "local", ChatGPTSubscriptionProvider())
    job = _wait(_submit(mode="llm"))
    model = _get(BASE + "/" + job["result"]["run_id"])["model"]
    assert "max_tokens" not in model and "temperature" not in model
    assert common.model_info("local")["model"] == "Codex CLI default (version unspecified)"
    cfg["type"] = "openai"
    with pytest.raises(ValueError):
        common.model_info("local")
