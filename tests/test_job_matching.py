"""The job board uses local evidence and an explicit, attributed resident decision."""

import json
from unittest.mock import Mock

import pytest

from gaworld.apps import job_candidates
from gaworld.work import job_matching
from gaworld.worlds import paths

JOB = {
    "title": "写一份交通流量小结",
    "brief": "分析通勤高峰，逐日列出变化",
    "skills": ["数据处理", "Python"],
    "criteria": "保留原始数字",
    "format": "markdown",
    "reward": 280,
}


def _person(number, **kwargs):
    return {
        "agent_id": number,
        "name": f"居民{number}",
        "job": "门店店长",
        "skills": [],
        "interests": [],
        "state": {"stress": 0.7},
        **kwargs,
    }


def test_best_skill_can_decline_and_interested_resident_can_take_the_job():
    roster = [
        _person(1, job="交通调度员"),
        _person(2, interests=["python"]),
        _person(3, skills=["数据分析"], daily_life="周末有课"),
    ]
    model = Mock(
        side_effect=['{"accept":false,"reason":"我周末要上课"}', '{"accept":true,"reason":"我有兴趣"}']
    )
    winner, decisions = job_matching.choose({**JOB, "owner": "hidden"}, roster, model)
    assert [call.args[1] for call in model.call_args_list] == [3, 2]
    context = json.loads(model.call_args_list[0].args[0].split("\n", 1)[1])
    assert context["委托"] == JOB
    assert context["本人"]["state"] == {"stress": 0.7}
    assert context["本人"]["daily_life"] == "周末有课"
    assert winner["agent_id"] == 2
    assert winner["skills"] == []
    assert winner["reason"] == "我有兴趣"
    assert [d["accepted"] for d in decisions] == [False, True]
    assert decisions[0]["matched_skills"] == ["数据分析"]
    assert decisions[1]["matched_interests"] == ["python"]
    assert not any("state" in d or "daily_life" in d for d in decisions)


def test_no_forced_assignment_or_population_wide_model_calls():
    model = Mock(return_value='{"accept":false,"reason":"时间不够"}')
    assert job_matching.choose(JOB, [], model) == (None, [])
    model.assert_not_called()
    winner, decisions = job_matching.choose(JOB, (_person(i) for i in range(1, 501)), model)
    assert winner is None
    assert len(decisions) == model.call_count == 3
    assert all(not d["accepted"] for d in decisions)


def test_retry_finishes_round_before_inviting_the_same_resident_again():
    roster = [_person(i) for i in range(1, 6)]
    model = Mock(return_value='{"accept":false,"reason":"不擅长"}')
    _, initial = job_matching.choose(JOB, roster, model)
    _, complete = job_matching.choose({**JOB, "decisions": initial}, roster, model)
    assert len(initial) == 3
    assert {d["agent_id"] for d in complete} == set(range(1, 6))
    assert model.call_count == len(complete) == 5
    model.return_value = '{"accept":true,"reason":"这周有空"}'
    winner, restarted = job_matching.choose({**JOB, "decisions": complete}, roster, model)
    assert winner["accepted"]
    assert len(restarted) == 1


def test_only_explicit_refusals_are_checkpointed_and_survive_a_later_failure():
    roster = [_person(i) for i in range(1, 4)]
    declined = '{"accept":false,"reason":"没时间"}'
    model = Mock(side_effect=[declined, declined, RuntimeError("offline"), '{"accept":true,"reason":"有空"}'])
    saved = []
    with pytest.raises(RuntimeError, match="offline"):
        job_matching.choose(JOB, roster, model, on_decision=saved.append)
    assert [[d["agent_id"] for d in snapshot] for snapshot in saved] == [[1], [1, 2]]
    winner, decisions = job_matching.choose(
        {**JOB, "decisions": saved[-1]}, roster, model, on_decision=saved.append
    )
    assert winner["agent_id"] == 3
    assert [d["accepted"] for d in decisions] == [False, False, True]
    assert len(saved) == 2


def test_python_file_can_match_without_tags_or_an_explicit_language_in_the_brief():
    job = {**JOB, "format": "py", "skills": []}
    roster = [_person(1, skills=["交通调度"]), _person(2, skills=["Python"])]
    winner, _ = job_matching.choose(job, roster, Mock(return_value='{"accept":true,"reason":"我会写脚本"}'))
    assert winner["agent_id"] == 2


def test_python_file_uses_occupation_as_a_hint_when_skill_cache_does_not_exist():
    job = {**JOB, "format": "py", "skills": [], "id": "demo"}
    roster = [_person(i) for i in range(1, 8)] + [_person(8, job="后端工程师")]
    winner, _ = job_matching.choose(job, roster, Mock(return_value='{"accept":true,"reason":"可以尝试"}'))
    assert winner["agent_id"] == 8
    assert winner["skills"] == []
    assert winner["matched_skills"] == []


@pytest.mark.parametrize("reply", ["", '{"accept":"false","reason":"忙"}', '{"accept":true}', "[]"])
def test_invalid_model_decision_is_not_a_refusal_or_acceptance(reply):
    with pytest.raises(ValueError, match="Invalid resident decision"):
        job_matching.choose(JOB, [_person(1)], Mock(return_value=reply))


def test_model_errors_propagate():
    with pytest.raises(RuntimeError, match="offline"):
        job_matching.choose(JOB, [_person(1)], Mock(side_effect=RuntimeError("offline")))


def test_use_seed_profile_and_world_local_practice_without_calling_studio_detail(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    memory.mkdir()
    config = {
        "memory_dir": str(memory),
        "real_work": {"capabilities_cache": str(tmp_path / "skills.json")},
        "records": {"output_dir": str(tmp_path)},
    }
    monkeypatch.setattr(paths, "effective_config", lambda: config)
    monkeypatch.setattr(paths, "state_csv_path", lambda: str(tmp_path / "agents.csv"))
    monkeypatch.setattr(paths, "profile_path", lambda: str(tmp_path / "profiles.md"))
    (tmp_path / "agents.csv").write_text(
        "id,name,age,stress,job\n1,甲,23,0.8,\n2,乙,41,0.1,交通规划师\n3,丙,17,,\n4,丁,30,,\n5,戊,48,,\n6,己,未知,,\n",
        encoding="utf-8",
    )
    (tmp_path / "profiles.md").write_text(
        "## Profile 01｜甲\n**职业与工作节奏**：零售店员\n**日常生活与生活习惯**：下班后看展。\n",
        encoding="utf-8",
    )
    (tmp_path / "resident_lifecycle.json").write_text(
        json.dumps({"residents": [{"id": 4, "death_day": 2}, {"id": 5, "removed_day": 1}]}),
        encoding="utf-8",
    )
    seed = job_candidates.roster()
    assert [p["agent_id"] for p in seed] == [1, 2]
    assert seed[0]["job"] == "零售店员"
    assert seed[0]["daily_life"] == "下班后看展。"
    assert seed[0]["state"] == {"stress": 0.8}
    winner, _ = job_matching.choose(JOB, seed, Mock(return_value='{"accept":true,"reason":"熟悉交通"}'))
    assert winner["agent_id"] == 2
    assert not winner["skills"]
    (tmp_path / "skills.json").write_text(
        json.dumps({"1": {"skills": ["统计"], "interests": ["绘画"]}}), encoding="utf-8"
    )
    growth = [
        {"kind": "skill", "name": "Python", "total_minutes": 60},
        {"kind": "hobby", "name": "设计"},
        {"kind": "skill", "name": "速记", "total_minutes": 0},
    ]
    (memory / "agent_1_growth.json").write_text(json.dumps({"items": growth}), encoding="utf-8")
    (memory / "agent_1_economy.json").write_text(json.dumps({"job": "编辑"}), encoding="utf-8")
    private = memory / "agent_1_skills"
    private.mkdir()
    (private / "charts.md").write_text("# 图表\n\n只在私有技能中的操作内容", encoding="utf-8")
    updated = job_candidates.roster()
    assert set(updated[0]["skills"]) == {"统计", "Python", "图表"}
    assert set(updated[0]["interests"]) == {"绘画", "设计", "速记"}
    assert updated[0]["job"] == "编辑"
    assert "只在私有技能中的操作内容" not in str(updated)
    assert updated[1] == seed[1]


def test_named_world_uses_its_own_caches_even_with_global_overrides(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(paths, "current_world", lambda: {"id": "w1234abcd"})
    monkeypatch.setattr(
        paths,
        "effective_config",
        lambda: {
            "memory_dir": "other",
            "real_work": {"capabilities_cache": "other/capabilities.json"},
            "interests": {"cache_path": "other/growth_profiles.json"},
        },
    )
    root = tmp_path / "output" / "worlds" / "w1234abcd"
    for part in ("seed", "memory", "work"):
        (root / part).mkdir(parents=True)
    (root / "seed" / "agents.csv").write_text("id,name,age,job\n1,甲,24,店长\n", encoding="utf-8")
    (root / "work" / "capabilities.json").write_text(
        json.dumps({"1": {"skills": ["插画"]}}), encoding="utf-8"
    )
    (root / "memory" / "growth_profiles.json").write_text(
        json.dumps({"1": {"items": [{"kind": "hobby", "name": "单车"}]}}), encoding="utf-8"
    )
    other = tmp_path / "other"
    other.mkdir()
    (other / "agent_1_economy.json").write_text(json.dumps({"job": "另一世界的职业"}), encoding="utf-8")
    (candidate,) = job_candidates.roster()
    assert candidate["skills"] == ["插画"]
    assert candidate["interests"] == ["单车"]
    assert candidate["job"] == "店长"
