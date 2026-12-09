import json

import pytest

from gaworld.work import resident_project as project


def test_methods_are_selected_before_drafting_and_must_cite_resident_evidence():
    seen = []
    role = "维修工。业余写过库存汇总脚本。"
    task = project.spec(
        {"brief": "整理旧仓库库存", "tests": {"test_hidden_from_editor.py": "import unittest"}}
    )

    def model(prompt):
        seen.append(prompt)
        if prompt.startswith("【经历提取】"):
            assert task["brief"] not in prompt and role in prompt
            return json.dumps(
                {
                    "methods": [
                        {"source": "业余写过库存汇总脚本", "method": "逐项累计"},
                        {"source": "发表过图算法论文", "method": "图搜索"},
                    ]
                },
                ensure_ascii=False,
            )
        if prompt.startswith("【选择做法】"):
            return '{"use":[1]}'
        if prompt.startswith("【居民工作草稿】"):
            assert "逐项累计" in prompt and "图搜索" not in prompt
            return '{"use":[1],"draft":"在 tally.py 写逐项累计函数。"}'
        assert "逐项累计函数" in prompt and role not in prompt and "test_hidden_from_editor.py" not in prompt
        return '{"files":{"tally.py":"def count(xs): return sum(xs)"}}'

    result = project.execute(
        task, role, model, lambda *_: {"passed": True, "log": "ok", "exit_code": 0}, lambda _: None
    )
    assert result["status"] == "passed" and len(seen) == 4
    trace = result["attempts"][0]["method_plan"]
    assert trace["selected"] == [{"source": "业余写过库存汇总脚本", "method": "逐项累计"}]
    assert trace["draft"] == "在 tally.py 写逐项累计函数。"


def test_missing_evidence_allows_independent_attempt_and_does_not_lower_result():
    def model(prompt):
        if prompt.startswith("【经历提取】"):
            return '{"methods":[]}'
        if prompt.startswith("【选择做法】"):
            return '{"use":[]}'
        if prompt.startswith("【直接演练】"):
            return '{"deliverable":"total.txt","sample":"3件","actions":["逐项计数"]}'
        return '{"files":{"total.txt":"3"}}'

    task = project.spec({"brief": "数豆子", "tests": {"test_count.py": "pass"}})
    for role in ("作家", "程序员", ""):
        result = project.execute(
            task, role, model, lambda *_: {"passed": True, "log": "ok", "exit_code": 0}, lambda _: None
        )
        assert result["status"] == "passed" and result["files"] == {"total.txt": "3"}
        assert result["attempts"][0]["method_plan"]["selected"] == []


def test_method_choice_cannot_smuggle_a_solution_into_the_draft():
    from gaworld.work import project_methods

    task = {"brief": "tidy up", "tests": {}}
    plan = project_methods.formulate(
        [{"source": "repaired stools", "method": "inspect the joints"}],
        task,
        {},
        None,
        lambda p: (
            '{"use":[],"extra":"SECRET SOLUTION"}'
            if p.startswith("【选择做法】")
            else (
                '{"deliverable":"list","sample":"two items","actions":["check each item"]}'
                if "SECRET SOLUTION" not in p and "inspect the joints" not in p
                else "{}"
            )
        ),
    )
    assert plan["basis"] == "direct" and plan["selected"] == []


def test_growth_records_distinguish_practice_from_future_activity_templates():
    dossier = {
        "identity": {"id": 4},
        "growth": {
            "items": [
                {
                    "name": "校对",
                    "level": 0.7,
                    "total_minutes": 140,
                    "activity_templates": ["明年尝试歌剧创作"],
                    "weekly_target_minutes": 240,
                }
            ]
        },
    }
    material = project.role(dossier)
    assert "校对" in material and "140" in material
    assert "明年尝试歌剧创作" not in material and "weekly_target_minutes" not in material


def test_invalid_method_selection_cannot_reach_the_editor():
    from gaworld.work import project_methods

    for selection in ['{"use":[true]}', '{"use":[2]}', "{}"]:
        calls = []

        def model(prompt, *, reply=selection, recorded=calls):
            recorded.append(prompt)
            return reply

        with pytest.raises(ValueError, match="Unknown repertoire entry"):
            project_methods.formulate(
                [{"method": "写对话", "source": "写过戏剧"}], {"brief": "test"}, {}, None, model
            )
        assert len(calls) == 1


def test_direct_trial_can_forward_only_the_demonstrated_operations():
    from gaworld.work import project_methods

    replies = iter(
        [
            '{"use":[]}',
            json.dumps(
                {
                    "deliverable": "count.py, count(xs)",
                    "sample": "[a,b,a] gives two a's and one b",
                    "actions": ["read one item", "add one mark in its tally", "return the tallies"],
                    "expert_alternative": "unrehearsed second implementation",
                }
            ),
        ]
    )
    plan = project_methods.formulate([], {"brief": "Count", "tests": {}}, {}, None, lambda _: next(replies))
    assert "add one mark" in plan["draft"]
    assert "unrehearsed" not in plan["draft"]
