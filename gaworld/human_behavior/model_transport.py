"""Killable one-request transport; no provider import on the provider=none path."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from .contracts import HBEError, canonical, digest

MAX_RESPONSE_BYTES = 1024 * 1024


def _child(body: dict) -> dict:
    import requests

    config = body["config"]
    provider = config["provider"]
    if provider == "none":
        return {"error": "PROVIDER_NONE"}
    if provider == "existing":
        from gaworld.llm import providers
        from gaworld.settings import CONFIG

        matches = [
            cfg
            for cfg in CONFIG.get("llm", {}).get("providers", {}).values()
            if cfg.get("model") == config["model"] and cfg.get("enabled", True)
        ]
        if len(matches) != 1:
            return {"error": "MODEL_MISSING_OR_AMBIGUOUS"}
        cfg = dict(matches[0])
        if body.get("operation") == "inspect":
            public = {
                key: cfg.get(key)
                for key in (
                    "type",
                    "model",
                    "base_url",
                    "url",
                    "system",
                    "num_ctx",
                    "think",
                    "thinking",
                    "vision",
                    "stream",
                    "authorization_scheme",
                    "authorization_bearer",
                    "include_x_api_key",
                    "anthropic_version",
                    "anthropic_beta",
                )
            }
            return {
                "identity": {
                    "provider": provider,
                    "model": config["model"],
                    "digest": "configured:" + digest(public),
                    "server_version": "existing-provider-unverified-weights",
                    "status": "ready",
                }
            }
        cfg.update(
            timeout=config["request_timeout_s"],
            max_tokens=config["num_predict"],
            temperature=config["temperature"],
            authorization_retry_schemes=[],
        )
        backend = providers.build_provider(cfg, attempts=1)
        if backend is None:
            return {"error": "MODEL_MISSING_OR_AMBIGUOUS"}
        with requests.Session() as session:
            session.trust_env = False
            sent = False

            def one_post(url: str, **kwargs: Any) -> Any:
                nonlocal sent
                if sent:
                    raise HBEError("REQUEST_BUDGET_EXHAUSTED", "one HTTP submission per reservation")
                sent = True
                kwargs.update(
                    allow_redirects=False,
                    timeout=(config["connect_timeout_s"], config["request_timeout_s"]),
                    stream=True,
                )
                response = session.request("POST", url, **kwargs)
                try:
                    data = bytearray()
                    for chunk in response.iter_content(8192):
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE_BYTES:
                            raise HBEError("RESPONSE_TOO_LARGE", "model response")
                    response._content = bytes(data)
                    response._content_consumed = True
                finally:
                    response.close()
                return response

            original_post = providers.http_post
            providers.http_post = one_post
            try:
                return {
                    "content": backend.call(
                        body["messages"][-1]["content"],
                        system=body["messages"][0]["content"],
                        temperature=config["temperature"],
                        max_tokens=config["num_predict"],
                        seed=20261115,
                    )
                }
            finally:
                providers.http_post = original_post
    base = config["base_url"].rstrip("/")
    timeout = (config["connect_timeout_s"], config["request_timeout_s"])
    with requests.Session() as session:
        # Explicit endpoint, no environment proxy forwarding of private observations.
        session.trust_env = False

        def request(method: str, path: str, payload: dict | None = None) -> tuple[int, Any]:
            with session.request(
                method, base + path, json=payload, timeout=timeout, stream=True, allow_redirects=False
            ) as response:
                data = bytearray()
                for chunk in response.iter_content(8192):
                    data.extend(chunk)
                    if len(data) > MAX_RESPONSE_BYTES:
                        return response.status_code, {"error": "RESPONSE_TOO_LARGE"}
                try:
                    return response.status_code, json.loads(data)
                except (ValueError, UnicodeError):
                    return response.status_code, {"error": "INVALID_RESPONSE"}

        if body.get("operation") == "inspect":
            status, version = request("GET", "/api/version")
            tag_status, tags = request("GET", "/api/tags")
            if (
                status != 200
                or tag_status != 200
                or not isinstance(tags, dict)
                or not isinstance(version, dict)
            ):
                return {"error": "MODEL_UNAVAILABLE"}
            matches = [
                row
                for row in tags.get("models", [])
                if row.get("name") == config["model"] or row.get("model") == config["model"]
            ]
            if len(matches) != 1 or not matches[0].get("digest") or not version.get("version"):
                return {"error": "MODEL_MISSING"}
            return {
                "identity": {
                    "provider": provider,
                    "model": config["model"],
                    "digest": matches[0]["digest"],
                    "server_version": version["version"],
                    "status": "ready",
                }
            }
        payload = {
            "model": config["model"],
            "messages": body["messages"],
            "stream": False,
            "think": False,
            "format": body["format"],
            "options": {
                "temperature": config["temperature"],
                "num_predict": config["num_predict"],
                "seed": 20261115,
            },
        }
        status, result = request("POST", "/api/chat", payload)
        if not isinstance(result, dict):
            return {"error": "INVALID_RESPONSE"}
        if status != 200:
            detail = str(result.get("error", "")).lower()
            unsupported = (
                status in (400, 422)
                and "format" in detail
                and any(
                    word in detail for word in ("unsupported", "not support", "unmarshal", "must be a string")
                )
            )
            return {
                "error": "SCHEMA_UNSUPPORTED"
                if unsupported
                else "MODEL_MISSING"
                if status == 404
                else "HTTP_ERROR"
            }
        content = result.get("message", {}).get("content")
        return {"content": content} if isinstance(content, str) else {"error": "INVALID_RESPONSE"}


def bounded(body: dict, timeout: float) -> dict:
    if body["config"]["provider"] == "none":
        return {"error": "PROVIDER_NONE"}
    if timeout <= 0:
        return {"error": "REQUEST_TIMEOUT"}
    from gaworld.accounts.usage import child_env

    child = subprocess.Popen(
        [sys.executable, "-m", "gaworld.human_behavior.model_transport"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=child_env(os.environ.copy()),
    )
    try:
        stdout, _ = child.communicate(canonical(body), timeout=timeout)
    except subprocess.TimeoutExpired:
        child.kill()
        child.communicate()
        return {"error": "REQUEST_TIMEOUT"}
    except BaseException:
        child.kill()
        child.communicate()
        raise
    if child.returncode or len(stdout) > MAX_RESPONSE_BYTES:
        return {"error": "TRANSPORT_FAILED"}
    try:
        result = json.loads(stdout)
        return result if isinstance(result, dict) else {"error": "INVALID_RESPONSE"}
    except ValueError:
        return {"error": "INVALID_RESPONSE"}


def dispatch(body: dict, timeout: float) -> dict:
    if body["config"]["provider"] == "none":
        return {"error": "PROVIDER_NONE"}
    from gaworld.accounts import usage
    from gaworld.accounts.community import begin_model_call, settle_call

    reservation = begin_model_call()
    try:
        return bounded(body, timeout)
    finally:
        if reservation is not None:
            settle_call(*reservation)
        usage.record("human_behavior")


def inspect_model(config: dict) -> dict:
    llm = config["llm"]
    identity = {
        "provider": llm["provider"],
        "model": llm["model"],
        "digest": None,
        "server_version": None,
        "status": "disabled" if llm["provider"] == "none" else "blocked",
    }
    if llm["provider"] == "none":
        return {"identity": identity, "reason": "PROVIDER_NONE"}
    result = bounded(
        {"config": llm, "operation": "inspect"}, min(llm["request_timeout_s"], 2 * llm["connect_timeout_s"])
    )
    if "identity" in result:
        return result
    if llm["strict_required"]:
        raise HBEError("MODEL_UNAVAILABLE", result.get("error", "inspection failed"))
    return {"identity": identity, "reason": result.get("error", "MODEL_UNAVAILABLE")}


if __name__ == "__main__":
    try:
        output = _child(json.load(sys.stdin))
    except Exception:
        output = {"error": "TRANSPORT_FAILED"}
    print(canonical(output))
