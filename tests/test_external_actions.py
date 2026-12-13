"""The panel's on-demand checks and money queue, with no live services or worlds."""

import urllib.error
from unittest.mock import MagicMock, call, patch

import pytest

from gaworld.apps import external_systems_api as api

QUEUE = "/api/external-systems/interventions"


@pytest.mark.parametrize(
    "base_url",
    [
        "",
        "http://",
        "httpx://invalid.example",
        "https://bad host",
        "http://host:abc",
        "http://host:65536",
        "http://[broken",
        "https://host?query",
    ],
)
def test_invalid_and_disabled_targets_are_not_dialled(base_url):
    config = {
        "external_environment_service": {"enabled": True, "base_url": base_url},
        "distributed": {"enabled": False, "relay": {"base_url": "https://relay.example"}},
    }
    with patch.object(api, "_effective_config", return_value=config), patch("urllib.request.urlopen") as get:
        response = api.service_health()
    get.assert_not_called()
    assert [entry["status"] for entry in response["targets"]] == ["invalid", "disabled"]
    assert all("latency_ms" not in entry for entry in response["targets"])


@pytest.mark.parametrize("code", [404, 503])
def test_health_http_errors_differ_from_connection_errors(code):
    config = {
        "external_environment_service": {"enabled": True, "base_url": "https://env.example/", "timeout": 600},
        "distributed": {"enabled": True, "relay": {"base_url": "http://[::1]:8877", "timeout": "NaN"}},
    }
    url = "https://env.example/health"
    errors = [urllib.error.HTTPError(url, code, "HTTP failure", {}, None), urllib.error.URLError("timeout")]
    with (
        patch.object(api, "_effective_config", return_value=config),
        patch("urllib.request.urlopen", side_effect=errors) as get,
    ):
        response, status = api.handle_get("/api/external-systems/health")
    assert status == 200 and response["checked_at"]
    assert get.call_args_list == [call(url, timeout=10), call("http://[::1]:8877/health", timeout=3)]
    env, relay = response["targets"]
    assert env["status"] == "error" and env["detail"] == f"HTTP {code}"
    assert relay["status"] == "down" and "timeout" in relay["detail"]
    assert env["latency_ms"] >= 0 and relay["latency_ms"] >= 0


def test_health_preserves_target_identity_on_success():
    config = {"external_environment_service": {"enabled": True, "base_url": "https://env.example/v1/"}}
    with patch.object(api, "_effective_config", return_value=config), patch("urllib.request.urlopen") as get:
        get.return_value.__enter__.return_value = MagicMock(status=204)
        record = api.service_health()["targets"][0]
    get.assert_called_once_with("https://env.example/v1/health", timeout=6)
    assert record["id"] == "external_environment_service" and record["enabled"]
    assert record["url"] == "https://env.example/v1/health"
    assert record["status"] == "ok" and record["detail"] == "HTTP 204"


@pytest.fixture
def queue_path(tmp_path, monkeypatch):
    path = tmp_path / "interventions.json"
    monkeypatch.setattr(api, "_intervention_path", lambda: str(path))
    return path


@pytest.mark.parametrize("day", [0, -1, False, True, 1.5, "7.2", "yesterday", float("inf"), 10**400])
def test_invalid_schedule_cannot_be_queued(day, queue_path):
    body, status = api.handle_post(QUEUE, {"day": day, "sector_delta": {"bank": 1}})
    assert status == 400 and "day" in body["error"]
    assert not queue_path.exists()


@pytest.mark.parametrize(
    "invalid",
    [
        {"macro": {"inflation_rate": float("nan")}},
        {"macro": {"unemployment_rate": "Infinity"}},
        {"macro": {"industry_conditions": {"trade": "invalid"}}},
        {"macro": {"phase_duration": 2.7}},
        {"macro": {"phase_day_counter": True}},
        {"macro": {"phase": ["peak"]}},
        {"sector_delta": {"firms": "NaN"}},
        {"sector_delta": {"bank": "not a number"}},
        {"sector_delta": {"government": "-Infinity"}},
        {"sector_delta": {"bank": True}},
        {"sector_delta": {"bank": 10**400}},
        {"sector_delta": {"bank": 1e308, "government": 1e308}},
        {"sector_delta": {"unknown": 120}},
        {"sector_delta": [3]},
    ],
)
def test_bad_values_reject_the_entire_intervention(invalid, queue_path):
    payload = {"sector_delta": {"firms": 10}, "macro": {"phase": "peak"}, **invalid}
    body, status = api.handle_post(QUEUE, payload)
    assert status == 400 and body["error"]
    assert not queue_path.exists()


def test_valid_numbers_and_cancel_only_the_selected_entry(queue_path):
    one = api.queue_intervention(
        {
            "day": "12",
            "macro": {"phase_day_counter": 0, "inflation_rate": "0.08"},
            "sector_delta": {"firms": "-9.25", "government": 10.236, "bank": ""},
        }
    )["queued"]
    assert one["day"] == 12 and one["macro"] == {"phase_day_counter": 0, "inflation_rate": 0.08}
    assert one["sector_delta"] == {"firms": -9.25, "government": 10.24}
    two = api.queue_intervention({"day": "", "sector_delta": {"bank": 20}})["queued"]
    assert two["day"] is None
    before = queue_path.read_bytes()
    for bad in ("false", "true", 1, False):
        _, status = api.handle_post(QUEUE + "/cancel", {"all": bad})
        assert status == 400
        assert queue_path.read_bytes() == before
    cancelled = api.cancel_intervention({"id": one["id"]})
    assert cancelled["removed"] == 1 and cancelled["interventions"]["pending"] == [two]
    assert api.cancel_intervention({"id": one["id"]})["removed"] == 0
    assert api.cancel_intervention({"all": True})["removed"] == 1


def test_missing_intervention_queue_does_not_create_run_files(tmp_path, monkeypatch):
    from gaworld.economy import finance

    directory = tmp_path / "new-world" / "economy"
    cfg = {"output_dir": str(directory)}
    monkeypatch.setattr(api, "_intervention_path", lambda: finance.intervention_path(cfg))
    assert finance._consume_interventions({}, {}, cfg, day=1) == []
    assert api.cancel_intervention({"all": True})["removed"] == 0
    assert not directory.exists()
    entry = api.queue_intervention({"sector_delta": {"bank": 1}})["queued"]
    assert api.interventions()["pending"] == [entry]


def test_simultaneous_enqueue_cancel_and_two_consumers_preserve_every_change(queue_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from gaworld.economy import finance

    cfg = {"output_dir": str(queue_path.parent)}
    due = api.queue_intervention({"day": 1, "sector_delta": {"bank": 5}})["queued"]
    future = api.queue_intervention({"day": 3, "sector_delta": {"bank": 7}})["queued"]
    start = Barrier(4, timeout=10)

    def consume():
        runtime = {"sectors": {"bank": 0}}
        start.wait()
        applied = finance._consume_interventions({}, runtime, cfg, day=1)
        return [item["id"] for item in applied], runtime["sectors"]["bank"]

    def cancel():
        start.wait()
        return api.cancel_intervention({"id": future["id"]})["removed"]

    def enqueue():
        start.wait()
        return api.queue_intervention({"day": 2, "sector_delta": {"bank": 9}})["queued"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        consumers = [pool.submit(consume) for _ in range(2)]
        cancelled, added = pool.submit(cancel), pool.submit(enqueue)
    assert cancelled.result() == 1
    assert sorted(task.result() for task in consumers) == [([], 0), ([due["id"]], 5)]
    queue = api.interventions()
    assert queue["pending"] == [added.result()]
    assert [item["id"] for item in queue["applied"]] == [due["id"]]
