"""Node recovery under a flaky hub, without starting a simulator or making network calls."""

from __future__ import annotations

from itertools import pairwise
from unittest import mock

import pytest
import requests

from gaworld.cluster import bundle, node


@pytest.fixture
def runner(tmp_path, monkeypatch):
    csv, md = tmp_path / "agents.csv", tmp_path / "profiles.md"
    csv.write_text("id,name\n1,甲\n", encoding="utf-8")
    md.write_text("甲", encoding="utf-8")
    agent = node.NodeRunner("http://hub", "w0000abcd.n1.test", tmp_path, log=mock.Mock())
    agent.heartbeat = mock.Mock(
        return_value={
            "world": {"id": "w0000abcd"},
            "node": {"id": "n1"},
            "running": True,
            "run_id": "r1",
            "agent_ids": [1],
        }
    )
    agent._request = mock.Mock(return_value=mock.Mock(content=bundle.build({}, str(csv), str(md))))
    agent.launch = mock.Mock()
    agent.launch.return_value.poll.return_value = None
    agent.forward_interventions = mock.Mock()
    agent.upload_records = mock.Mock()
    monkeypatch.setattr(node, "time", mock.Mock(wraps=node.time))
    node.time.monotonic.side_effect = lambda: float(agent.ticks)
    yield agent
    agent.http.close()


def test_download_retries_keep_beating_and_recover_in_same_run(runner):
    runner._request.side_effect = [requests.Timeout(), mock.Mock(content=b"broken zip"), mock.DEFAULT]
    runner.step()
    assert runner.state == "retrying"
    for _ in range(5):
        runner.step()
    assert runner.state == "retrying"
    assert runner._request.call_count == 2
    assert runner.heartbeat.call_count == 3
    runner.forward_interventions.assert_not_called()
    runner.step()
    assert (runner.run_id, runner.state, runner.error) == ("r1", "running", "")
    runner.launch.assert_called_once()
    runner.forward_interventions.assert_called_once()


def test_retry_delay_is_capped_and_a_new_run_can_start_immediately(runner):
    attempts = []

    def fail(*args, **kwargs):
        attempts.append(runner.ticks)
        raise requests.ConnectionError()

    runner._request.side_effect = fail
    for _ in range(92):
        runner.step()
    assert [b - a for a, b in pairwise(attempts)] == [2, 4, 8, 16, 30, 30]
    runner._request.side_effect = None
    runner.heartbeat.return_value["run_id"] = "r2"
    runner.step()
    assert (runner.run_id, runner.state) == ("r2", "running")


def test_stop_cancels_download_retry(runner):
    runner._request.side_effect = requests.Timeout()
    runner.step()
    runner.heartbeat.return_value["running"] = False
    for _ in range(6):
        runner.step()
    runner._request.assert_called_once()
    assert (runner.run_id, runner.state, runner.error) == ("", "idle", "")


def test_startup_heartbeat_failure_does_not_mark_live_process_as_failed(runner):
    runner.heartbeat.side_effect = [mock.DEFAULT, requests.Timeout(), mock.DEFAULT]
    for _ in range(3):
        runner.step()
    runner.launch.assert_called_once()
    assert (runner.state, runner.error) == ("running", "")
    assert runner.forward_interventions.call_count == runner.upload_records.call_count == 3


def test_stop_during_download_prevents_delivery_to_previous_queue(runner):
    runner.heartbeat.side_effect = [mock.DEFAULT, {**runner.heartbeat.return_value, "run_id": "r2"}]
    runner.step()
    runner.launch.return_value.terminate.assert_called_once()
    runner.forward_interventions.assert_not_called()
    assert runner.state == "idle"


@pytest.mark.parametrize("code, state", [(0, "finished"), (1, "error")])
def test_finished_process_never_restarts_in_same_run_or_polls_for_actions(runner, code, state):
    runner.step()
    runner.pending.append({"name": "player_act"})
    runner.process.returncode = runner.process.poll.return_value = code
    for _ in range(6):
        runner.step()
    runner.launch.assert_called_once()
    runner.forward_interventions.assert_called_once()
    assert not runner.pending
    assert runner.state == state
    assert runner.upload_records.call_count == 7


def test_local_launch_failure_does_not_spin(runner):
    runner.launch.side_effect = PermissionError("cannot launch")
    for _ in range(6):
        runner.step()
    runner.launch.assert_called_once()
    assert runner.state == "error"
    assert "cannot launch" in runner.error


@pytest.mark.parametrize("status, expected", [(403, "error"), (409, "retrying"), (503, "retrying")])
def test_bundle_http_errors_are_classified(runner, status, expected):
    response = requests.Response()
    response.status_code = status
    runner._request.side_effect = requests.HTTPError(response=response)
    runner.step()
    assert runner.state == expected
    runner.launch.assert_not_called()


def test_slow_transfer_does_not_defer_a_due_heartbeat(runner):
    runner.step()
    node.time.monotonic.side_effect = lambda: 10.0
    runner.heartbeat.return_value["running"] = False
    runner.step()
    assert runner.state == "idle"
    runner.forward_interventions.assert_called_once()


def test_invalid_heartbeat_does_not_interrupt_a_running_child(runner):
    runner.step()
    runner.heartbeat.return_value = {}
    runner.step()
    runner.step()
    assert runner.state == "running"
    runner.launch.return_value.terminate.assert_not_called()


@pytest.mark.parametrize("failed", ["forward_interventions", "upload_records"])
def test_failed_transfer_cannot_starve_the_other_or_prevent_stop(runner, failed):
    runner.step()
    getattr(runner, failed).side_effect = requests.HTTPError("unavailable")
    for _ in range(5):
        runner.step()
    assert runner.forward_interventions.call_count == runner.upload_records.call_count == 6
    runner.pending.append({"name": "player_act"})
    runner.heartbeat.return_value["running"] = False
    runner.step()
    assert (runner.state, runner.pending, runner.run_id) == ("idle", [], "")
    assert runner.forward_interventions.call_count == 6


@pytest.mark.parametrize("failed", ["heartbeat", "_request", "forward_interventions", "upload_records"])
def test_revocation_is_fatal_even_while_recovering(runner, failed):
    getattr(runner, failed).side_effect = node.Revoked()
    assert runner.run() == 2
    assert runner.process is None


def test_parent_closes_log_and_reaps_killed_child(tmp_path):
    runner = node.NodeRunner("http://hub", "w0000abcd.n1.test", tmp_path, log=mock.Mock())
    with mock.patch.object(node.subprocess, "Popen") as popen:
        child = runner.process = runner.launch({})
        assert popen.call_args.kwargs["stdout"].closed
        child.poll.return_value = None
        child.wait.side_effect = [node.subprocess.TimeoutExpired("sim", 8), -9]
        runner.stop()
        child.kill.assert_called_once()
        assert child.wait.call_args_list == [mock.call(timeout=8), mock.call()]
    runner.http.close()
