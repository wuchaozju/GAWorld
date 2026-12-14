"""The hub owns the daily environment, even with unrelated schedules on each node."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from gaworld.cluster import environment
from gaworld.env.system import EnvironmentSystem


def config(node="hub", timeout=0):
    return {
        "cluster": {
            "enabled": True,
            "shared_environment": True,
            "node_id": node,
            "run_id": "r7",
            "hub_url": "https://hub.test/",
            "token": f"test-{node}",
            "sync_timeout_seconds": timeout,
        },
        "environment": {
            "enabled": True,
            "event_chance": 1,
            "natural_events": ["Fog", "Wind", "Rain"],
            "social_events": ["Fair", "Concert"],
            "private": "never-ship",
        },
        "external_environment": {
            "enabled": True,
            "seed": 0,
            "intraday": {
                "natural_shock_chance": 1,
                "natural_shocks": ["Thunder"],
                "token": "never-ship",
            },
        },
        "llm": {"api_key": "never-ship"},
        "anomaly": {"enabled": True, "intraday_threshold": 0.01, "local_path": "never-ship"},
    }


def response(data):
    reply = requests.Response()
    reply.status_code = 200
    reply._content = json.dumps(data).encode()
    return reply


@pytest.fixture
def snapshots(monkeypatch):
    cache = {}

    def post(url, *, headers, json, timeout):
        assert url == "https://hub.test/api/cluster/node/environment"
        assert 0 < timeout <= 5
        key = json["run_id"], json["day"], json["span"]
        if "snapshot" in json:
            assert headers["Authorization"] == "Bearer test-hub"
            assert set(json) == {"day", "span", "run_id", "snapshot"}
            cache[key] = json["snapshot"]
            return response({"ready": True})
        assert headers["Authorization"] == "Bearer test-n1"
        assert set(json) == {"day", "span", "run_id"}
        return response({"ready": key in cache, "snapshot": cache.get(key)})

    monkeypatch.setattr(environment.requests, "post", post)
    return cache


def test_hub_generates_once_and_node_uses_hub_templates_and_model_rules(snapshots):
    llm = Mock(
        return_value=json.dumps(
            {
                "day_summary": "Cloudy",
                "day_events": [{"type": "natural", "name": "Clouds"}],
                "intraday_rules": {
                    "natural_shocks": ["Gust"],
                    "unknown": "never-ship",
                    "economic_shocks": [{"key": "never-ship"}],
                },
            }
        )
    )
    hub = EnvironmentSystem(config(), llm_fn=llm)
    remote = config("n1")
    remote.update(environment={"enabled": False}, external_environment={"enabled": False}, anomaly={})
    node = EnvironmentSystem(remote, llm_fn=Mock(side_effect=AssertionError("duplicate model call")))
    events = hub.start_day(1, agents=[{"id": 11}])
    assert events and events == node.start_day(1, agents=[{"id": 22}])
    assert llm.call_count == 1
    snapshot = snapshots["r7", 1, 1]
    assert "never-ship" not in json.dumps(snapshot)
    assert "test-hub" not in json.dumps(snapshot)
    assert node.get_day_context_text() == "Cloudy"
    assert node.export_runtime_state() == hub.export_runtime_state()
    hub.tick(1, "08:03")
    expected = hub.tick(1, "08:30")
    assert any(row["name"] == "Gust" and row["anomaly"] for row in expected)
    assert expected == node.tick(1, "08:30")
    node.tick(1, "09:15")
    assert node.tick(1, "08:30") == expected
    assert hub.get_context_text() == node.get_context_text()
    assert len(snapshots) == 1


def test_rule_mode_keeps_day_rng_separate_and_supports_coarse_periods(snapshots):
    hub, control = EnvironmentSystem(config()), EnvironmentSystem(config())
    node = EnvironmentSystem(config("n1"))
    for day in (1, 2, 3):
        expected = hub.start_day(day)
        assert expected == control.start_day(day) == node.start_day(day)
        assert hub.export_runtime_state() == control.export_runtime_state() == node.export_runtime_state()
        for minute in range(5):
            hub.tick(day, f"08:{minute:02}")
        assert hub.tick(day, "10:00") == control.tick(day, "10:00") == node.tick(day, "10:00")
    span = {"days": 30, "unit": "month", "label": "April"}
    assert hub.start_day(33, span=span) == node.start_day(33, span=span)
    assert ("r7", 33, 30) in snapshots
    assert not node.get_events()
    assert hub.export_runtime_state() == node.export_runtime_state()


def test_tick_event_ids_match_in_another_process(snapshots, tmp_path):
    hub = EnvironmentSystem(config())
    hub.start_day(1)
    script = """
import json, sys
from unittest.mock import patch
from gaworld.env.system import EnvironmentSystem
config, snapshot = json.load(sys.stdin)
with patch('gaworld.cluster.environment.DayChannel.exchange', return_value=snapshot):
    env = EnvironmentSystem(config)
    env.start_day(1)
    print(json.dumps(env.tick(1, "10:30")))
"""
    peer = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=tmp_path,
        text=True,
        env={**os.environ, "PYTHONHASHSEED": "117", "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        input=json.dumps([config("n1"), snapshots["r7", 1, 1]]),
        capture_output=True,
        check=True,
        timeout=20,
    )
    assert json.loads(peer.stdout) == hub.tick(1, "10:30")


@pytest.mark.parametrize("reply", [{"ready": False}, {"stale": True}, {"ready": True, "snapshot": {}}])
def test_zero_wait_or_stale_falls_back_without_generating_a_second_llm_day(monkeypatch, reply):
    post = Mock(return_value=response(reply))
    monkeypatch.setattr(environment.requests, "post", post)
    monkeypatch.setattr(environment.time, "sleep", Mock(side_effect=AssertionError("unexpected sleep")))
    channel_warning, local_warning = Mock(), Mock()
    monkeypatch.setattr(environment._LOG, "warning", channel_warning)
    monkeypatch.setattr("gaworld.env.system._LOG.warning", local_warning)
    llm = Mock()
    node = EnvironmentSystem(config("n1", timeout=10 if reply.get("stale") else 0), llm_fn=llm)
    node.start_day(1)
    assert node.tick(1, "08:00")
    assert channel_warning.called or local_warning.called
    assert post.call_count == 1 and not llm.called


def test_late_hub_and_connection_loss_are_bounded_and_recover_next_day(snapshots, monkeypatch):
    hub = EnvironmentSystem(config())
    hub.start_day(1)
    hub.start_day(3)
    later = snapshots["r7", 1, 1]
    post = Mock(
        side_effect=[
            response({"ready": False}),
            response({"ready": True, "snapshot": later}),
            requests.ConnectionError(),
            requests.Timeout(),
            response({"ready": True, "snapshot": snapshots["r7", 3, 1]}),
        ]
    )
    monkeypatch.setattr(environment.requests, "post", post)
    sleep = Mock()
    monkeypatch.setattr(environment.time, "sleep", sleep)
    warning = Mock()
    monkeypatch.setattr(environment._LOG, "warning", warning)
    node = EnvironmentSystem(config("n1", timeout=2))
    assert node.start_day(1) == later["day_events"]
    node.start_day(2)
    assert warning.call_count == 1 and sleep.call_count == 2
    assert node.start_day(3) == hub.get_day_events()
    assert node.export_runtime_state() == hub.export_runtime_state()


def test_no_exchange_for_single_machine_or_external_service(monkeypatch):
    monkeypatch.setattr(environment.requests, "post", Mock(side_effect=AssertionError("network")))
    for patch in (
        {"cluster": {}},
        {"cluster": {"enabled": True}},
        {"external_environment_service": {"enabled": True}},
    ):
        engine = EnvironmentSystem({**config(), **patch})
        engine.start_day(1)
        assert engine.tick(1, "12:00")
