"""Phone-to-simulation contract for an activity shared without a position."""

from types import SimpleNamespace

import pytest

from gaworld.twin import binding, stages
from gaworld.twin.backend import TwinBackend


@pytest.mark.parametrize("loc", [None, {"lat": 0, "lng": 0, "source": "manual"}])
def test_activity_only_reaches_memory_without_moving_resident(tmp_path, monkeypatch, loc):
    bindings = tmp_path / "bindings.json"
    server = TwinBackend(root=tmp_path, bindings_path=bindings, city_places=[])
    token = server.authenticate(binding.issue_code(agent_id=7, path=bindings))["token"]
    report = {
        "bound_agent": 7,
        "report_id": "ios-1",
        "action_tag": "work",
        "note": "今日日程 · 会议",
        "ts": 1000.2,
        "tz_offset": 480,
    }
    if loc:
        report["loc"] = loc
    assert server.submit(token, [report])["accepted"] == 1
    assert server.submit(token, [report])["duplicates"] == 1
    assert server.submit(token, [{**report, "bound_agent": 8}])["status"] == 409
    point = server.trail(token)["points"][0]
    assert not point["has_location"] and point["grid"] is None
    episodes = []
    monkeypatch.setattr(stages, "append_agent_episode", lambda _, entry, cfg: episodes.append(entry))
    sim = SimpleNamespace(
        config={"twin": {"root": tmp_path, "enabled": True}},
        agent_ext=lambda agent, key: agent.setdefault(key, {}),
    )
    resident = {"id": 7, "locations": {"current": "家"}}
    step = {"_location": "家"}
    stages.twin_perceive(resident, step, sim)
    stages.twin_mirror(resident, step, sim, now_ts=1001)
    assert report["note"] in step["_perception"] and "异地" not in step["_perception"]
    assert report["note"] in step["_act"] and step["_location"] == "家"
    assert episodes[0]["location"] == ""
    stages.twin_perceive(resident, {}, sim)
    assert len(episodes) == 1


def test_profile_follows_owner_and_binding_not_activity_or_notebook(tmp_path):
    path = tmp_path / "bindings.json"
    server = TwinBackend(root=tmp_path, bindings_path=path, city_places=[])
    code = binding.issue_code(agent_id=7, path=path)
    token = server.authenticate(code)["token"]
    other = server.authenticate(binding.issue_code(agent_id=8, path=path))["token"]
    paired = server.authenticate(server.pair_device(token)["code"])["token"]
    sim = SimpleNamespace(config={"twin": {"enabled": True, "root": tmp_path, "bindings_path": path}})

    def perceive(agent):
        step = {"_perception": "早上"}
        stages.twin_perceive({"id": agent}, step, sim)
        return step["_perception"]

    payload = {"bound_agent": 7, "revision": 0, "text": "爱好观鸟"}
    server.save_personal(token, {"key": "profile", "revision": 0, "value": {"goals": "私人内容"}})
    assert server.shared("invalid")["status"] == 401
    assert server.shared(other, payload=payload, write=True)["status"] == 409
    assert server.shared(token, payload=payload, write=True)["revision"] == 1
    assert server.shared(paired, payload=payload, write=True)["revision"] == 1
    assert server.shared(other)["text"] == ""
    assert server.shared(paired)["text"] == "爱好观鸟"
    assert perceive(7).endswith("爱好观鸟") and "私人内容" not in perceive(7)
    assert perceive(8) == "早上"
    assert server.snapshot(token)["report"] is None
    for text, status in [("过期版本", 409), ("x" * 4001, 400), (123, 400)]:
        assert server.shared(paired, payload={**payload, "text": text}, write=True)["status"] == status
    assert server.shared(token, payload={**payload, "revision": 1, "text": ""}, write=True)["revision"] == 2
    assert perceive(7) == "早上"
    server.shared(token, payload={**payload, "revision": 2}, write=True)
    assert server.bind(token, 9)["ok"]
    assert server.shared(token)["text"] == ""
    assert perceive(9) == "早上"
    assert perceive(7).endswith("爱好观鸟")
    binding.revoke_code(code, path)
    assert perceive(7) == "早上"


def test_ios_http_roundtrip_without_network(tmp_path):
    """Use the real HTTP handler and JSON framing, including on hosts without TCP bind."""
    import io
    import json
    from uuid import uuid4

    from gaworld.apps.twin_server import make_handler

    path = tmp_path / "bindings.json"
    roster = tmp_path / "roster.csv"
    roster.write_text("id,name,job,age\n7,测试,研究员,30\n", encoding="utf-8")
    server = TwinBackend(root=tmp_path, bindings_path=path, roster_path=roster, city_places=[])
    responses = iter(
        [
            '{"name":"小帆","daily_life":"早睡早起"}',
            '{"voice":{"phrases":["来试试"]}}',
            '{"heuristics":[{"rule":"先易后难"}]}',
            '{"brief":"跑完步去上班","memory":"沿河跑步"}',
        ]
    )
    server.model = lambda _: next(responses)
    handler = make_handler(server)
    token = ""

    def request(route, payload=None, status=200):
        data = b"" if payload is None else json.dumps(payload).encode()
        method = "GET" if payload is None else "POST"
        raw = (
            f"{method} /api/twin/{route} HTTP/1.0\r\n"
            f"Authorization: Bearer {token}\r\nContent-Length: {len(data)}\r\n\r\n"
        ).encode() + data
        reply = io.BytesIO()
        connection = SimpleNamespace(makefile=lambda *_: io.BytesIO(raw), sendall=reply.write)
        handler(connection, ("127.0.0.1", 0), None)
        headers, body = reply.getvalue().split(b"\r\n\r\n")
        assert int(headers.split()[1]) == status
        assert b"Cache-Control: no-store" in headers
        return json.loads(body)

    request("shared-profile", status=401)
    token = request("auth", {"code": binding.issue_code(path=path)})["token"]
    request("shared-profile", status=409)
    agent = request("agents")["agents"][0]
    assert request("bind", {"agent_id": agent["id"]})["agent_id"] == 7
    material = {"bound_agent": 7, "revision": 0, "text": "每天散步"}
    assert request("shared-profile", material)["revision"] == 1
    assert request("shared-profile")["text"] == material["text"]
    request("shared-profile", {**material, "text": "stale"}, status=409)
    data = [{"bound_agent": 7, "ts": 100.5, "tz_offset": 480, "report_id": "a", "note": "慢跑"}]
    assert request("report", data)["accepted"] == 1
    assert request("report", data)["duplicates"] == 1
    assert request("reports")["reports"][0]["note"] == "慢跑"
    assert request("amend", {"target": "a", "op": "delete"})["ok"]
    assert request("reports")["reports"] == []
    preview = request("distill", {"name": "小帆", "text": "我每天早睡早起，上班前跑步。"})
    assert preview["portrait"]["routine"] == "早睡早起"
    assert request("agents")["current"] == 7
    portrait = {**preview["portrait"], "routine": "只在工作日晨跑"}
    key = request("create", {"request_id": str(uuid4()), "portrait": portrait})["agent_id"]
    assert key < 0 and request("agents")["current"] == key
    request("advance", {"bound_agent": 7, "day": 1}, status=409)
    result = request("advance", {"bound_agent": key, "day": 1})["personal_day"]
    assert result["text"] == "跑完步去上班" and not result["fallback"]
    assert request("life")["personal_day"] == result
    assert request("logout", {})["ok"]
    request("reports", status=401)
    request("shared-profile", status=401)
