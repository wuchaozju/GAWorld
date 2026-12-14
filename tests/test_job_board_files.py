"""Input and file checks for commissions. No generated code may be executed."""

import csv

import pytest

from gaworld.work import job_board as board

SPEC = {"title": "报告", "brief": "素材", "criteria": "两行", "reward": 80}


@pytest.mark.parametrize(
    "bad",
    [
        {"title": " "},
        {"brief": ["x"]},
        {"brief": "x" * 16001},
        {"criteria": "x" * 2001},
        {"format": "../txt"},
        {"format": []},
        {"skills": "x"},
        {"skills": [False]},
        {"skills": ["a"] * 13},
        {"reward": True},
        {"reward": -1},
        {"reward": 2.5},
        {"reward": 1000001},
    ],
)
def test_invalid_jobs(bad):
    with pytest.raises(ValueError):
        board.specification({**SPEC, **bad})


def deliver(fmt, raw):
    spec = board.specification({**SPEC, "format": fmt, "skills": ["表格", " 表格 "]})
    assert spec["skills"] == ["表格"]
    return board.deliver({**spec, "resident": {"agent_id": 1}}, "", lambda *_: raw)


@pytest.mark.parametrize(
    "fmt,raw",
    [
        ("md", ""),
        ("txt", "\x00"),
        ("csv", "a,b\n1"),
        ("csv", "a,b\n1, =3*2"),
        ("csv", 'a,b\n"x'),
        ("json", "x"),
        ("json", "[NaN]"),
        ("py", "def a"),
        ("py", "return 1"),
        ("py", "# TODO"),
        ("md", "```md\n\n```"),
    ],
)
def test_reject_invalid_artifact(fmt, raw):
    with pytest.raises((ValueError, SyntaxError, csv.Error)):
        deliver(fmt, raw)


def test_artifacts_and_non_execution(tmp_path):
    target = tmp_path / "never"
    source = f"open({str(target)!r}, 'w').close()"
    assert deliver("py", "```python\n" + source + "\n```") == source + "\n"
    assert not target.exists()
    for fmt, value in [("md", "# 报告"), ("txt", "说明"), ("csv", 'x,y\n"a,b",-12.3'), ("json", '[1,"项"]')]:
        assert deliver(fmt, value) == value + "\n"
