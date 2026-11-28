"""Isolated no-model benchmark child with Python socket operations blocked."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

from .contracts import HBEError
from .storage import atomic_json


def main(audit_path: Path, arguments: list[str]) -> int:
    attempts = 0
    model_attempts = 0
    from gaworld.llm import providers

    original_model = providers.call_llm

    def blocked_model(*_args: object, **_kwargs: object) -> None:
        nonlocal model_attempts
        model_attempts += 1
        raise HBEError("MODEL_FORBIDDEN", "provider none forbids indirect model calls")

    names = ("connect", "connect_ex", "sendto", "sendmsg")
    original = {name: getattr(socket.socket, name) for name in names if hasattr(socket.socket, name)}

    def blocked(*_args: object, **_kwargs: object) -> None:
        nonlocal attempts
        attempts += 1
        raise HBEError("NETWORK_FORBIDDEN", "offline benchmark attempted a socket operation")

    providers.call_llm = blocked_model
    for name in original:
        setattr(socket.socket, name, blocked)
    try:
        from .cli import main as cli_main

        return cli_main(["run", *arguments])
    finally:
        providers.call_llm = original_model
        for name, method in original.items():
            setattr(socket.socket, name, method)
        atomic_json(
            audit_path,
            {
                "socket_attempts": attempts,
                "model_attempts": model_attempts,
                "model_guard": "gaworld.llm.providers.call_llm",
                "python_socket_guard": True,
                "scope": "Python socket connect/connect_ex/sendto/sendmsg; not OS byte telemetry",
            },
        )


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), sys.argv[2:]))
