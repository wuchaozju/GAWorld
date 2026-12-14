"""Browser routine parity and lease fencing for optional mobile participation."""

import json
import subprocess
from pathlib import Path

import pytest

from gaworld.human_behavior.contracts import HBEError
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.routine import propose

WORKER = Path(__file__).resolve().parents[1] / "site/mobile/compute-worker.js"


def test_browser_decisions_match_python_at_schedule_boundaries():
    from gaworld.human_behavior.mobile_compute import project

    state = build_fixture(3, 2, 31, disruption=False)
    inputs, expected = [], []
    for who in ("a0000", "a0001"):
        agent = state[f"agent:{who}"]
        routes = {key: val | {"version": 1} for key, val in state.items() if key.startswith("edge:")}
        for day in (0, 6):
            for hour in (
                0,
                agent["wake_s"],
                agent["wake_s"] + 1800,
                30599,
                30600,
                43200,
                45000,
                61200,
                64800,
                66600,
                68400,
                79200,
                86399,
            ):
                for place, edges in ((agent["home_id"], routes), ("work", routes), ("work", {})):
                    obs = {
                        "sim_time_s": day * 86400 + hour,
                        "agent_id": who,
                        "self": agent | {"location_id": place},
                        "routes": edges,
                    }
                    packet = project(obs, 31, obs["sim_time_s"])
                    assert "account_id" not in json.dumps(packet)
                    inputs.append(packet)
                    try:
                        intent = propose(obs, 31)
                        expected.append(
                            {
                                key: getattr(intent, key)
                                for key in ("activity", "location_id", "duration_s", "route_id")
                            }
                        )
                    except HBEError as exc:
                        expected.append({"error": exc.code})
    script = "const solve=require(process.argv[1]); const fs=require('fs'); process.stdout.write(JSON.stringify(JSON.parse(fs.readFileSync(0,'utf8')).map(solve)))"
    output = subprocess.run(
        ["node", "-e", script, str(WORKER)],
        input=json.dumps(inputs),
        text=True,
        capture_output=True,
        check=True,
    )
    assert json.loads(output.stdout) == expected


def test_revoked_and_superseded_devices_cannot_submit(tmp_path):
    from gaworld.human_behavior.mobile_compute import Desk

    with Desk.create(tmp_path, "trusted") as desk:
        first = desk.grant(["a0000"])
        second = desk.grant(["a0001"])
        desk.publish([("a0000", "event-one", {"test": 1})])
        assert desk.claim(second["token"]) == []
        (task,) = desk.claim(first["token"])
        answer = {key: task[key] for key in ("id", "revision", "lease")}
        answer["result"] = {"error": "NO_FEASIBLE_ACTION"}
        assert desk.submit(first["token"], [answer]) == ["received"]
        assert desk.submit(first["token"], [answer]) == ["received"]
        desk.revoke(first["device"])
        assert desk.take("event-one", task["revision"]) is None
        with pytest.raises(HBEError, match="device"):
            desk.submit(first["token"], [answer])


def test_lease_reissue_input_revision_and_retries(tmp_path, monkeypatch):
    from gaworld.human_behavior import mobile_compute

    clock = [1000]
    monkeypatch.setattr(mobile_compute.time, "time", lambda: clock[0])
    with mobile_compute.Desk.create(tmp_path, "shadow") as desk:
        first, second = (desk.grant(["a0001"])["token"] for _ in range(2))
        desk.publish([("a0001", "e", {"open": True})])
        (first_task,) = desk.claim(first)
        clock[0] += 9
        (next_task,) = desk.claim(second)
        assert next_task["lease"] > first_task["lease"]
        answer = {"result": {"error": "NO_FEASIBLE_ACTION"}}
        assert desk.submit(first, [first_task | answer]) == ["expired"]
        assert desk.submit(second, [next_task | answer]) == ["received"]
        assert desk.submit(second, [next_task | {"result": {}}]) == ["conflict"]
        desk.publish([("a0001", "e", {"open": False})])
        assert desk.take("e", next_task["revision"]) is None
        (latest,) = desk.claim(first)
        desk.release(first)
        assert desk.submit(first, [latest | answer]) == ["expired"]
        (current,) = desk.claim(second)
        assert current["revision"] != next_task["revision"]
        assert desk.submit(second, [current | answer]) == ["received"]
        assert desk.take("e", current["revision"]) == answer["result"]
        assert desk.take("e", current["revision"]) is None


def test_terminal_reconciles_selected_only_against_authoritative_receipt(tmp_path):
    import sqlite3
    from contextlib import closing

    from gaworld.human_behavior.mobile_compute import Desk, close_attempt

    result = tmp_path / "result"
    result.mkdir()
    with closing(sqlite3.connect(result / "state.sqlite")) as state:
        state.execute("CREATE TABLE commits(idempotency_key TEXT PRIMARY KEY)")
        state.execute("INSERT INTO commits VALUES ('propose:committed')")
        state.commit()
    with Desk.create(tmp_path, "trusted") as desk:
        token = desk.grant(["a0000"])["token"]
        for key in ("committed", "lost"):
            desk.publish([("a0000", key, {"x": 1})])
            (task,) = desk.claim(token)
            desk.submit(token, [task | {"result": {"activity": "meal"}}])
            assert desk.take(key, task["revision"])
            desk.stage_receipt(key, "propose:" + key, "accepted")
        close_attempt(tmp_path, desk)
        close_attempt(tmp_path, desk)
        counts = desk.stats(token)["counts"]
        assert counts["accepted"] == counts["expired"] == 1


def test_invitation_retry_is_bound_to_the_redeeming_device_and_revocation(tmp_path):
    from gaworld.human_behavior.mobile_compute import Desk

    with Desk.create(tmp_path, "shadow") as desk:
        invite = desk.invite(["a0000"])
        grant = desk.exchange(invite["code"], "a" * 64)
        assert desk.exchange(invite["code"], "a" * 64) == grant
        with pytest.raises(HBEError):
            desk.exchange(invite["code"], "b" * 64)
        desk.revoke(grant["device"])
        with pytest.raises(HBEError):
            desk.exchange(invite["code"], "a" * 64)


def test_invalid_venue_on_trusted_phone_falls_back_to_normal_run(tmp_path, monkeypatch):
    from gaworld.human_behavior.envelope import normalized_events
    from gaworld.human_behavior.mobile_compute import Desk
    from gaworld.human_behavior.mobile_policy import MobilePolicy
    from gaworld.human_behavior.runtime import run
    from gaworld.human_behavior.storage import Store

    initialize = MobilePolicy.initialize
    with Desk.create(tmp_path, "trusted") as desk:
        token = desk.grant(["a0001"])["token"]

        def send_bad_activity(policy):
            initialize(policy)
            (task,) = desk.claim(token)
            answer = {
                "activity": "work_or_study",
                "location_id": "home0",
                "duration_s": 1500,
                "route_id": None,
            }
            assert desk.submit(token, [task | {"result": answer}]) == ["received"]

        monkeypatch.setattr(MobilePolicy, "initialize", send_bad_activity)
        run(tmp_path / "mobile", agents=2, days=1, seed=41, mobile_desk=desk)
        assert desk.stats(token)["counts"]["mismatch"] == 1
    run(tmp_path / "reference", agents=2, days=1, seed=41)
    with Store(tmp_path / "mobile/state.sqlite") as left, Store(tmp_path / "reference/state.sqlite") as right:
        assert normalized_events(left.events()) == normalized_events(right.events())


def test_missing_inbox_allows_simulation_to_use_server(tmp_path):
    from gaworld.human_behavior.worker import mobile_inbox

    with mobile_inbox(tmp_path) as desk:
        assert desk is None
