"""Contract shared by the legacy interview API and Studio's scoped follow-ups."""

import json
import subprocess
from unittest.mock import patch

import pytest

from gaworld.apps import resident_interview as interviews


def test_scoped_interview_replays_recent_turns_and_selected_earlier_answer(monkeypatch):
    scope = {"world": "world-a", "city": "city-a"}
    turns = [{"question": f"question {i}", "answer": f"answer {i}"} for i in range(8)]
    answer = [{"question": "why?", "answer": "because"}]
    stdout = "startup\n" + json.dumps(answer, indent=2)
    monkeypatch.setattr(interviews, "resident_scope", lambda: scope)
    monkeypatch.setattr(
        interviews.residents, "agent_profile", lambda agent_id: {"text": f"profile {agent_id}"}
    )
    monkeypatch.setattr(
        interviews.runs,
        "simulation_env",
        lambda **kw: {"GAWORLD_CONFIG_OVERRIDES": '{"memory_dir":"world-a"}'},
    )
    with patch.object(
        interviews.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout, "")
    ) as run:
        result = interviews.interview_agent(
            {
                "agent_id": 7,
                "scope": scope,
                "questions": ["why?"],
                "context": "background",
                "history": turns,
                "follow_up": turns[0],
            }
        )
    args = run.call_args.args[0]
    context = json.loads(next(arg.removeprefix("--context=") for arg in args if arg.startswith("--context=")))
    assert context == {
        "已保存的居民档案": "profile 7",
        "采访背景": "background",
        "最近的问答": turns[-6:],
        "本次追问针对的问答": turns[0],
    }
    assert args[args.index("--agent-id") + 1] == "7"
    assert json.loads(run.call_args.kwargs["env"]["GAWORLD_CONFIG_OVERRIDES"]) == {
        "memory_dir": "world-a",
        "city": "city-a",
    }
    assert result == {"returncode": 0, "stdout": stdout, "stderr": "", "answers": answer}


@pytest.mark.parametrize("key", ["world", "city"])
def test_stale_scope_cannot_interview_resident_with_same_number(monkeypatch, key):
    scope = {"world": "world-a", "city": "city-a"}
    monkeypatch.setattr(interviews, "resident_scope", lambda: scope)
    with patch.object(interviews.subprocess, "run") as run, pytest.raises(ValueError, match="重新载入居民"):
        interviews.interview_agent({"agent_id": 7, "scope": {**scope, key: "other"}, "questions": ["why?"]})
    run.assert_not_called()


def test_legacy_batch_retains_output_and_handles_failure(monkeypatch):
    monkeypatch.setattr(interviews.runs, "simulation_env", dict)
    with patch.object(
        interviews.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "[]", "error")
    ) as run:
        result = interviews.interview_agent({"agent_id": 7, "questions": ["one", "two"], "context": "plain"})
    assert run.call_args.args[0][-3:] == ["--question=one", "--question=two", "--context=plain"]
    assert result == {"returncode": 1, "stdout": "[]", "stderr": "error", "answers": []}
