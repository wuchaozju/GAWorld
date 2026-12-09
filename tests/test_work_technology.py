"""A paired rollout through the same kernel hooks the tick runner dispatches."""

import json

import pytest

from gaworld.kernel import build_kernel
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start
from gaworld.work.technology import WorkTechnologyPlugin


def run_day(root, rollout, *, enabled=True, industry="软件", adoption=1, coverage=1):
    cfg = {
        "enabled": enabled,
        "launch_day": rollout,
        "industry": industry,
        "workplace_coverage": coverage,
        "adoption_probability": adoption,
        "task_minutes": 60,
        "time_saving": 0.5,
    }
    sim = build_kernel({"work_technology": cfg, "random_seed": 42, "records": {"output_dir": str(root)}})
    sim.set_agents(
        [
            {
                "id": 1,
                "job": "工程师",
                "employment": "nan",
                "industry": "软件",
                "locations": {"workplace": "园区"},
            }
        ]
    )
    WorkTechnologyPlugin().setup(sim)
    boundary = DayBoundary.intra_day(2, ["09:00", "09:30", "10:00"])
    emit_day_start(sim.bus, boundary, agents=sim.agents)
    outcomes = []
    for time, activity in [("09:00", "工作"), ("09:30", "午休"), ("10:00", "工作")]:
        kw = {"day": 2, "time_str": time, "agent": sim.agents[0], "activity": activity}
        action = sim.bus.filter("action.selected", "撰写报告", **kw)
        outcomes.append(sim.bus.filter("action.outcome", "执行动作", action=action, step_minutes=30, **kw))
    emit_day_end(sim.bus, boundary, agents=sim.agents)
    sim.recorder.close()
    path = root / "technology.daily.jsonl"
    return json.loads(path.read_text()) if path.exists() else None, outcomes


def test_earlier_rollout_changes_completion_at_fixed_work_time(tmp_path):
    base, baseline_outcomes = run_day(tmp_path / "late", 3)
    early, early_outcomes = run_day(tmp_path / "early", 2)
    assert base["eligible"] == base["adopters"] == 0
    assert base["adoption_rate"] is None
    assert early["eligible"] == early["adopters"] == 1
    assert early["adoption_rate"] == 1
    assert (base["completed"], early["completed"]) == (1, 2)
    assert base["work_minutes"] == early["work_minutes"] == 60
    assert (base["completed_minutes"], early["completed_minutes"]) == (60, 60)
    assert "剩余" in baseline_outcomes[0] and "完成" in early_outcomes[0]
    assert baseline_outcomes[1] == early_outcomes[1] == "执行动作"


@pytest.mark.parametrize(
    "overrides,eligible", [({"adoption": 0}, 1), ({"coverage": 0}, 0), ({"industry": "制造"}, 0)]
)
def test_opening_tool_does_not_imply_using_it(tmp_path, overrides, eligible):
    day, _ = run_day(tmp_path, 1, **overrides)
    assert (day["eligible"], day["adopters"], day["completed"]) == (eligible, 0, 1)


def test_default_off(tmp_path):
    assert run_day(tmp_path, 1, enabled=False) == (None, ["执行动作"] * 3)


def test_daily_report_compares_matching_days_and_leaves_undefined_rates_blank(tmp_path):
    import csv

    from gaworld.parallel.runner import analyze_experiment, write_report

    spec = {"worlds": [{"id": "early"}, {"id": "late"}], "baseline_id": "late"}
    manifest = {"id": "test", "root": ".", "spec": spec, "worlds": {}}
    for arm, launch in [("early", 2), ("late", 3)]:
        run_day(tmp_path / arm / "records", launch)
        manifest["worlds"][arm] = {"dir": arm, "state_csv": f"{arm}/absent.csv"}
    report = analyze_experiment(str(tmp_path), manifest)
    early, late = report["technology_daily"]
    assert (early["mean_completed_minutes"], late["mean_completed_minutes"]) == (30, 60)
    assert early["mean_completed_minutes_delta"] == -30
    assert early["completed_delta"] == 1
    assert early["adoption_rate_delta"] is None
    write_report(str(tmp_path), manifest, report)
    with (tmp_path / "technology_daily.csv").open() as stream:
        assert list(csv.DictReader(stream))[1]["adoption_rate"] == ""


@pytest.mark.parametrize("patch", [{"adoption_probability": 1.2}, {"task_minutes": 0}, {"launch_day": 1.5}])
def test_reject_invalid_experimental_parameters(patch):
    from gaworld.parallel.spec import sanitize_world_config

    with pytest.raises(ValueError, match="work_technology"):
        sanitize_world_config({"work_technology": patch}, where="test")


def test_open_task_keeps_its_duration_across_rollout_and_coarse_days_are_unmeasured(tmp_path):
    sim = build_kernel(
        {
            "work_technology": {
                "enabled": True,
                "launch_day": 2,
                "task_minutes": 60,
                "time_saving": 0.7,
                "adoption_probability": 1,
            },
            "records": {"output_dir": str(tmp_path)},
        }
    )
    agent = {"id": 3, "job": "教师"}
    sim.set_agents([agent])
    WorkTechnologyPlugin().setup(sim)
    for day, slots in [(1, ["23:30"]), (2, ["08:00", "08:30"])]:
        boundary = DayBoundary.intra_day(day, slots)
        emit_day_start(sim.bus, boundary, agents=sim.agents)
        for time in slots:
            kw = {"agent": agent, "day": day, "activity": "备课", "time_str": time}
            action = sim.bus.filter("action.selected", f"写第{day}课教案", **kw)
            sim.bus.filter("action.outcome", "", **kw, step_minutes=30, action=action)
        emit_day_end(sim.bus, boundary, agents=sim.agents)
    emit_day_end(
        sim.bus, DayBoundary.coarse_chunk(chunk_end=3, chunk_days=1, period_end=True), agents=sim.agents
    )
    sim.recorder.close()
    tasks = [json.loads(line) for line in (tmp_path / "technology.tasks.jsonl").read_text().splitlines()]
    assert [(r["start_day"], r["required_minutes"], r["remaining"]) for r in tasks] == [
        (1, 60, 30),
        (1, 60, 0),
        (2, 18, 0),
    ]
    assert tasks[1]["action"] == "写第1课教案"
    last = json.loads((tmp_path / "technology.daily.jsonl").read_text().splitlines()[-1])
    assert last["observed"] is False and "completed" not in last
