"""Text generation using the machine owner's ChatGPT sign-in to Codex CLI."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from gaworld.accounts import required
from gaworld.llm import call_scope, credentials
from gaworld.llm.run_state import current_ledger

_MAC_CLI = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
_LOGIN_HINT = "请在运行 GAWorld 的系统账户下执行 codex login，并选择使用 ChatGPT 登录。"


HTTP_BUDGET_ERROR = "Codex CLI 无法逐次核算内部 HTTP 请求，请为设置了 HTTP 硬预算的研究选择 API 后端。"


def personal_session() -> bool:
    return not (required() or credentials.enabled() or credentials.user_id())


def selectable_providers(providers: dict) -> dict:
    if personal_session():
        return providers
    return {
        name: cfg
        for name, cfg in providers.items()
        if isinstance(cfg, dict) and cfg.get("type") != "chatgpt_subscription"
    }


def _environment() -> dict[str, str]:
    # The child needs the CLI login and the host's network settings, never the
    # simulator's provider keys or a parent Codex session's routing overrides.
    names = (
        "HOME",
        "USER",
        "USERPROFILE",
        "SYSTEMROOT",
        "PATH",
        "TMPDIR",
        "TEMP",
        "TMP",
        "LANG",
        "CODEX_HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "SSL_CERT_FILE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
        "no_proxy",
    )
    return {key: os.environ[key] for key in names if key in os.environ}


def signed_in_cli() -> str:
    if not personal_session():
        raise ValueError("ChatGPT 订阅使用机主的 Codex 登录，仅适用于单人模式。")
    binary = os.environ.get("GAWORLD_CODEX_BIN") or (
        str(_MAC_CLI) if os.access(_MAC_CLI, os.X_OK) else shutil.which("codex")
    )
    if not binary:
        raise ValueError("未找到 Codex CLI。请安装 Codex CLI，或用 GAWORLD_CODEX_BIN 指定可执行文件。")
    try:
        status = subprocess.run(
            [binary, "login", "status"],
            capture_output=True,
            text=True,
            env=_environment(),
            stdin=subprocess.DEVNULL,
            timeout=min(10, call_scope.check() or 10),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("无法运行 Codex CLI。请检查安装或 GAWORLD_CODEX_BIN。") from exc
    lines = (status.stdout + "\n" + status.stderr).lower().splitlines()
    if status.returncode or "logged in using chatgpt" not in (line.strip() for line in lines):
        raise ValueError(_LOGIN_HINT)
    return binary


class ChatGPTSubscriptionProvider:
    supports_images = False

    def __init__(self, model: str = "", timeout: int = 120) -> None:
        self.model = model
        self.timeout = timeout

    def call(self, prompt: str, system: str | None = None, images: list | None = None) -> str:
        if images:
            raise ValueError("ChatGPT 订阅后端目前仅支持文本输入。")
        binary = signed_in_cli()
        ledger = current_ledger()
        if ledger is not None and ledger.snapshot().get("http_budget") is not None:
            raise ValueError(HTTP_BUDGET_ERROR)
        with tempfile.TemporaryDirectory(prefix="gaworld-chatgpt-") as folder:
            root = Path(folder)
            instructions = root / "instructions.txt"
            instructions.write_text(
                "Respond directly to the user's input. Return only the requested answer. "
                "Do not use tools.\n" + (system or ""),
                encoding="utf-8",
            )
            args = [
                binary,
                "--no-daemon",
                "-a",
                "never",
                "exec",
                "--ignore-user-config",
                "--ephemeral",
                "--skip-git-repo-check",
                "-c",
                'default_permissions="gaworld"',
                "-c",
                'permissions.gaworld.filesystem={ ":workspace_roots" = "read" }',
                "-c",
                "project_doc_max_bytes=0",
                "-c",
                "features.skip_host_skill_discovery=true",
                "-c",
                'forced_login_method="chatgpt"',
                "-c",
                'model_provider="openai"',
                "-c",
                'web_search="disabled"',
                "-c",
                'model_instructions_file="instructions.txt"',
            ]
            for feature in (
                "shell_tool",
                "unified_exec",
                "apps",
                "plugins",
                "hooks",
                "browser_use",
                "computer_use",
                "image_generation",
                "multi_agent",
                "multi_agent_v2",
                "memories",
                "code_mode_host",
            ):
                args.extend(["-c", f"features.{feature}=false"])
            if self.model:
                args.append(f"--model={self.model}")
            answer = root / "answer.txt"
            try:
                result = subprocess.run(
                    [*args, "--output-last-message", str(answer), "-"],
                    cwd=root,
                    env=_environment(),
                    input=prompt,
                    text=True,
                    encoding="utf-8",
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    timeout=min(self.timeout, call_scope.check() or self.timeout),
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Codex 模型调用超时，请稍后重试或调高模型超时设置。") from exc
            if result.returncode:
                # CLI diagnostics can echo the entire resident prompt. Expose
                # only known categories, never the raw transcript.
                detail = result.stderr.lower()
                if any(word in detail for word in ("usage limit", "quota", "rate limit", "429")):
                    raise RuntimeError("ChatGPT 订阅额度或速率已达上限，请稍后重试。")
                if any(word in detail for word in ("unauthorized", "401", "refresh token")):
                    raise RuntimeError(_LOGIN_HINT)
                raise RuntimeError("Codex 调用失败，请检查网络、模型权限和 Codex CLI 版本。")
            reply = answer.read_text(encoding="utf-8").strip() if answer.is_file() else ""
            if not reply:
                raise RuntimeError("Codex 未返回模型正文。")
            return reply
