"""Fixed-context interviews run against real, synthetic city and branch files. No network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from gaworld.interview.__main__ import main
from gaworld.interview.variant_source import digest
from gaworld.interview.variants import run_variants


def _write(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def sample(tmp_path):
    city = tmp_path / "city"
    city.mkdir()
    _write(city / "city.json", {"slug": "testtown"})
    (city / "citymap.md").write_text("@node: Lake | kind=hub | x=1 | y=1\n", encoding="utf-8")
    (city / "agents.csv").write_text(
        "id,name,stress,emotion,econ_security,city_identity\n1,小柏,.1,.1,.1,.1\n2,小蓝,.2,.2,.2,.2\n",
        encoding="utf-8",
    )
    (city / "profiles.md").write_text(
        "## Profile 01｜小柏\n**基础信息**：34岁，居住于湖边。\n**职业与工作节奏**：private-profile\n"
        "## Profile 02｜小蓝\n**基础信息**：52岁，居住于公园。\n",
        encoding="utf-8",
    )
    sources = tmp_path / "worlds"
    for branch, value in (("north", 0.61), ("south", 0.38)):
        root = sources / branch
        (root / "state").mkdir(parents=True)
        (root / "memory").mkdir()
        people = []
        rows = ["agent_id,step,metric,value"]
        for i in (1, 2):
            for metric in ("stress", "emotion", "econ_security", "city_identity"):
                rows.append(f"{i},9,{metric},{value}")
            _write(
                root / "memory" / f"agent_{i}.json",
                [
                    f"private-memory-{branch}-{i}",
                    "[Day 184 Consolidation] 21:00 晚餐 -> 吃饭 (salience=0.6) cost=略；"
                    "06:00 药店 -> 小柏挑选商品 (salience=0.5) expect=未完成计划",
                ],
            )
            _write(root / "memory" / f"agent_{i}_goals.json", {"last_review_day": 184})
            people.append(
                {
                    "respondent": {"kind": "agent", "city": "testtown", "ref": str(i)},
                    "answers": [
                        {"question_id": "q1", "choice": ["一般"], "text": "prior-free-text"},
                        {"question_id": "q2", "text": "old-answer"},
                    ],
                }
            )
        (root / "state" / "agent_state_history.csv").write_text("\n".join(rows), encoding="utf-8-sig")
        _write(
            root / "post_fork_interview_spec.json",
            {
                "city": "testtown",
                "questions": [
                    {"id": "q1", "kind": "choice", "text": "最近如何？", "options": ["很好", "一般"]}
                ],
            },
        )
        _write(root / "post_fork_interview_answers.json", {"city": "testtown", "transcripts": people})
    path = tmp_path / "spec.json"
    _write(
        path,
        {
            "city": "testtown",
            "city_path": "city",
            "branches": [{"id": b, "path": f"worlds/{b}"} for b in ("north", "south")],
            "residents": [1, 2],
            "questions": [{"id": "A", "text": "出行如何？"}, {"id": "B", "text": "是否绕行？"}],
            "previous_choice": "q1",
            "provider": "mock",
            "repetitions": 2,
            "seed": 12,
            "sampling_seed": 77,
        },
    )
    return path


def _files(root: Path) -> dict[Path, str]:
    return {p: digest(p.read_bytes()) for p in root.rglob("*") if p.is_file()}


def _mock(monkeypatch, call):
    from gaworld.llm import providers

    monkeypatch.setattr(providers, "available_providers", lambda: [{"name": "mock", "model": "example"}])
    monkeypatch.setattr(providers, "call_llm", call)


def test_real_branch_reconstruction_stateless_calls_and_verification(sample, tmp_path, monkeypatch):
    calls = []

    def ask(prompt, **options):
        calls.append((prompt, options))
        return json.dumps({"answer": f"new-answer-{len(calls)} 小蓝"})

    _mock(monkeypatch, ask)
    before = _files(tmp_path)
    output = tmp_path / "new"
    result = run_variants(sample, output, live=True)
    path = output / "results.json"
    assert json.loads(path.read_bytes()) == result
    assert _files(tmp_path) == {**before, path: digest(path.read_bytes())}
    assert len(calls) == 16
    assert len({p for p, _ in calls}) == 8
    assert [opts["seed"] for _, opts in calls] == [77] * 8 + [78] * 8
    for prompt, options in calls:
        assert options["provider"] == "mock" and options["allow_fallback"] is False
        assert "一般" in prompt and "prior-free-text" not in prompt and "old-answer" not in prompt
        assert "new-answer" not in prompt and "小柏" not in prompt and "小蓝" not in prompt
        assert f"居民{options['agent_id']}号" in prompt
    assert "private-profile" in next(p for p, opts in calls if opts["agent_id"] == 1)
    exported = path.read_text(encoding="utf-8")
    assert not any(token in exported for token in ("private-", "小柏", "小蓝", "【回答要求】", "未完成计划"))
    for branch, value in (("north", "0.61"), ("south", "0.38")):
        contexts = [c for c in result["contexts"] if c["branch"] == branch]
        assert {c["answers"][0]["question_id"] for c in contexts} == {"A", "B"}
        for context in contexts:
            assert context["step"] == 9 and context["prior_choice"] == "一般"
            first = context["actions"][0]
            assert (first["day"], first["time"], first["text"]) == (184, "06:00", "药店 -> 居民1号挑选商品")
            a, b, c, d = context["answers"]
            assert a["prompt_sha256"] == d["prompt_sha256"] != b["prompt_sha256"] == c["prompt_sha256"]
            for row in context["answers"]:
                prompt = next(p for p, _ in calls if digest(p) == row["prompt_sha256"])
                assert f"压力{value}" in prompt
                question = next(q for q in result["questions"] if q["id"] == row["question_id"])
                assert digest(prompt.replace(question["text"], "{Q2}")) == context["context_sha256"]
                assert row["reply_sha256"] == digest(row["text"]) and "居民2号" in row["text"]
    assert run_variants(sample, verify=path) == result
    result["contexts"][0]["answers"][0]["text"] = "tampered"
    _write(path, result)
    with pytest.raises(ValueError, match="mismatch"):
        run_variants(sample, verify=path)
    assert len(calls) == 16


def test_cli_offline_without_prior_choice(sample, tmp_path, monkeypatch, capsys):
    _mock(monkeypatch, lambda *_a, **_kw: pytest.fail("unexpected model request"))
    spec = json.loads(sample.read_bytes())
    del spec["previous_choice"]
    spec["branches"] = spec["branches"][:1]
    _write(sample, spec)
    output = tmp_path / "preview"
    assert main(["--variants", str(sample), "--out", str(output)]) == 0
    assert json.loads(capsys.readouterr().out)["type"] == "preview"
    path = output / "results.json"
    preview = json.loads(path.read_bytes())
    for context in preview["contexts"]:
        assert not context["prior_choice"]
        assert all(not a["text"] and not a["reply_sha256"] for a in context["answers"])
    assert main(["--variants", str(sample), "--verify", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["type"] == "verified"
    with pytest.raises(ValueError, match="new directory"):
        run_variants(sample, output)


@pytest.mark.parametrize("invalid", ["resident", "branch", "order", "question", "output", "duplicate"])
def test_reject_unsafe_or_ambiguous_specs(sample, tmp_path, invalid):
    spec = json.loads(sample.read_bytes())
    output = tmp_path / "out"
    if invalid == "resident":
        spec["residents"] = [1, True]
    if invalid == "branch":
        spec["branches"][0]["id"] = "not-north"
    if invalid == "duplicate":
        spec["branches"].append(spec["branches"][0])
    if invalid == "order":
        spec["repetitions"] = 0
    if invalid == "question":
        spec["questions"][1]["id"] = "A"
    if invalid == "output":
        output = tmp_path / "worlds/north/unsafe"
    _write(sample, spec)
    with pytest.raises(ValueError):
        run_variants(sample, output)
    assert not output.exists()


def test_all_sources_checked_before_first_live_call(sample, tmp_path, monkeypatch):
    _mock(monkeypatch, lambda *_a, **_kw: pytest.fail("call before validating all branches"))
    history = tmp_path / "worlds/south/state/agent_state_history.csv"
    with history.open("a", encoding="utf-8") as writer:
        writer.write("\n1,10,emotion,0.90")
    with pytest.raises(ValueError, match="cannot reconstruct branch south"):
        run_variants(sample, tmp_path / "out", live=True)
    assert not (tmp_path / "out").exists()


def test_provider_error_stops_collection_and_hides_exception(sample, tmp_path, monkeypatch):
    calls = []

    def ask(prompt, **options):
        calls.append(prompt)
        raise RuntimeError(f"private debug {prompt}")

    _mock(monkeypatch, ask)
    output = tmp_path / "failed"
    with pytest.raises(ValueError, match="incomplete"):
        run_variants(sample, output, live=True)
    path = output / "results.json"
    assert len(calls) == 1 and "private" not in path.read_text(encoding="utf-8")
    assert json.loads(path.read_bytes())["contexts"][0]["answers"][0]["error"]


def test_bundled_preview_and_boolean_id_rejection(tmp_path):
    spec = Path(__file__).resolve().parents[1] / "examples/interview_variants/spec.json"
    preview = run_variants(spec, tmp_path / "demo")
    assert len(preview["contexts"]) == 4
    assert all(len(c["answers"]) == 4 for c in preview["contexts"])
    assert all(not a["text"] for c in preview["contexts"] for a in c["answers"])
    preview["residents"][0] = True
    bad = tmp_path / "bad.json"
    _write(bad, preview)
    with pytest.raises(ValueError, match="mismatch"):
        run_variants(spec, verify=bad)


def test_reject_named_questions_before_generation(sample, tmp_path):
    spec = json.loads(sample.read_bytes())
    spec["questions"][0]["text"] = "小柏的出行如何？"
    _write(sample, spec)
    with pytest.raises(ValueError, match="reconstruct"):
        run_variants(sample, tmp_path / "unused", live=True)
    assert not (tmp_path / "unused").exists()
