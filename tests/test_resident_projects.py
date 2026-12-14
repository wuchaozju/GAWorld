import io
import json
import os
import zipfile

import pytest

from gaworld.work import project_sandbox as sandbox
from gaworld.work import resident_project as project

SUITE = {
    "test_add.py": """import unittest
from calc import add
class Check(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)
"""
}
START = {"calc.py": "# implement add\n", "README.md": "Keep this file."}
DETAIL = {
    "identity": {"id": 31, "name": "林青", "job": "后端工程师"},
    "agent_card": {"skills": ["Python"]},
    "profile_text": "参加过写作班",
    "growth": {"items": [{"name": "短篇创作", "level": 0.6}]},
    "memory": {"long_term": [{"text": "修过报表程序"}]},
}


def request():
    return project.spec({"brief": "Implement addition", "files": START, "tests": SUITE})


def staged_model(edit, prompts, *, method=None):
    def call(prompt):
        prompts.append(prompt)
        if prompt.startswith("【经历提取】"):
            return json.dumps({"methods": [method] if method else []}, ensure_ascii=False)
        if prompt.startswith("【选择做法】"):
            return json.dumps({"use": [1] if method else []})
        if prompt.startswith("【直接演练】"):
            return json.dumps({"deliverable": "calc.py", "sample": "2 + 3 = 5", "actions": ["合并两组"]})
        if prompt.startswith("【居民工作草稿】"):
            return json.dumps({"draft": "参照报表校验经验"}, ensure_ascii=False)
        assert prompt.startswith("【制作文件】")
        return edit()

    return call


def test_each_attempt_uses_resident_and_previous_test_feedback():
    calls, attempts = [], []
    edits = iter(["a - b", "a + b"])

    def edit():
        return json.dumps({"files": {"calc.py": f"def add(a, b): return {next(edits)}"}})

    method = {"source": "修过报表程序", "method": "检查数值结果"}

    def check(files, tests):
        assert tests == SUITE
        passed = files["calc.py"].endswith("a + b")
        return {
            "passed": passed,
            "log": "ok" if passed else "trace: expected 5",
            "exit_code": int(not passed),
        }

    result = project.execute(
        request(), project.role(DETAIL), staged_model(edit, calls, method=method), check, attempts.append
    )
    assert result["status"] == "passed"
    assert attempts[0]["approach"] == "参照报表校验经验"
    assert attempts[0]["changed_files"] == ["calc.py"]
    assert [a["passed"] for a in attempts] == [False, True]
    assert [a["method_plan"]["basis"] for a in attempts] == ["practice", "revision"]
    assert all(s in calls[0] for s in ("林青", "Python", "短篇创作", "写作班", "修过报表程序"))
    assert all("林青" not in prompt for prompt in calls[1:])
    plans = [p for p in calls if p.startswith("【居民工作草稿】")]
    assert all("检查数值结果" in p for p in plans)
    assert "trace: expected 5" in plans[1] and "return a - b" in plans[1]
    assert result["files"]["README.md"] == START["README.md"]
    assert result["files"]["calc.py"].endswith("return a + b")


@pytest.mark.parametrize("files", [{"../a": ""}, {"/tmp/a": ""}, {"a": "", "a/b": ""}, {"a": 1}])
def test_reject_bad_project_paths(files):
    with pytest.raises(ValueError):
        project.spec({"brief": "x", "files": files, "tests": SUITE})


def test_invalid_edits_do_not_mutate_workspace_and_exhaustion_delivers_last_version():
    replies = iter(['{"files": {"../x": "bad", "README.md": "lost"}}', '{"files":{"calc.py":"broken"}}'])
    logs = []
    result = project.execute(
        {**request(), "max_attempts": 2},
        "resident",
        staged_model(lambda: next(replies), []),
        lambda *_: {"passed": False, "log": "bad code", "exit_code": 1},
        logs.append,
    )
    assert result["status"] == "failed"
    assert result["files"] == {**START, "calc.py": "broken"}
    assert logs[0]["exit_code"] is None and logs[1]["exit_code"] == 1


@pytest.mark.skipif(
    os.getenv("GAWORLD_TEST_PROJECT_DOCKER") != "1", reason="needs local Python sandbox image"
)
def test_real_docker_repair_and_no_empty_suite_pass():
    prompts = []

    versions = iter(["a-b", "a+b"])

    def edit():
        return json.dumps({"files": {"calc.py": "def add(a,b): return " + next(versions)}})

    result = project.execute(
        request(), "林青", staged_model(edit, prompts), sandbox.run_tests, lambda _: None
    )
    assert result["status"] == "passed"
    assert "AssertionError" in next(p for p in prompts if p.startswith("【居民工作草稿】"))
    assert not sandbox.run_tests({}, {"test_empty.py": "# empty"})["passed"]


def test_api_keeps_artifact_and_report_in_request_world(tmp_path, monkeypatch):
    from gaworld.accounts import context
    from gaworld.apps import resident_project_api as api
    from gaworld.apps import routes

    monkeypatch.setattr(api.paths, "run_root", lambda: str(tmp_path / context.WORLD.get()["id"]))
    monkeypatch.setattr(api.residents, "agent_detail", lambda _: DETAIL)
    monkeypatch.setattr(api.ownership, "spawn", lambda fn, **kw: fn())
    monkeypatch.setattr(api.sandbox, "require_runtime", lambda: None)
    monkeypatch.setattr(api.sandbox, "run_tests", lambda *_: {"passed": True, "log": "OK", "exit_code": 0})
    memory = tmp_path / "world-a-memory"
    skills = memory / "agent_31_skills"
    skills.mkdir(parents=True)
    (skills / "账本.md").write_text("# 账本核验\n先对齐两次盘点的日期。", encoding="utf-8")
    monkeypatch.setattr(api.paths, "memory_base_dir", lambda: str(memory))
    prompts = []
    model = staged_model(lambda: '{"files":{"calc.py":"pass"}}', prompts)
    monkeypatch.setattr(api, "call_llm", lambda prompt, **kw: model(prompt))
    user = context.USER.set({"id": 6, "role": "member"})
    world = context.WORLD.set({"id": "a"})
    try:
        path = "/api/resident-projects"
        body, status = routes.dispatch_post(path, {"agent_id": 31, **request()})
        assert status == 202
        assert "先对齐两次盘点的日期" in prompts[0]
        job = path + "/" + body["job_id"]
        row, status = routes.dispatch_get(job, {})
        assert status == 200 and row["status"] == "passed"
        artifact, status = routes.dispatch_get(job + "/download", {})
        with zipfile.ZipFile(io.BytesIO(artifact.content)) as archive:
            assert archive.read("project/calc.py") == b"pass"
            assert json.loads(archive.read("report.json"))["attempts"][0]["passed"]
            assert archive.read("tests/test_add.py").decode() == SUITE["test_add.py"]
        context.USER.set({"id": 7, "role": "member"})
        assert routes.dispatch_get(job + "/download", {})[1] == 404
        assert not routes.dispatch_get(path, {"agent_id": ["31"]})[0]["jobs"]
        context.WORLD.set({"id": "b"})
        context.USER.set({"id": 6, "role": "member"})
        assert routes.dispatch_get(job, {})[1] == 404
    finally:
        context.USER.reset(user)
        context.WORLD.reset(world)


def test_sandbox_validates_paths_before_accessing_docker(monkeypatch):
    monkeypatch.setattr(
        sandbox.subprocess, "Popen", lambda *a, **kw: pytest.fail("invalid path reached Docker")
    )
    with pytest.raises(ValueError):
        sandbox.run_tests({}, {"../outside.py": "pass"})


@pytest.mark.skipif(
    os.getenv("GAWORLD_TEST_PROJECT_DOCKER") != "1", reason="needs local Python sandbox image"
)
def test_real_container_permissions_and_timeout(monkeypatch):
    checks = """import os, pathlib, unittest

class Isolation(unittest.TestCase):
    def test_boundaries(self):
        self.assertNotEqual(os.getuid(), 0)
        routes = pathlib.Path("/proc/net/route").read_text().splitlines()[1:]
        self.assertFalse(any(line.split()[1] == "00000000" for line in routes))
        self.assertFalse(pathlib.Path('/var/run/docker.sock').exists())
        self.assertFalse(os.environ.get('GAWORLD_TEST_SECRET'))
        with self.assertRaises(OSError):
            pathlib.Path(__file__).write_text('replaced')
        pathlib.Path('scratch.txt').write_text('writable')
"""
    monkeypatch.setenv("GAWORLD_TEST_SECRET", "outside-container")
    checked = sandbox.run_tests({}, {"test_limits.py": checks})
    assert checked["passed"], checked["log"]
    monkeypatch.setattr(sandbox, "TIMEOUT", 1)
    timed = sandbox.run_tests({}, {"test_slow.py": "import time\ntime.sleep(20)"})
    assert not timed["passed"] and "timeout" in timed["log"].lower()


@pytest.mark.skipif(
    os.getenv("GAWORLD_TEST_PROJECT_DOCKER") != "1", reason="needs local Python sandbox image"
)
def test_nested_acceptance_files_are_run_even_without_package_markers():
    suite = {
        "test_top.py": "import unittest\nclass T(unittest.TestCase):\n def test_ok(self): pass",
        "edge/test_edge.py": "import unittest\nclass T(unittest.TestCase):\n def test_edge(self): self.fail('nested failure')",
    }
    outcome = sandbox.run_tests({}, suite)
    assert outcome["passed"] is False
    assert "nested failure" in outcome["log"]
