"""Check the dashboard write boundary against a real, isolated event queue."""

import pytest

from gaworld.apps import dashboard_server as ds
from gaworld.events import candidates, life
from gaworld.population.lifecycle_report import write_snapshot


@pytest.fixture
def queue(tmp_path, monkeypatch):
    csv = tmp_path / "residents.csv"
    csv.write_text("id,name\n4,张青\n8,陈思\n", encoding="utf-8")
    config = {"city": "lake", "life_events": {"event_dir": str(tmp_path)}}
    monkeypatch.setattr(ds.paths, "effective_config", lambda: config)
    monkeypatch.setattr(ds.paths, "state_csv_path", lambda: str(csv))
    monkeypatch.setattr(ds, "_current_trace_frame", dict)
    return config


def test_scheduled_candidate_keeps_resident_edits_and_catalogue_effects(queue):
    candidate = candidates.candidate_by_key("job_change")
    event = ds._add_life_event(
        {
            "candidate_key": "job_change",
            "agent_id": 4,
            "resident_scope": ds.resident_scope(),
            "title": "转行",
            "description": "今天去新公司报到",
            "new_job": "会计",
            "severity": 0,
            "day": "3",
            "time": "8:30",
            "state_effects": {"emotion": -0.35},
            "impact_tags": ["override"],
        }
    )["event"]
    assert event["agent_ids"] == [4]
    assert event["title"] == "转行"
    assert event["description"] == "今天去新公司报到"
    assert event["new_job"] == "会计"
    assert event["severity"] == 0
    assert event["state_effects"] == candidate["state_effects"]
    assert event["impact_tags"] == candidate["impact_tags"]
    assert event["schedule_mode"] == "scheduled"
    assert life.drain_due_life_events(3, "08:29", queue) == []
    due = life.drain_due_life_events(3, "08:30", queue)
    assert [e["id"] for e in life.life_events_for_agent(due, 4)] == [event["id"]]
    assert life.life_events_for_agent(due, 8) == []


@pytest.mark.parametrize(
    ("targets", "ids"),
    [
        ({"agent_ids": [8, 4, 8]}, [8, 4]),
        ({"agent_ids": "4， 8,4"}, [4, 8]),
        ({"agent_ids": "4 8"}, [4, 8]),
        ({"agent_ids": []}, []),
        ({"agent_ids": ""}, []),
        ({}, []),
    ],
)
def test_template_target_compatibility(queue, targets, ids):
    assert ds._add_life_event({"template_key": "illness", **targets})["event"]["agent_ids"] == ids


def test_current_world_register_can_add_and_retire_targets(queue, tmp_path):
    queue["resident_lifecycle"] = {"enabled": True}
    queue["records"] = {"output_dir": str(tmp_path)}
    write_snapshot(
        tmp_path,
        3,
        [
            {"id": 4, "resident_lifecycle": {"death_day": 1}},
            {"id": 8, "resident_lifecycle": {"removed_day": 2}},
            {"id": 9, "resident_lifecycle": {"birth_day": 2}},
        ],
    )
    for agent_id in (4, 8):
        with pytest.raises(ValueError):
            ds._add_life_event({"agent_id": agent_id, "template_key": "illness"})
    assert ds._add_life_event({"agent_id": 9, "template_key": "illness"})["event"]["agent_ids"] == [9]


@pytest.mark.parametrize(
    "fields",
    [
        {"agent_ids": "abc"},
        {"agent_ids": "#4"},
        {"agent_ids": ","},
        {"agent_ids": "4,x"},
        {"agent_ids": [4, -1]},
        {"agent_ids": [4, 999]},
        {"agent_ids": [4, None]},
        {"agent_id": 0},
        {"agent_id": 4.1},
        {"agent_id": True},
        {"agent_id": 4, "agent_ids": []},
        {"candidate_key": "illness"},
        {"candidate_key": "illness", "agent_ids": []},
        {"candidate_key": "illness", "agent_ids": [4, 8]},
        {"resident_scope": {"city": "other", "world": ""}},
        {"resident_scope": {"city": "lake", "world": "other"}},
        {"schedule_mode": "unknown"},
        {"schedule_mode": "scheduled"},
        {"day": 0},
        {"day": -2},
        {"day": 1.9},
        {"day": "wrong", "time": "12:00"},
        {"day": 2, "time": "24:00"},
        {"day": 2, "time": "12:60"},
        {"day": 2, "time": "12:1"},
        {"time": "08:00"},
        {"severity": "nan"},
        {"severity": -0.1},
        {"severity": 1.5},
    ],
)
def test_invalid_fields_never_broaden_or_advance_a_delivery(queue, fields):
    with pytest.raises(ValueError):
        ds._add_life_event(fields)
    assert life.list_life_events(queue) == []


def test_requested_time_can_use_a_real_frame_day(queue, monkeypatch):
    monkeypatch.setattr(ds, "_current_trace_frame", lambda: {"day": 5, "time": "12:00"})
    event = ds._add_life_event(
        {"candidate_key": "illness", "agent_ids": "4", "schedule_mode": "scheduled", "time": "13:45"}
    )["event"]
    assert (event["day"], event["time"]) == (5, "13:45")
    assert life.drain_due_life_events(5, "13:44", queue) == []
    with pytest.raises(ValueError):
        ds._add_life_event({"schedule_mode": "scheduled", "day": "oops", "time": "13:45"})


def test_queue_exposes_simulation_severity_setting(queue):
    assert ds._life_events_payload()["severity_state_amplify"] == 0.8
    queue["life_events"]["severity_state_amplify"] = 0.0
    assert ds._life_events_payload()["severity_state_amplify"] == 0.0


def test_skipped_and_cancelled_events_do_not_hide_candidates(queue, monkeypatch):
    events = [
        {"status": status, "template_key": "illness", "agent_ids": [4], "day": 1}
        for status in ("cancelled", "duplicate")
    ]
    monkeypatch.setattr(ds, "list_life_events", lambda *_args, **_kwargs: events)
    assert ds._life_event_history(4) == []


def test_recommendations_use_current_job_and_only_this_residents_latest_state(tmp_path, monkeypatch):
    config = {
        "memory_dir": str(tmp_path),
        "visualization": {"output_dir": str(tmp_path)},
        "life_events": {"event_dir": str(tmp_path)},
    }
    monkeypatch.setattr(ds.paths, "effective_config", lambda: config)
    monkeypatch.setattr(ds, "_agent_family_record", lambda _: None)
    seed = {
        "id": 4,
        "name": "张青",
        "age": 32,
        "hukou": "本地",
        "job": "软件工程师",
        "state": {"stress": 0.5, "emotion": 0.6},
    }
    monkeypatch.setattr(ds.residents, "agent_state", lambda _: seed)
    monkeypatch.setattr(ds, "_trace_payload", lambda: pytest.fail("the shortlist must not load the replay"))
    ds.paths.atomic_write_json(ds.paths.memory_file(4, "_economy"), {"job": "待业中"})
    frame = {
        "day": 6,
        "agents": [
            {"agent_id": 8, "state": {"stress": 0.1}},
            {"agent_id": 4, "state": {"stress": 0.9}},
        ],
    }
    ds.paths.atomic_write_json(str(tmp_path / "latest_frame.json"), {"frame": frame})
    context = ds._life_event_candidate_context(4)
    assert context["day"] == 6
    assert context["state"] == {"stress": 0.9, "emotion": 0.6}
    assert seed["state"]["stress"] == 0.5
    assert candidates.candidate_applies("reemployment", context)
    assert not candidates.candidate_applies("unemployment", context)
    ds.paths.atomic_write_json(ds.paths.memory_file(4, "_economy"), {"job": "自雇经营小店"})
    owner = ds._life_event_candidate_context(4)
    assert not candidates.candidate_applies("entrepreneurship", owner)
    assert candidates.candidate_applies("business_failure", owner)
    ds.paths.atomic_write_json(ds.paths.memory_file(4, "_economy"), {})
    assert ds._life_event_candidate_context(4)["job"] == seed["job"]


@pytest.mark.parametrize("change", [{"job": "待业中"}, {"has_partner": True}, {"bereavable": False}])
def test_recommendation_signature_tracks_changes_to_eligibility(change):
    assert candidates.context_signature(change) != candidates.context_signature({})
