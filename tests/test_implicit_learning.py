import json
import random

import pytest

from gaworld.kernel import build_kernel
from gaworld.plugins import builtin_plugins
from gaworld.sim import _stages

MEETING = "部门例会"
LUNCH = "午餐闲聊"
OPTIONS = ["主动发言", "先听别人说", "稍后私下交流"]


def kernel(folder, **cfg):
    sim = build_kernel(
        {"implicit_learning": cfg, "records": {"output_dir": str(folder)}, "random_seed": 42},
        load_entry_points=False,
    )
    plugins = {plugin.id: plugin for plugin in builtin_plugins()}
    assert "implicit_learning" in plugins
    plugins["implicit_learning"].setup(sim)
    return sim


def step(sim, agent, activity=MEETING, day=1):
    scope = _stages.StepScope(
        actions={agent["id"]: {activity: OPTIONS}},
        hook_bus=sim.bus,
        day=day,
        time_str="10:00",
        step_minutes=30,
    )
    row = {"scheduled_activity": activity}
    _stages.builtin_stages(scope)["select_action"](agent, row, sim)
    return row


@pytest.fixture
def agent(monkeypatch):
    from gaworld.memory import store
    from gaworld.sim import _action

    monkeypatch.setattr(store, "VECTOR_DB_PATH", "")
    monkeypatch.setitem(_action.CONFIG, "stateful", False)
    return {"id": 6, "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5}}


def test_only_executed_public_speech_teaches_and_resume_is_idempotent(tmp_path, agent):
    sim = kernel(tmp_path, enabled=True, interruption_probability=1)
    override = [OPTIONS[1]]
    sim.bus.on("action.selected", lambda action, ctx: override[0])
    assert step(sim, agent)["_act"] == OPTIONS[1]
    assert "implicit_learning" not in agent.get("ext", {})
    override[0] = OPTIONS[0]
    first = step(sim, agent, day=2)
    assert "打断" in first["_outcome"]
    state = agent["ext"]["implicit_learning"].copy()
    assert state["association"] < 0
    restored = json.loads(json.dumps(agent))
    sim.recorder.close()
    sim = kernel(tmp_path, enabled=True, interruption_probability=1)
    sim.bus.on("action.selected", lambda action, ctx: OPTIONS[0])
    assert step(sim, restored, day=2)["_outcome"] == first["_outcome"]
    step(sim, restored, day=1)
    step(sim, restored, LUNCH, day=3)
    assert restored["ext"]["implicit_learning"] == state
    sim.recorder.close()
    assert len((tmp_path / "implicit_learning.feedback.jsonl").read_text().splitlines()) == 1


def test_feedback_reversal_and_frozen_ablation(tmp_path, agent):
    interrupted = kernel(tmp_path / "a", enabled=True, interruption_probability=1)
    heard = kernel(tmp_path / "b", enabled=True, interruption_probability=0)
    off = kernel(tmp_path / "off", enabled=True, apply_bias=False)
    for sim in (interrupted, heard):
        sim.bus.on("action.selected", lambda action, ctx: OPTIONS[0])
    for day in range(1, 5):
        step(interrupted, agent, day=day)
    frozen = json.dumps(agent)

    def scores(sim, activity):
        random.seed(17)
        return step(sim, json.loads(frozen), activity, day=5)["_action_meta"]["scores"]

    meeting = scores(interrupted, MEETING)
    assert meeting[OPTIONS[0]]["components"]["implicit_association"] < 0
    assert meeting[OPTIONS[1]]["components"]["implicit_association"] > 0
    assert "implicit_association" not in scores(off, MEETING)[OPTIONS[0]]["components"]
    assert scores(interrupted, LUNCH) == scores(off, LUNCH)
    for day in range(5, 9):
        step(heard, agent, day=day)
    assert agent["ext"]["implicit_learning"]["association"] > 0
    for sim in (interrupted, heard, off):
        sim.recorder.close()


def test_default_off_leaves_candidates_state_and_outcome_alone(tmp_path, agent):
    sim = kernel(tmp_path)
    assert sim.bus.collect("action.candidates", agent=agent, activity=MEETING) == []
    row = step(sim, agent)
    assert row["_outcome"] == f"在【{MEETING}】中执行了【{row['_act']}】"
    assert "implicit_learning" not in agent.get("ext", {})
    assert not list(tmp_path.glob("*.jsonl"))


def test_paired_experiment_command(tmp_path):
    import subprocess
    import sys

    result = tmp_path / "study"
    command = [
        sys.executable,
        "-m",
        "gaworld.sim.meeting_experiment",
        "--output",
        str(result),
        "--seeds",
        "3",
    ]
    subprocess.run(command, check=True, capture_output=True)
    report = json.loads((result / "summary.json").read_text())
    assert report["passed"]
    assert report["scenarios"]["meeting"]["interrupted_count"] < report["scenarios"]["meeting"]["heard_count"]
    for scenario in ("lunch", "ablation"):
        assert report["scenarios"][scenario]["action_mismatches"] == 0
    assert len((result / "decisions.jsonl").read_text().splitlines()) == report["residents"] * 3 * 3
    assert subprocess.run(command, capture_output=True).returncode != 0


def test_meeting_adds_options_and_preserves_other_actions(tmp_path, agent):
    sim = kernel(tmp_path, enabled=True, interruption_probability=0)
    assert sim.bus.collect("action.candidates", agent=agent, activity=MEETING) == OPTIONS
    assert sim.bus.collect("action.candidates", agent=agent, activity="准备部门例会材料") == []
    sim.bus.on("action.selected", lambda _value, _hook: OPTIONS[0])
    step(sim, agent)
    prior = {"完成紧急任务": {"obligation": 1.0}}
    scores = sim.bus.filter("action.score_components", prior, agent=agent, activity=MEETING)
    assert scores["完成紧急任务"] == {"obligation": 1.0}
    assert 0 < scores[OPTIONS[0]]["implicit_association"] < 1
    sim.recorder.close()


@pytest.mark.parametrize("value", [-0.1, 1.1, float("nan"), "0", True])
def test_invalid_feedback_probability_rejected_before_run(value):
    from gaworld.plugins import validate_runtime_config

    with pytest.raises(ValueError, match="interruption_probability"):
        validate_runtime_config({"implicit_learning": {"enabled": True, "interruption_probability": value}})


def test_social_cues_transfer_without_target_experience(tmp_path, agent):
    sim = kernel(tmp_path, enabled=True, version=2, interruption_probability=1)
    sim.bus.on("action.selected", lambda _action, _hook: OPTIONS[0])
    step(sim, agent)

    def offset(activity):
        result = sim.bus.filter("action.score_components", {}, agent=agent, activity=activity)
        return result.get(OPTIONS[0], {}).get("implicit_association", 0)

    original = offset(MEETING)
    assert original < 0
    assert offset("项目复盘会") == pytest.approx(original * 2 / 3)
    assert offset("社区自由讨论") == pytest.approx(original / 3)
    assert offset(LUNCH) == 0
    assert sim.bus.collect("action.candidates", agent=agent, activity=LUNCH) == OPTIONS
    assert sim.bus.collect("action.candidates", agent=agent, activity="准备社区自由讨论材料") == []
    sim.recorder.close()


def test_v2_resumed_v1_state_and_feedback_only_updates_observed_cues(tmp_path, agent):
    legacy = kernel(tmp_path / "legacy", enabled=True, interruption_probability=1)
    legacy.bus.on("action.selected", lambda _action, _hook: OPTIONS[0])
    step(legacy, agent)
    legacy.recorder.close()
    initial = json.dumps(agent)
    sim = kernel(tmp_path / "social", enabled=True, version=2, interruption_probability=0)
    sim.bus.on("action.selected", lambda _action, _hook: OPTIONS[0])
    result = sim.bus.filter("action.score_components", {}, agent=agent, activity="项目复盘会")
    assert OPTIONS[0] in result
    assert json.dumps(agent) == initial
    first = step(sim, agent, "项目复盘会", day=2)
    frozen = json.dumps(agent)
    assert "回应" in first["_outcome"] and "主持人" not in first["_outcome"]
    assert step(sim, agent, "项目复盘会", day=2)["_outcome"] == first["_outcome"]
    assert "回应" not in step(sim, agent, LUNCH, day=2)["_outcome"]
    assert json.dumps(agent) == frozen
    weights = agent["ext"]["implicit_learning"]["cue_values"]
    assert weights["moderated"] == -0.25
    assert weights["workplace"] > -0.25
    sim.recorder.close()


def test_unknown_learning_version_fails_preflight():
    from gaworld.plugins import validate_runtime_config

    with pytest.raises(ValueError, match="version"):
        validate_runtime_config({"implicit_learning": {"enabled": True, "version": 3}})


def test_social_experiment_has_paired_transfer_and_recovery_controls(tmp_path):
    import subprocess
    import sys

    folder = tmp_path / "v2"
    command = [
        sys.executable,
        "-m",
        "gaworld.sim.meeting_experiment",
        "--protocol",
        "social-v2",
        "--seeds",
        "4",
        "--output",
        str(folder),
    ]
    subprocess.run(command, check=True, capture_output=True)
    report = json.loads((folder / "summary.json").read_text())
    assert report["passed"] and all(report["checks"].values())
    near = report["transfer"]["review"]
    assert near["effect"] < 0 and near["pairs"] == 4 * report["residents"]
    assert report["transfer_vs_neutral"]["review"]["interrupted"]["effect"] < 0
    assert report["transfer"]["lunch"]["action_mismatches"] == 0
    final = report["recovery"]["4"]["meeting"]
    assert final["heard_vs_wait"]["effect"] > 0
    assert final["heard_vs_continued"]["effect"] > 0
    assert final["heard_vs_wait"]["started_speaking"] > 0
    assert (folder / "decisions.jsonl").stat().st_size > 0
