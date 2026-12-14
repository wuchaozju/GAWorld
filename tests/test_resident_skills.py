"""Private skill lineage and Studio's world-local view, without a model or network."""

import json
from pathlib import Path

import pytest

from gaworld.apps import residents, routes
from gaworld.skills import Skill, SkillRegistry, summarize_experience_to_skill
from gaworld.skills.schemas import dump_skill_markdown
from gaworld.work.queue import WorkQueue
from gaworld.work.schemas import WorkBrief, WorkResult
from gaworld.worlds import paths


def registry(root: Path) -> SkillRegistry:
    return SkillRegistry.from_config({}, str(root))


def test_versions_follow_content_not_save_count(tmp_path, monkeypatch):
    memories = [
        {"text": f"检查清单{i}", "sim_day": 2, "sim_time": "10:30", "private": "not for export"}
        for i in range(6)
    ]
    monkeypatch.setattr("gaworld.skills.consolidation.fetch_recent_episodes", lambda *a, **kw: memories)
    reg = registry(tmp_path)

    def learn(day, body):
        return summarize_experience_to_skill(
            {"id": 2},
            llm=lambda _: json.dumps({"name": "检查", "triggers": ["验收"], "body": body}),
            registry=reg,
            today=day,
        )

    learn(3, "逐项核对")
    learn(6, "逐项核对")
    skill = learn(9, "逐项核对并签字")
    skill.triggers.append("签字")
    reg.save_private(2, skill)
    fresh = registry(tmp_path)
    versions = fresh.private_versions(2, "检查")
    assert [v["kind"] for v in versions] == ["created", "revised", "revised"]
    assert [v["day"] for v in versions] == [3, 9, 9]
    assert [v["body"] for v in versions] == ["逐项核对", "逐项核对并签字", "逐项核对并签字"]
    assert versions[1]["triggers"] == ["验收"]
    assert versions[2]["triggers"] == ["验收", "签字"]
    assert versions[0]["episode_count"] == 6
    assert len(versions[0]["episodes"]) == 4
    assert versions[0]["episodes"][0] == {"day": 2, "time": "10:30", "text": "检查清单0"}
    assert "检查清单" not in str(fresh.list_for_agent(2))
    assert len(fresh.list_for_agent(2)) == 1
    assert fresh.private_versions(1, "检查") == []
    with pytest.raises(ValueError):
        reg.save_private(2, Skill("../bad", "bad"))


def test_preexisting_file_survives_first_revision_and_partial_journal(tmp_path):
    folder = tmp_path / "output/memory/agent_4_skills"
    folder.mkdir(parents=True)
    (folder / "portrait.md").write_text("# 旧版\n原始内容", encoding="utf-8")
    reg = registry(tmp_path)
    old = reg.list_private(4)[0]
    old.name, old.body, old.created_day = "新版", "先试光", 7
    reg.save_private(4, old)
    with (folder / ".history/portrait.jsonl").open("a", encoding="utf-8") as journal:
        journal.write('{"kind":')
    reg.save_private(4, Skill("portrait", "再修订", body="再取景", created_day=8))
    history = registry(tmp_path).private_versions(4, "portrait")
    assert [(v["day"], v["kind"], v["body"]) for v in history] == [
        (None, "snapshot", "原始内容"),
        (7, "revised", "先试光"),
        (8, "revised", "再取景"),
    ]


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(residents, "agent_state", lambda n: {"id": 4} if n == 4 else None)
    monkeypatch.setattr(paths, "effective_config", lambda: {"skills": {"search_dirs": ["extra"]}})
    return tmp_path / "output"


def inspect():
    payload, status = routes.dispatch_get("/api/skills/residents/4", {})
    assert status == 200
    return payload


def test_legacy_context_is_separate_from_recorded_inputs(studio):
    folder = studio / "memory/agent_4_skills"
    folder.mkdir(parents=True)
    old = Skill(
        "grid",
        "三栏法",
        description="做海报",
        triggers=["网格"],
        body="先定字号",
        origin="consolidation",
        created_day=7,
    )
    (folder / "grid.md").write_text(dump_skill_markdown(old), encoding="utf-8")
    (folder / "broken.md").write_bytes(b"\xff\x80")
    extra = studio.parent / "extra/grid"
    extra.mkdir(parents=True)
    (extra / "SKILL.md").write_text("# 公共网格\n不要混入私人版本", encoding="utf-8")
    diaries = studio / "diaries/agent_4"
    diaries.mkdir(parents=True)
    for day in [3, 4, 5, 8]:
        (diaries / f"day_{day:03d}.md").write_text(
            "无关。试了网格。其他内容。" if day != 5 else "没有匹配", encoding="utf-8"
        )
    payload = inspect()
    (skill,) = payload["private_skills"]
    assert skill["name"] == "三栏法" and skill["source"] == "private"
    assert payload["skills"][0]["origin"] == "external"
    (version,) = skill["versions"]
    assert version["kind"] == "snapshot" and version["episodes"] == []
    assert version["diaries"] == [{"day": 4, "trigger": "网格", "text": "试了网格。"}]
    assert not (folder / ".history").exists()
    assert routes.dispatch_get("/api/skills/residents/42", {})[1] == 404
    assert routes.dispatch_get("/api/skills/residents/../4", {})[1] == 404


def test_only_final_task_references_from_the_same_world_and_resident(studio, monkeypatch):
    def record(queue, tid, who, result_agent, status):
        queue.submit(
            WorkBrief(
                tid,
                who,
                12,
                "10:11",
                "工作",
                tid,
                "test",
                "code",
                "secret",
                15,
                0,
                skill_ids=["not-executed"],
            )
        )
        if status:
            queue.record_result(WorkResult(tid, result_agent, status, skill_ids=["s", "s"], error="secret"))

    queue = WorkQueue(str(studio / "work/queue.jsonl"))
    record(queue, "mine", 4, 4, "failed")
    record(queue, "someone else", 3, 3, "ok")
    record(queue, "not done", 4, 4, None)
    record(queue, "mismatch", 3, 4, "ok")
    assert len(queue.skill_results_for(4)) == 1
    assert len(queue.drain_completed_for(4)) == 2
    registry(studio.parent).save_private(4, Skill("s", "default"))
    assert inspect()["work"] == [
        {"day": 12, "time": "10:11", "task": "mine", "status": "failed", "skill_ids": ["s"]}
    ]
    monkeypatch.setattr(paths, "current_world", lambda: {"id": "w1234abcd"})
    other = Path(paths.run_root())
    SkillRegistry(memory_dir=str(other / "memory")).save_private(4, Skill("s", "local"))
    data = inspect()
    assert data["scope"] == {"world": "w1234abcd", "city": ""}
    assert [item["name"] for item in data["private_skills"]] == ["local"]
    assert data["work"] == []
    assert "default" not in str(data)
