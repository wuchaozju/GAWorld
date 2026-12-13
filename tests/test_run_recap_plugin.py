"""Exercise the run recap against real kernel/day contracts with no city or model I/O."""

import json
from copy import deepcopy

import pytest

from gaworld.kernel import build_kernel
from gaworld.plugins import builtin_plugins, run_recap
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start


def _setup(tmp_path):
    ctx = build_kernel(
        {"extensions": {"strict": True}, "records": {"output_dir": str(tmp_path / "records")}},
        load_entry_points=False,
    )
    plugin = next(plugin for plugin in builtin_plugins() if plugin.id == "run_recap")
    plugin.setup(ctx)
    return ctx.bus


@pytest.fixture
def run(tmp_path, monkeypatch):
    path = tmp_path / "world" / "recap.json"
    monkeypatch.setenv("GAWORLD_RECAP_PATH", str(path))
    return _setup(tmp_path), path


def test_no_hooks_without_dashboard_target(tmp_path, monkeypatch):
    monkeypatch.delenv("GAWORLD_RECAP_PATH", raising=False)
    assert not _setup(tmp_path)._handlers


def test_tick_recap_only_uses_applied_events_and_matched_residents(run):
    bus, path = run
    bus.emit("agents.built", agents=[{"id": 1, "state": {"stress": 0.0}}])
    agents = [
        {"id": 7, "name": "甲", "state": {"emotion": 0.2, "stress": 0.1, "energy": 0.8}},
        {"id": 9, "name": "乙", "state": {"emotion": 0.8, "stress": 0.3}},
        {"id": 12, "name": "丙", "state": {"emotion": 0.0}},
    ]
    rain = {"id": "storm", "name": "暴雨", "description": "公交改道", "severity": 0.93}
    move = {"id": "move", "title": "搬迁", "description": "家庭搬到新居", "agent_ids": [7, 9, 12]}
    original = deepcopy((agents, rain, move))
    bus.emit("on_simulation_start", agents=agents, day=88)
    day = DayBoundary.intra_day(88, ["08:00", "09:00"])
    emit_day_start(bus, day, agents=agents, env_events=[rain])
    for agent in [agents[0], agents[1], agents[0]]:
        bus.emit("on_time_tick", day=88, env_events=[rain, {"type": "life_event", "name": "搬迁"}])
        bus.emit("life.event.applied", day=88, agent=agent, life_event=move)
        bus.emit("on_agent_post_step", agent=agent, step={"activity": "搬家", "scheduled_activity": "休假"})
    assert (agents, rain, move) == original
    agents[0]["state"].update(emotion=0.6, energy=0.6, stress=0.5)
    agents[1]["state"].update(stress=float("nan"), energy=0.9)
    agents.pop()
    emit_day_end(bus, day, agents=agents)
    partial = json.loads(path.read_text(encoding="utf-8"))
    assert not partial["complete"] and partial["days"] == 1
    assert not path.with_suffix(".json.tmp").exists()
    assert partial["activities"] == [{"name": "搬家", "count": 3}]
    assert partial["changes"] == [
        {"key": "emotion", "before": 0.5, "after": 0.7},
        {"key": "stress", "before": 0.1, "after": 0.5},
        {"key": "energy", "before": 0.8, "after": 0.6},
    ]
    assert partial["events_total"] == 2
    assert partial["environment_count"] == partial["life_count"] == 1
    assert partial["events"][1] == {
        "day": 88,
        "kind": "life",
        "title": "搬迁",
        "detail": "家庭搬到新居",
        "people": ["甲", "乙"],
        "affected": 2,
    }
    next_day = DayBoundary.intra_day(89)
    agents.append({"id": 45, "state": {"emotion": 0.2}})
    emit_day_start(bus, next_day, agents=agents)
    emit_day_end(bus, next_day, agents=agents)
    bus.emit("on_simulation_end", agents=agents)
    result = json.loads(path.read_text(encoding="utf-8"))
    assert result == dict(
        partial, complete=True, days=2, first_day=88, last_day=89, residents=4, coarse=False
    )


def test_coarse_partial_and_final_snapshots_respect_chunk_spans(run, monkeypatch):
    bus, path = run
    monkeypatch.setattr(run_recap, "monotonic", lambda: 10)
    person = {"id": 4, "name": "乙"}
    bus.emit("agents.built", agents=[person])
    for end in (395, 425, 455):
        boundary = DayBoundary.coarse_chunk(chunk_end=end, chunk_days=30, period_end=end != 395)
        emit_day_start(
            bus,
            boundary.opening(),
            agents=[person],
            env_events=[{"id": "rent", "name": "租金上涨"}, {"description": "降雨"}],
        )
        if end == 395:
            bus.emit("life.event.applied", day=425, agent=person, life_event={"title": "转行"})
        emit_day_end(bus, boundary, agents=[person])
        if end == 395:
            assert not path.exists()
        else:
            # Adjacent fast-forward intervals do not rewrite the file immediately.
            assert json.loads(path.read_text())["last_day"] == 425
    bus.emit("on_simulation_end", agents=[person])
    result = json.loads(path.read_text())
    assert (result["first_day"], result["last_day"], result["days"]) == (366, 455, 90)
    assert result["coarse"] and result["complete"]
    assert result["activities"] == result["changes"] == []
    assert result["events_total"] == 4
    assert [event["title"] for event in result["events"]] == ["租金上涨", "降雨", "转行", "降雨"]


def test_highlights_are_bounded_ranked_and_ordered(run):
    bus, path = run
    for aid in range(12):
        bus.emit(
            "life.event.applied",
            day=1,
            agent={"id": aid, "name": "甲" * 500},
            life_event={"id": "a", "title": "家庭团聚"},
        )
    for i in range(1, 11):
        event = {"name": str(i), "description": "天气" * 1000, "severity": i / 10}
        bus.emit("on_time_tick", day=i, env_events=[event, event])
        bus.emit("on_agent_post_step", step={"activity": str(i) + "行走" * 200})
    bus.emit("on_simulation_end")
    result = json.loads(path.read_text())
    assert result["events_total"] == 11
    assert [e["title"] for e in result["events"]] == ["家庭团聚", "6", "7", "8", "9", "10"]
    assert result["events"][0]["affected"] == 12
    assert len(result["events"][0]["people"]) == 3
    assert len(result["activities"]) == 3
    assert path.stat().st_size < 8192


def test_no_stale_data_even_if_path_already_exists(run):
    bus, path = run
    path.parent.mkdir()
    path.write_text('{"residents": 500, "events": [{"title": "previous world"}]}')
    bus.emit("agents.built", agents=[])
    bus.emit("on_time_tick", day=1, env_events=[None, {}, {"id": "missing"}])
    bus.emit("on_simulation_end", agents=[])
    result = json.loads(path.read_text())
    assert result["complete"]
    assert result["events"] == result["activities"] == result["changes"] == []
    assert result["residents"] == result["days"] == result["first_day"] == result["last_day"] == 0


def test_write_failure_does_not_fail_simulation(run, monkeypatch):
    bus, _ = run

    def failed(*args):
        raise OSError("unavailable")

    monkeypatch.setattr(run_recap, "atomic_write_json", failed)
    assert bus.emit("on_simulation_end", agents=[]) == []
