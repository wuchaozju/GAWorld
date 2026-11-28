"""Transport deadlines and opt-out paths use no remote services."""

import json
import subprocess

from gaworld.human_behavior import model_transport
from gaworld.human_behavior.config import resolve


def test_none_never_starts_process_or_imports_providers(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network process")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    config = resolve()
    assert model_transport.inspect_model(config)["identity"]["status"] == "disabled"
    assert model_transport.dispatch({"config": config["llm"]}, 1)["error"] == "PROVIDER_NONE"


def test_timeout_kills_and_reaps_transport(monkeypatch):
    calls = []

    class Process:
        returncode = -9

        def communicate(self, body=None, timeout=None):
            calls.append(("communicate", timeout))
            if timeout is not None:
                raise subprocess.TimeoutExpired("child", timeout)
            return "", ""

        def kill(self):
            calls.append(("kill", None))

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: Process())
    config = resolve({"decision": {"enabled": True}, "llm": {"provider": "ollama"}})
    result = model_transport.bounded({"config": config["llm"]}, 0.01)
    assert result["error"] == "REQUEST_TIMEOUT"
    assert calls == [("communicate", 0.01), ("kill", None), ("communicate", None)]


def test_ollama_post_is_single_nonstream_schema_request(monkeypatch):
    import requests

    sent = []

    class Response:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, size):
            yield json.dumps({"message": {"content": '{"candidate_id":"sleep:home0"}'}}).encode()

    def request(self, method, url, **kwargs):
        sent.append((method, url, kwargs))
        return Response()

    monkeypatch.setattr(requests.Session, "request", request)
    config = resolve({"decision": {"enabled": True}, "llm": {"provider": "ollama"}})
    result = model_transport._child({"config": config["llm"], "messages": [], "format": {"type": "object"}})
    assert result["content"]
    assert len(sent) == 1
    assert sent[0][0:2] == ("POST", "http://localhost:11434/api/chat")
    assert sent[0][2]["json"]["stream"] is False
    assert sent[0][2]["json"]["think"] is False
    assert sent[0][2]["timeout"] == (3, 60)
    assert sent[0][2]["allow_redirects"] is False


def test_existing_adapter_has_one_http_attempt_and_frozen_options(monkeypatch):
    import requests

    from gaworld.settings import CONFIG

    calls = []
    monkeypatch.setitem(
        CONFIG,
        "llm",
        {
            "providers": {
                "test": {
                    "type": "anthropic",
                    "model": "test-model",
                    "api_key": "fake",
                    "authorization_scheme": "raw",
                    "authorization_retry_schemes": ["bearer"],
                    "base_url": "http://fixture.invalid",
                }
            }
        },
    )

    def request(self, method, url, **kwargs):
        calls.append(kwargs)
        response = requests.Response()
        response.status_code = 401
        response._content = b'{"error":"invalid auth"}'
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    config = resolve({"decision": {"enabled": True}, "llm": {"provider": "existing", "model": "test-model"}})
    identity = model_transport._child({"config": config["llm"], "operation": "inspect"})
    assert identity["identity"]["status"] == "ready"
    import pytest

    with pytest.raises(Exception):
        model_transport._child(
            {
                "config": config["llm"],
                "messages": [{"content": "system"}, {"content": "data"}],
                "format": "json",
            }
        )
    assert len(calls) == 1
    assert calls[0]["json"]["temperature"] == 0
    assert calls[0]["json"]["max_tokens"] == 256
    assert calls[0]["allow_redirects"] is False
    assert calls[0]["timeout"] == (3, 60)


def test_member_quota_blocks_dispatch_before_transport(tmp_path, monkeypatch):
    import pytest

    from gaworld import accounts
    from gaworld.accounts import AccountError, AccountStore, context, usage
    from gaworld.accounts.community import reserve_call

    store = AccountStore(str(tmp_path / "accounts.sqlite"))
    store.init_schema()
    member = store.create_user("member", "fixture password", role="member")
    store.set_setting("daily_llm_calls_per_user", 1)
    monkeypatch.setattr(usage.TALLY, "today", lambda _: 0)
    reserve_call(store, member["id"])
    monkeypatch.setattr(accounts, "enabled_store", lambda _: store)
    monkeypatch.setenv(usage.ENV_USER, str(member["id"]))
    monkeypatch.setattr(model_transport, "bounded", lambda *_: pytest.fail("quota must prevent dispatch"))
    token = context.USER.set(None)
    try:
        with pytest.raises(AccountError):
            model_transport.dispatch({"config": {"provider": "existing"}}, 1)
    finally:
        context.USER.reset(token)
