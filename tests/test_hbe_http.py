"""Real HTTP guards, cookies, public-world privacy and authorized downloads."""

import http.client
import json
import threading
from http.server import ThreadingHTTPServer

from gaworld.accounts import AccountStore
from gaworld.apps import dashboard_server, runs, world_paths


def test_http_requires_login_world_owner_and_private_result_owner(tmp_path, monkeypatch):
    store = AccountStore(str(tmp_path / "accounts.sqlite"))
    store.init_schema()
    alice = store.create_user("alice", "correct horse")
    bob = store.create_user("bob", "correct horse")
    world = store.create_world(alice["id"], "Alice world")
    other = store.create_world(alice["id"], "Other world")
    store.set_world_visibility(world["id"], "open")
    tokens = {user["id"]: store.open_session(user["id"]) for user in (alice, bob)}
    monkeypatch.setenv("GAWORLD_ACCOUNTS_DB", str(tmp_path / "accounts.sqlite"))
    monkeypatch.delenv("GAWORLD_DASHBOARD_TOKEN", raising=False)
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    config = tmp_path / "dashboard_config.json"
    config.write_text("{}")
    monkeypatch.setattr(world_paths, "DASHBOARD_CONFIG_PATH", str(config))
    monkeypatch.setattr(runs, "WORLD_RUNS", {})
    monkeypatch.setattr(runs, "RUN_STATE", {"process": None})
    monkeypatch.setattr(runs, "RUN_QUEUE", [])
    monkeypatch.setattr(runs, "gate_open", lambda *args: False)
    monkeypatch.setattr(runs, "ensure_dispatcher", lambda: None)
    server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard_server.DashboardHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(method, path, user=None, selected=None, payload=None):
        conn = http.client.HTTPConnection(*server.server_address, timeout=5)
        headers = {"Content-Type": "application/json"}
        if user:
            headers["Cookie"] = (
                f"gaworld_session={tokens[user['id']]}; gaworld_world={(selected or world)['id']}"
            )
        conn.request(method, path, body=json.dumps(payload) if payload is not None else None, headers=headers)
        response = conn.getresponse()
        status, raw = response.status, response.read()
        conn.close()
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw

    try:
        assert request("GET", "/api/hbe/runs")[0] == 401
        assert request("POST", "/api/hbe/start", bob, payload={})[0] == 403
        code, body = request(
            "POST", "/api/hbe/start", alice, payload={"config": {"simulation": {"agents": 2, "days": 1}}}
        )
        assert code == 202, body
        job_id = body["id"]
        assert request("GET", "/api/hbe/runs", bob)[1]["runs"] == []
        assert request("GET", f"/api/hbe/run?id={job_id}", bob)[0] == 404
        assert request("GET", f"/api/hbe/run?id={job_id}", alice, other)[0] == 404
        assert request("POST", "/api/hbe/stop", bob, payload={"id": job_id})[0] == 403
        folder = tmp_path / "output" / "worlds" / world["id"] / "human_behavior" / job_id / "result"
        folder.mkdir()
        (folder / "report.md").write_text("private report")
        assert request("GET", f"/api/hbe/download?id={job_id}&artifact=report", alice) == (
            200,
            b"private report",
        )
        assert request("GET", f"/api/hbe/download?id={job_id}&artifact=report", bob)[0] == 404
        for method in ("GET", "HEAD"):
            assert (
                request(
                    method, f"/output/worlds/{world['id']}/human_behavior/{job_id}/result/report.md", alice
                )[0]
                == 404
            )
        assert request("POST", "/api/hbe/stop", alice, payload={"id": job_id})[1]["status"] == "cancelled"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
