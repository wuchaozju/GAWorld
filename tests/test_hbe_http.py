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
        assert request("GET", "/api/hbe/view?id=anything")[0] == 401
        assert request("GET", "/api/hbe/runs", alice)[1]["can_manage"] is True
        assert request("GET", "/api/hbe/runs", bob)[1]["can_manage"] is False
        assert request("POST", "/api/hbe/start", bob, payload={})[0] == 403
        code, body = request(
            "POST", "/api/hbe/start", alice, payload={"config": {"simulation": {"agents": 2, "days": 1}}}
        )
        assert code == 202, body
        job_id = body["id"]
        assert request("GET", "/api/hbe/runs", bob)[1]["runs"] == []
        assert request("GET", f"/api/hbe/run?id={job_id}", bob)[0] == 404
        assert request("GET", f"/api/hbe/run?id={job_id}", alice, other)[0] == 404
        assert request("GET", f"/api/hbe/view?id={job_id}", bob)[0] == 404
        assert request("GET", f"/api/hbe/view?id={job_id}", alice, other)[0] == 404
        assert request("GET", f"/api/hbe/view?id={job_id}&page=bad", alice)[0] == 400
        assert request("GET", f"/api/hbe/view?id={job_id}&page=1&page=2", alice)[0] == 400
        status, queued = request("GET", f"/api/hbe/view?id={job_id}", alice)
        assert status == 200 and queued["job"]["status"] == "queued"
        assert queued["can_manage"] and not queued["can_resume"]
        assert queued["progress"] == {"commit_index": None, "horizon_s": 86400, "sim_time_s": None}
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

        code, mobile = request(
            "POST",
            "/api/hbe/start",
            alice,
            payload={
                "config": {"simulation": {"agents": 2, "days": 1}},
                "mobile": {"mode": "shadow", "agents": ["a0000"]},
            },
        )
        assert code == 202, mobile
        job = {"id": mobile["id"]}
        owner = job | {"token": mobile["device_grant"]["token"]}
        assert request("POST", "/api/hbe/mobile/invite", bob, payload=job | {"agents": ["a0001"]})[0] == 403
        code, invitation = request(
            "POST", "/api/hbe/mobile/invite", alice, payload=job | {"agents": ["a0001"]}
        )
        assert code == 200
        exchange = job | {"code": invitation["code"]}
        assert request("POST", "/api/hbe/mobile/exchange", alice, other, exchange)[0] == 404
        code, joined = request("POST", "/api/hbe/mobile/exchange", bob, payload=exchange)
        assert code == 200
        assert request("POST", "/api/hbe/mobile/exchange", bob, payload=exchange)[0] == 403
        device = job | {"token": joined["token"]}
        assert request("POST", "/api/hbe/mobile/resume", bob, payload=device)[1]["agents"] == ["a0001"]
        assert request("POST", "/api/hbe/mobile/resume", alice, payload=owner)[1]["agents"] == ["a0000"]
        assert request("POST", "/api/hbe/mobile/resume", alice, other, device)[0] == 404
        assert request("POST", "/api/hbe/mobile/claim", bob, payload=device | {"version": "old"})[0] == 400
        assert (
            request(
                "POST", "/api/hbe/mobile/claim", bob, payload=device | {"version": "hbe-mobile-routine-v1"}
            )[1]["tasks"]
            == []
        )
        assert (
            request("POST", "/api/hbe/mobile/revoke", alice, payload=job | {"device": joined["device"]})[0]
            == 200
        )
        assert request("POST", "/api/hbe/mobile/resume", bob, payload=device)[0] == 403
        assert (
            request("GET", f"/output/worlds/{world['id']}/human_behavior/{mobile['id']}/mobile.sqlite", bob)[
                0
            ]
            == 404
        )
        assert "device_grant" not in request("GET", f"/api/hbe/run?id={mobile['id']}", alice)[1]
        assert request("POST", "/api/hbe/stop", alice, payload=job)[1]["status"] == "cancelled"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
