import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from gaworld.apps import settings_api
from gaworld.llm import chatgpt_subscription as subscription
from gaworld.llm import credentials
from gaworld.llm.providers import LLMRouter, probe_provider
from gaworld.llm.run_state import RunLedger, ledger_context
from gaworld.settings.llm import llm_settings

NAME = "chatgpt_subscription"
PRESET = llm_settings()["llm"]["providers"][NAME]


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setenv("GAWORLD_MULTI_USER", "False")
    monkeypatch.setenv("GAWORLD_CODEX_BIN", "/mock/codex")
    monkeypatch.delenv(credentials.ENV_PATH, raising=False)
    monkeypatch.delenv("GAWORLD_USER_ID", raising=False)


def login_result(text="Logged in using ChatGPT", code=0):
    return subprocess.CompletedProcess([], code, "", text)


def test_selected_subscription_routes_prompt_and_reads_only_final_answer(local, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated-key")
    generations = []

    def cli(argv, **kwargs):
        assert "OPENAI_API_KEY" not in kwargs["env"]
        if argv[1:] == ["login", "status"]:
            return login_result()
        root = kwargs["cwd"]
        generations.append(root)
        assert 'forced_login_method="chatgpt"' in argv
        assert "--ignore-user-config" in argv and "--ephemeral" in argv
        assert kwargs["input"] == "居民今天在哪里？"
        assert kwargs["input"] not in argv
        assert "仅输出 JSON" in (root / "instructions.txt").read_text()
        Path(argv[argv.index("--output-last-message") + 1]).write_text('{"location":"school"}')
        return login_result("diagnostics")

    monkeypatch.setattr(subscription.subprocess, "run", cli)
    cfg = {"llm": {"providers": {NAME: PRESET}, "routing": {"default": NAME}}}
    credentials.validate_launch(cfg)
    assert LLMRouter(cfg).call("居民今天在哪里？", system="仅输出 JSON") == '{"location":"school"}'
    assert len(generations) == 1 and not generations[0].exists()


@pytest.mark.parametrize("status", [login_result("Logged in using an API key"), login_result("", 1)])
def test_login_required_before_probe_and_launch(local, monkeypatch, status):
    cli = Mock(return_value=status)
    monkeypatch.setattr(subscription.subprocess, "run", cli)
    result = probe_provider(PRESET)
    assert not result["ok"] and "codex login" in result["error"]
    with pytest.raises(ValueError, match="codex login"):
        credentials.validate_launch({"llm": {"providers": {NAME: PRESET}, "routing": {"default": NAME}}})
    assert all(call.args[0][1:] == ["login", "status"] for call in cli.call_args_list)


def test_shared_service_hides_and_refuses_machine_login(local, monkeypatch):
    cli = Mock(side_effect=AssertionError("unexpected subprocess"))
    monkeypatch.setattr(subscription.subprocess, "run", cli)
    monkeypatch.setenv("GAWORLD_MULTI_USER", "True")
    cfg = llm_settings()
    assert NAME not in settings_api._choice_map(cfg)["llm.routing.default"]
    assert "单人模式" in probe_provider(PRESET)["error"]
    cli.assert_not_called()


def test_opaque_cli_cannot_bypass_http_budget(local, monkeypatch, tmp_path):
    ledger = str(tmp_path / "run.sqlite")
    RunLedger(ledger).configure_http_budget(1)
    monkeypatch.setattr(subscription, "signed_in_cli", lambda: "/mock/codex")
    with pytest.raises(ValueError, match="HTTP"):
        credentials.validate_launch({"llm": {"providers": {NAME: PRESET}}}, http_budget=1)
    with ledger_context(ledger):
        result = probe_provider(PRESET)
    assert not result["ok"] and "HTTP" in result["error"]


@pytest.mark.parametrize(
    ("outcome", "message"),
    [
        (login_result("", 0), "正文"),
        (login_result("quota exhausted PRIVATE", 1), "订阅额度"),
        (subprocess.TimeoutExpired("codex", 1), "超时"),
    ],
)
def test_failed_probe_returns_actionable_error_without_transcript(local, monkeypatch, outcome, message):
    monkeypatch.setattr(subscription, "signed_in_cli", lambda: "/mock/codex")
    monkeypatch.setattr(subscription.subprocess, "run", Mock(side_effect=[outcome]))
    result = probe_provider(PRESET)
    assert not result["ok"] and message in result["error"]
    assert "PRIVATE" not in result["error"]
