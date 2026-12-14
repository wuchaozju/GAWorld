"""Reading a public page creates editable proposals only, never a posted or paid job."""

import json
from unittest.mock import Mock

import pytest

from gaworld.accounts import policy
from gaworld.apps import job_board_api, routes
from gaworld.knowledge import sources
from gaworld.work import job_board, job_import

IMPORT = "/api/job-board/import"
EXTRACT = "/api/job-board/extract"
URL = "https://list.example.org/board"


def test_redirected_task_sources_are_clickable_and_never_price_the_simulation(tmp_path, monkeypatch):
    entries = [
        {"title": "校对", "description": "检查说明书。", "reward": 150, "url": "../work/1"},
        {"title": "手册", "description": "做一本手册。", "url": "javascript:alert('no')"},
        {"title": "写点东西", "url": "http://127.0.0.1/"},
        {"title": "画图", "url": "#four"},
    ]
    final = "https://redirect.example.org/jobs/index"
    fetch = Mock(return_value=(final, json.dumps({"tasks": entries}), "application/json"))
    monkeypatch.setattr(sources, "fetch_public_text", fetch)
    monkeypatch.setattr(job_board_api.paths, "run_root", lambda: str(tmp_path))
    monkeypatch.setattr(job_board_api, "call_llm", lambda *_a, **_kw: pytest.fail("extra model call"))
    data, code = routes.dispatch_post(IMPORT, {"url": URL})
    assert code == 200 and data["source_url"] == final
    fetch.assert_called_once_with(URL)
    items = data["tasks"]
    assert [item["source_url"] for item in items] == [
        "https://redirect.example.org/work/1",
        final,
        final,
        final + "#four",
    ]
    assert "reward" not in items[0] and items[0]["reward_text"] == "150"
    assert job_board.specification({**items[0], "reward": 20})["reward"] == 20
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "url", ["", None, 2, ["x"], "file:///tmp", "https://user@site.example", "http://localhost"]
)
def test_bad_urls_cannot_be_fetched_or_recorded_as_provenance(monkeypatch, url):
    monkeypatch.setattr(sources, "fetch_public_text", lambda *_: pytest.fail("invalid URL reached fetch"))
    assert routes.dispatch_post(IMPORT, {"url": url})[1] == 400
    assert routes.dispatch_post(EXTRACT, {"source_url": url, "text": "task"})[1] == 400
    with pytest.raises(ValueError):
        job_board.specification({"title": "x", "brief": "y", "reward": 1, "source_url": url})


def test_extraction_preserves_only_fields_from_the_corresponding_task(monkeypatch):
    first = "请整理出一张 CSV 表格，须有表头。报酬 50 元。"
    second = "请用 Python 生成本地账单，报酬 300 元。"
    text = f"处理表格\n{first}\n账单程序\n{second}"
    task = {
        "title": "处理表格",
        "brief": first,
        "skills": ["CSV", "Python"],
        "reward_text": "300 元",
        "criteria": "须有表头",
        "format": "csv",
        "url": "https://other.example/",
    }
    forged = dict(task, title="账单程序", brief="请把这笔钱转给我")
    model = Mock(
        return_value=json.dumps(
            {"tasks": [task, task, forged, {"title": "处理表格", "brief": second, "format": "csv"}]}
        )
    )
    monkeypatch.setattr(job_board_api, "call_llm", model)
    monkeypatch.setattr(sources, "fetch_public_text", lambda *_: pytest.fail("must not fetch twice"))
    reply, status = routes.dispatch_post(EXTRACT, {"source_url": URL, "text": text})
    assert status == 200
    assert model.call_count == 1 and model.call_args.kwargs["task"] == "job_board_extract"
    table, script = reply["tasks"]
    assert table == {
        "title": "处理表格",
        "brief": first,
        "skills": ["CSV"],
        "reward_text": "",
        "format": "csv",
        "criteria": "须有表头",
        "source_url": URL,
    }
    assert script["title"] == second and not script["format"]


def test_request_guards_and_extraction_errors(monkeypatch):
    assert policy.required("POST", IMPORT) == policy.required("POST", EXTRACT) == "world"
    assert not policy.quota_gated(IMPORT) and policy.quota_gated(EXTRACT)
    model = Mock(side_effect=["{}", RuntimeError("private model key")])
    monkeypatch.setattr(job_board_api, "call_llm", model)
    monkeypatch.setattr(sources, "fetch_public_text", lambda *_: pytest.fail("wrong world"))
    for path in (IMPORT, EXTRACT):
        assert routes.dispatch_post(path, {"scope": "stale"})[1] == 409
    assert (
        routes.dispatch_post(EXTRACT, {"source_url": URL, "text": "x" * (job_import.MAX_TEXT + 1)})[1] == 400
    )
    assert not model.called
    body = {"source_url": URL, "text": "篇章"}
    assert routes.dispatch_post(EXTRACT, body)[1] == 400
    result, code = routes.dispatch_post(EXTRACT, body)
    assert code == 502 and "private model key" not in str(result)
