"""The relay server: an HTTP face on :class:`gaworld.cluster.relay.DistributedRelayBackend`.

Run it with ``python -m gaworld.apps.distributed_comm_server``. The store
itself lives in :mod:`gaworld.cluster.relay` so that domain code (the
distributed-world hub) can use it without reaching into the HTTP layer.
"""

from __future__ import annotations

import argparse
import json
import os  # noqa: F401  -- kept so `patch("...distributed_comm_server.os.replace")` resolves
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gaworld.cluster.relay import DistributedRelayBackend, _to_int
from gaworld.settings import CONFIG

__all__ = ["DistributedRelayBackend", "DistributedRelayRequestHandler", "main", "run_server"]


class DistributedRelayRequestHandler(BaseHTTPRequestHandler):
    backend = None

    def _read_json(self):
        raw_len = self.headers.get("Content-Length", "0")
        size = _to_int(raw_len, 0)
        if size <= 0:
            return {}
        raw = self.rfile.read(size)
        if not raw:
            return {}
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _write_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _extract_token(self):
        """Extract bearer token from Authorization header."""
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return auth.strip()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/health":
            self._write_json(200, {"ok": True})
            return
        if path == "/snapshot":
            self._write_json(200, self.backend.snapshot())
            return
        if path == "/directory":
            cluster = (query.get("cluster") or ["default"])[0]
            self._write_json(200, self.backend.get_directory(cluster))
            return
        if path == "/tick":
            self._write_json(200, self.backend.get_tick())
            return
        if path == "/agents/profiles":
            cluster = (query.get("cluster") or ["default"])[0]
            self._write_json(200, self.backend.list_agent_profiles(cluster))
            return
        if path == "/social/snapshot":
            cluster = (query.get("cluster") or ["default"])[0]
            limit = (query.get("limit") or ["20"])[0]
            self._write_json(200, self.backend.social_snapshot(cluster, recent_limit=limit))
            return
        if path == "/social/agents":
            cluster = (query.get("cluster") or ["default"])[0]
            self._write_json(200, self.backend.list_social_agents(cluster))
            return
        if path == "/social/edges":
            cluster = (query.get("cluster") or ["default"])[0]
            self._write_json(200, self.backend.list_social_edges(cluster))
            return
        if path == "/social/messages/recent":
            cluster = (query.get("cluster") or ["default"])[0]
            limit = (query.get("limit") or ["20"])[0]
            self._write_json(200, self.backend.list_recent_social_messages(cluster, limit=limit))
            return
        if path.startswith("/agents/profile/"):
            aid_str = path.rsplit("/", 1)[-1]
            cluster = (query.get("cluster") or ["default"])[0]
            self._write_json(200, self.backend.get_agent_profile(cluster, aid_str))
            return
        self._write_json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path == "/register":
            payload = self._read_json()
            agent_type = str(payload.get("agent_type", "native"))
            # Token auth required for OpenClaw registrations.
            if agent_type == "openclaw":
                cluster = str(payload.get("cluster", "default"))
                token = payload.get("token") or self._extract_token()
                if not self.backend.verify_token(cluster, token):
                    self._write_json(403, {"ok": False, "error": "invalid token"})
                    return
            data = self.backend.register_agents(
                cluster=payload.get("cluster", "default"),
                node_id=payload.get("node_id", "node"),
                agents=payload.get("agents", []),
                agent_type=agent_type,
            )
            self._write_json(200, data)
            return
        if self.path == "/tick":
            payload = self._read_json()
            data = self.backend.update_tick(
                day=payload.get("day", 0),
                time_str=payload.get("time", "00:00"),
                background=payload.get("background", ""),
            )
            self._write_json(200, data)
            return
        if self.path == "/auth/token":
            payload = self._read_json()
            token = str(payload.get("token", "")).strip()
            cluster = str(payload.get("cluster", "default"))
            if not token:
                self._write_json(400, {"ok": False, "error": "token required"})
                return
            self.backend.add_auth_token(cluster, token)
            self._write_json(200, {"ok": True})
            return
        if self.path == "/message/send":
            payload = self._read_json()
            data = self.backend.send_message(
                cluster=payload.get("cluster", "default"),
                node_id=payload.get("node_id", "node"),
                message=payload.get("message", {}),
            )
            status = 200 if data.get("ok") else 400
            self._write_json(status, data)
            return
        if self.path == "/message/poll":
            payload = self._read_json()
            data = self.backend.poll_messages(
                cluster=payload.get("cluster", "default"),
                recipient_ids=payload.get("recipient_ids", []),
                since_map=payload.get("since", {}),
                limit=payload.get("limit", 100),
            )
            self._write_json(200, data)
            return
        self._write_json(404, {"ok": False, "error": "not found"})


def run_server(host, port, state_path, max_messages):
    backend = DistributedRelayBackend(state_path=state_path, max_messages=max_messages)
    DistributedRelayRequestHandler.backend = backend
    server = ThreadingHTTPServer((host, int(port)), DistributedRelayRequestHandler)
    print(f"[distributed-relay] listening on http://{host}:{int(port)}")
    print(f"[distributed-relay] state path: {state_path}")
    print(f"[distributed-relay] max messages: {int(max_messages)}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _build_arg_parser():
    parser = argparse.ArgumentParser(description="Distributed communication relay server")
    distributed_cfg = CONFIG.get("distributed", {})
    server_cfg = distributed_cfg.get("server", {}) if isinstance(distributed_cfg.get("server"), dict) else {}
    parser.add_argument("--host", default=server_cfg.get("host", "0.0.0.0"), help="Bind host")
    parser.add_argument(
        "--port", type=int, default=_to_int(server_cfg.get("port", 8877), 8877), help="Bind port"
    )
    parser.add_argument(
        "--state-path",
        default=server_cfg.get("state_path", "output/distributed/relay_state.json"),
        help="State persistence path",
    )
    parser.add_argument(
        "--max-messages",
        type=int,
        default=_to_int(server_cfg.get("max_messages", 20000), 20000),
        help="Max retained messages",
    )
    return parser


def main():
    parser = _build_arg_parser()
    args = parser.parse_args()
    run_server(
        host=args.host,
        port=args.port,
        state_path=args.state_path,
        max_messages=args.max_messages,
    )


if __name__ == "__main__":
    main()
