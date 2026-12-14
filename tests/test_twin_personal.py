"""Device pairing and optimistic updates to the private twin notebook."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from gaworld.twin import binding
from gaworld.twin.backend import TwinBackend


@pytest.fixture
def twin(tmp_path):
    return TwinBackend(root=tmp_path, bindings_path=tmp_path / "bindings.json", city_places=[])


def test_pairing_shares_only_the_intended_notebook(twin):
    code = binding.issue_code(7, path=twin.bindings_path)
    token = twin.authenticate(code)["token"]
    other = twin.authenticate(code)["token"]
    change = {"key": "profile", "revision": 0, "value": {"nickname": "海风"}}
    assert twin.save_personal(token, change)["record"]["revision"] == 1
    assert twin.personal(other)["records"] == []
    pair = twin.pair_device(token)["code"]
    linked = twin.authenticate(pair)
    assert linked["agent_id"] == 7
    assert twin.personal(linked["token"]) == twin.personal(token)
    assert twin.authenticate(pair)["status"] == 403
    assert pair not in twin.bindings_path.read_text()
    assert twin.save_personal(linked["token"], change)["record"]["revision"] == 1
    assert twin.bind(token, 8)["ok"]
    assert twin.personal(token)["records"][0]["value"] == {"nickname": "海风"}
    binding.revoke_code(code, path=twin.bindings_path)
    assert twin.personal(linked["token"])["status"] == 401
    assert twin.pair_device(token)["status"] == 401


def test_pairing_expires_and_can_be_used_only_once(twin, monkeypatch):
    code = binding.issue_code(7, path=twin.bindings_path)
    token = twin.authenticate(code)["token"]
    pair = twin.pair_device(token)["code"]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(twin.authenticate, [pair, pair]))
    assert sum(bool(item.get("token")) for item in results) == 1
    pair = twin.pair_device(token)["code"]
    monkeypatch.setattr(binding.time, "time", lambda: 10**12)
    assert twin.authenticate(pair)["status"] == 403


def test_incremental_conflict_and_clear(twin):
    token = twin.authenticate(binding.issue_code(7, path=twin.bindings_path))["token"]
    draft = {"key": "2026-11-28", "revision": 0}
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda steps: twin.save_personal(token, {**draft, "value": {"steps": steps}}), [0, 50])
        )
    assert sorted(item["status"] for item in results) == [200, 409]
    server = twin.personal(token)["records"][0]
    assert server["revision"] == 1
    assert twin.personal(token, 1)["records"] == []
    cleared = twin.save_personal(token, {**draft, "revision": 1, "value": {}})
    assert cleared["record"]["revision"] == 2
    assert twin.personal(token, 1)["records"] == [cleared["record"]]
    assert twin.save_personal(token, {**draft, "value": {"steps": 40}})["status"] == 409


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("2026-02-30", {}),
        ("2026-11-28", {"steps": -1}),
        ("2026-11-28", {"sleep": 25}),
        ("2026-11-28", {"steps": True}),
        ("2026-11-28", {"sleep": float("nan")}),
        ("profile", {"goals": "x" * 1001}),
        ("profile", {"owner": "other"}),
    ],
)
def test_invalid_entry_leaves_notebook_empty(twin, key, value):
    token = twin.authenticate(binding.issue_code(7, path=twin.bindings_path))["token"]
    assert twin.save_personal(token, {"key": key, "value": value, "revision": 0})["status"] == 400
    assert twin.personal(token)["records"] == []


def test_devices_can_disconnect_a_peer_without_revoking_the_invite(twin):
    invite = binding.issue_code(7, path=twin.bindings_path)
    first = twin.authenticate(invite)["token"]
    separate = twin.authenticate(invite)["token"]
    peer = twin.authenticate(twin.pair_device(first)["code"])["token"]
    devices = twin.devices(first)["devices"]
    assert len(devices) == 2
    other = next(device for device in devices if not device["current"])
    assert twin.disconnect(separate, other["id"])["status"] == 404
    assert twin.disconnect(first, other["id"])["ok"]
    assert twin.personal(peer)["status"] == 401
    assert twin.personal(first)["ok"]
