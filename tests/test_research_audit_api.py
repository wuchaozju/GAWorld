"""The critique and the manuscript are reachable over HTTP and documented."""

from __future__ import annotations

import json
import time

import pytest

from gaworld.accounts.context import USER, WORLD
from gaworld.apps import research_api
from gaworld.apps import research_batches_api as batches_api
from gaworld.research import batch_plan, batches, workbench
from gaworld.research import study as study_mod


def protocol_data() -> dict:
    return {
        "title": "Stress experiment",
        "kind": "parallel_worlds",
        "sim_days": 3,
        "execution_mode": "daily_brief",
        "purpose": "confirmatory",
        "sample": {"agent_ids": [1]},
        "validity": {"seeds": [42, 43]},
        "conditions": [
            {"id": "base", "label": "Base", "role": "baseline", "events": [], "config": {}},
            {"id": "treat", "label": "Treat", "role": "treatment", "events": [], "config": {}},
        ],
        "measures": [{"id": "stress"}],
        "hypotheses": [
            {
                "id": "H1",
                "statement": "Stress falls",
                "measure": "stress",
                "control": "base",
                "treatment": "treat",
                "direction": "decrease",
                "aggregation": "mean",
                "min_effect": 0.01,
            }
        ],
    }


def evaluation_data() -> dict:
    return {
        "execution_mode": "daily_brief",
        "seeds": [42, 43],
        "hypotheses": [
            {
                "id": "H1",
                "verdict": "supported",
                "direction": "decrease",
                "mean_effect": -0.4,
                "seed_ci": [-0.6, -0.2],
                "seeds_with_data": 2,
                "direction_only": True,
                "measure_label": "压力",
                "effects": [{"seed": 42, "effect": -0.4}, {"seed": 43, "effect": -0.5}],
            }
        ],
        "summary": {"supported": 1},
        "comparability": {"mixed": False, "mixed_runtime": False, "epochs": {42: 1, 43: 1}},
    }


def _fake_llm(prompt: str) -> str:
    """A reviewer model that objects to one check, and writes a plain abstract."""
    if "审稿人" in prompt:
        return json.dumps(
            {
                "objections": [
                    {
                        "anchor": {"kind": "check", "id": "A04"},
                        "severity": "fatal",
                        "objection": "区间没有排除零",
                        "why_it_matters": "结论站不住",
                        "improvement": "再跑两个种子",
                    }
                ],
                "not_checked": ["没有看原始日志"],
            },
            ensure_ascii=False,
        )
    return json.dumps({"abstract": "本研究是一项代理人仿真。", "discussion": ""}, ensure_ascii=False)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(research_api, "_repo_root", lambda: str(tmp_path))
    monkeypatch.setattr(
        research_api,
        "_base_config",
        lambda: {"research_workbench": {"audit_provider": "critic"}},
    )
    monkeypatch.setattr(research_api, "_llm", lambda provider, max_tokens: _fake_llm)
    who = USER.set({"id": "alice", "role": "member"})
    where = WORLD.set({"id": "alice-world"})
    record = study_mod.new_study({"id": "plan-1", "title": "T"}, protocol_data(), {})
    record.owner_id, record.world_id = "alice", "alice-world"
    record.evaluation = evaluation_data()
    record.interpretation = {}
    study_mod.save_study(record)
    yield tmp_path, record
    WORLD.reset(where)
    USER.reset(who)


def _await(job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        record = research_api.job_status(job_id)
        if record and record["status"] != "running":
            return record
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def _batch_record() -> dict:
    record = batches.new(protocol_data(), {"providers": ["a"], "cities": [""], "repeats": 2})
    record["owner_id"] = "alice"
    record["world_id"] = "alice-world"
    record["models"] = {"a": {"model": "test-a"}}
    record["model_fingerprints"] = {"a": "fingerprint"}
    cell = record["cells"][0]
    cell["status"] = "done"
    cell["result"] = {
        "protocol_hash": record["protocol_hash"],
        "provider": "a",
        "model": "test-a",
        "mode": "daily_brief",
        "epoch": 1,
        "sample_hash": "sample-hash",
        "model_config_hash": "fingerprint",
        "valid": True,
        "hypotheses": evaluation_data()["hypotheses"],
        "telemetry": {},
    }
    batches.save(record)
    return record


# ---------------------------------------------------------------------------
# The document
# ---------------------------------------------------------------------------


def test_the_new_routes_are_documented():
    from gaworld.apps.openapi import allowed_methods

    for path in (
        "/api/research/studies/S20261117-abcdef/audit",
        "/api/research/studies/S20261117-abcdef/manuscript",
        "/api/research/studies/S20261117-abcdef/submission",
        "/api/research/batches/B0123456789abcdef01234567/audit",
        "/api/research/batches/B0123456789abcdef01234567/manuscript",
        "/api/research/batches/B0123456789abcdef01234567/submission",
        "/api/research/audit/context",
    ):
        assert allowed_methods(path), path


def test_the_research_prefix_is_already_delegated():
    from gaworld.apps.routes import GET_ROUTES

    assert any(route.prefix == "/api/research/" for route in GET_ROUTES)


def test_the_reviewer_models_are_listed(env):
    body, status = research_api.handle_get("/api/research/audit/context")
    assert status == 200, body
    assert body["audit_provider"] == "critic"
    assert body["estimated_calls"] == 1
    assert isinstance(body["providers"], list)


# ---------------------------------------------------------------------------
# One study
# ---------------------------------------------------------------------------


def test_the_readers_answer_404_until_the_job_wrote_something(env):
    _, record = env
    for action in ("audit", "manuscript", "submission"):
        body, status = research_api.handle_get(f"/api/research/studies/{record.id}/{action}")
        assert status == 404, (action, body)


def test_the_audit_job_writes_what_the_get_reads(env):
    _, record = env
    body, status = research_api.handle_post(f"/api/research/studies/{record.id}/audit", {})
    assert status == 202, body
    job = _await(body["job_id"])
    assert job["status"] == "done", job
    result, status = research_api.handle_get(f"/api/research/studies/{record.id}/audit")
    assert status == 200
    assert result["study_id"] == record.id
    assert result["checks"]["checks"]
    # The model's severity is capped by the code: A04 was stable, so a
    # "fatal" objection is kept but comes down to "minor".
    assert result["verdict"] == "publishable_with_minor"
    assert result["severity_counts"] == {"fatal": 0, "major": 0, "minor": 1}
    assert result["objections"][0]["grounded"] is True
    assert result["objections"][0]["severity"] == "minor"
    assert result["not_checked"] == ["没有看原始日志"]
    directory = study_mod.study_dir(record.id)
    assert (directory / "audit.json").is_file()
    assert (directory / "audit.md").is_file()
    # The reader reads the file; it does not recompute it.
    stored = json.loads((directory / "audit.json").read_text(encoding="utf-8"))
    assert stored == result


def test_the_manuscript_job_writes_a_paper_the_submission_can_export(env):
    _, record = env
    body, status = research_api.handle_post(f"/api/research/studies/{record.id}/manuscript", {})
    assert status == 202, body
    job = _await(body["job_id"])
    assert job["status"] == "done", job
    paper, status = research_api.handle_get(f"/api/research/studies/{record.id}/manuscript")
    assert status == 200
    assert paper["markdown"].startswith("# ")
    assert "## 5 局限" in paper["markdown"]
    submission, status = research_api.handle_get(f"/api/research/studies/{record.id}/submission")
    assert status == 200, submission
    assert submission["filename"] == f"{record.id}-submission.md"
    assert submission["markdown"].startswith("# ")


def test_a_study_the_critique_blocked_cannot_be_exported(env):
    _, record = env
    directory = study_mod.study_dir(record.id)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "manuscript.md").write_text("# 论文\n", encoding="utf-8")
    (directory / "audit.json").write_text(
        json.dumps({"verdict": "not_publishable"}, ensure_ascii=False), encoding="utf-8"
    )
    body, status = research_api.handle_get(f"/api/research/studies/{record.id}/submission")
    assert status == 400, body
    assert "不建议发表" in body["error"]


def test_a_study_that_needs_a_revision_ships_with_a_banner(env):
    _, record = env
    directory = study_mod.study_dir(record.id)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "manuscript.md").write_text("# 论文\n", encoding="utf-8")
    (directory / "audit.json").write_text(
        json.dumps({"verdict": "major_revision"}, ensure_ascii=False), encoding="utf-8"
    )
    body, status = research_api.handle_get(f"/api/research/studies/{record.id}/submission")
    assert status == 200, body
    assert body["filename"] == f"{record.id}-submission.md"
    assert body["markdown"].startswith("> **本稿的评审判定为「需大修」。**")


def test_another_user_cannot_read_the_critique(env):
    _, record = env
    token = USER.set({"id": "bob", "role": "member"})
    try:
        body, status = research_api.handle_get(f"/api/research/studies/{record.id}/audit")
        assert status == 404, body
    finally:
        USER.reset(token)


# ---------------------------------------------------------------------------
# One batch
# ---------------------------------------------------------------------------


def test_the_batch_evaluation_has_the_shape_the_audit_and_the_manuscript_read(env):
    record = _batch_record()
    evaluation = batch_plan._batch_evaluation(record)
    row = evaluation["hypotheses"][0]
    assert set(row) >= {
        "id",
        "verdict",
        "direction",
        "mean_effect",
        "seed_ci",
        "seeds_with_data",
        "direction_only",
        "measure_label",
        "effects",
    }
    assert row["id"] == "H1"
    assert row["verdict"] == "supported"
    assert row["direction"] == "decrease"
    assert row["mean_effect"] == pytest.approx(-0.4)
    assert row["seeds_with_data"] == 1
    assert row["direction_only"] is True
    assert row["measure_label"] == "压力"


def test_the_batch_routes_read_what_the_post_wrote(env):
    record = _batch_record()
    path = f"/api/research/batches/{record['id']}"
    body, status = batches_api.handle_get(f"{path}/audit")
    assert status == 404, body
    body, status = batches_api.handle_post(f"{path}/audit", {})
    assert status == 202, body
    job = _await(body["job_id"])
    assert job["status"] == "done", job
    result, status = batches_api.handle_get(f"{path}/audit")
    assert status == 200
    assert result["batch_id"] == record["id"]
    assert result["checks"]
    assert result["verdict"] in {"publishable", "publishable_with_minor", "major_revision"}


def test_the_batch_manuscript_and_its_submission(env):
    record = _batch_record()
    path = f"/api/research/batches/{record['id']}"
    body, status = batches_api.handle_post(f"{path}/manuscript", {})
    assert status == 202, body
    job = _await(body["job_id"])
    assert job["status"] == "done", job
    paper, status = batches_api.handle_get(f"{path}/manuscript")
    assert status == 200
    assert paper["markdown"].startswith("# ")
    submission, status = batches_api.handle_get(f"{path}/submission")
    assert status == 200, submission
    assert submission["filename"] == f"{record['id']}-submission.md"
    # Two repeats are not enough evidence: the batch's own critique says so.
    assert submission["markdown"].startswith("> **本稿的评审判定为「需大修」。**")
