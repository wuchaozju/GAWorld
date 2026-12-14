"""The critique and the manuscript are reachable over HTTP and documented."""

from __future__ import annotations

import json
import time

import pytest

from gaworld.accounts.context import USER, WORLD
from gaworld.apps import research_api
from gaworld.apps import research_batches_api as batches_api
from gaworld.research import batch_plan, batches, runtime, workbench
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
    monkeypatch.setattr(runtime, "_repo_root", lambda: str(tmp_path))
    monkeypatch.setattr(
        runtime,
        "_base_config",
        lambda: {"research_workbench": {"audit_provider": "critic"}},
    )
    monkeypatch.setattr(runtime, "_llm", lambda provider, max_tokens: _fake_llm)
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
    assert paper["study_id"] == record.id
    assert paper["verdict"] == job["result"]["verdict"] == "publishable_with_minor"
    assert paper["warnings"] == job["result"]["warnings"]
    assert paper["submission_ready"] is True
    assert not paper["submission_blocked_reason"]
    assert paper["markdown"].startswith("# ")
    assert "## 5 局限" in paper["markdown"]
    submission, status = research_api.handle_get(f"/api/research/studies/{record.id}/submission")
    assert status == 200, submission
    assert submission["filename"] == f"{record.id}-submission.md"
    assert submission["markdown"].startswith("# ")


def test_drafting_waits_for_the_study_and_shares_only_the_current_running_job(env, monkeypatch):
    _, record = env
    path = f"/api/research/studies/{record.id}/manuscript"
    monkeypatch.setattr(runtime, "_JOBS", {})
    launched = []
    monkeypatch.setattr(runtime, "_run_in_background", lambda job_id, work: launched.append(job_id))
    monkeypatch.setattr(runtime, "_is_live", lambda _: True)
    assert research_api.handle_post(path, {})[1] == 409
    assert not launched
    monkeypatch.setattr(runtime, "_is_live", lambda _: False)
    first = research_api.handle_post(path, {})[0]["job_id"]
    assert research_api.handle_post(path, {})[0]["job_id"] == first
    assert launched == [first]
    record.attempt += 1
    study_mod.save_study(record)
    second = research_api.handle_post(path, {})[0]["job_id"]
    assert second != first
    runtime._update_job(second, status="done")
    assert research_api.handle_post(path, {})[0]["job_id"] != second
    assert len(launched) == 3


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
    draft, status = research_api.handle_get(f"/api/research/studies/{record.id}/manuscript")
    assert status == 200 and draft["markdown"] == "# 论文\n"
    assert draft["verdict"] == "not_publishable"
    assert draft["warnings"] == {}
    assert draft["submission_ready"] is False
    assert draft["submission_blocked_reason"] == body["error"]


@pytest.mark.parametrize("invalid_review", [None, [], {"verdict": ["publishable"]}])
def test_a_saved_draft_retains_warnings_without_a_valid_review(env, monkeypatch, invalid_review):
    _, record = env
    path = f"/api/research/studies/{record.id}"

    def writer(prompt):
        if "审稿人" in prompt:
            return _fake_llm(prompt)
        return json.dumps({"abstract": "待核实 {{H9.mean}}"})

    monkeypatch.setattr(runtime, "_llm", lambda *args: writer)
    body, status = research_api.handle_post(f"{path}/manuscript", {})
    assert status == 202
    job = _await(body["job_id"])
    assert job["status"] == "done"
    audit_file = study_mod.study_dir(record.id) / "audit.json"
    if invalid_review is None:
        audit_file.unlink()
    else:
        audit_file.write_text(json.dumps(invalid_review), encoding="utf-8")
    draft, status = research_api.handle_get(f"{path}/manuscript")
    assert status == 200 and draft["markdown"] == job["result"]["markdown"]
    assert draft["warnings"]["unresolved_tokens"] == ["H9.mean"]
    assert draft["verdict"] == job["result"]["verdict"]
    assert draft["submission_ready"] is False
    error, status = research_api.handle_get(f"{path}/submission")
    assert status == (404 if invalid_review is None else 400)
    assert draft["submission_blocked_reason"] == error["error"]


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
    assert paper["batch_id"] == record["id"]
    assert paper["verdict"] == "major_revision"
    assert paper["submission_ready"] is True
    assert paper["markdown"].startswith("# ")
    submission, status = batches_api.handle_get(f"{path}/submission")
    assert status == 200, submission
    assert submission["filename"] == f"{record['id']}-submission.md"
    # Two repeats are not enough evidence: the batch's own critique says so.
    assert submission["markdown"].startswith("> **本稿的评审判定为「需大修」。**")


def test_reset_retires_paper_review_and_submission_even_after_identical_rerun(env):
    _, record = env
    path = f"/api/research/studies/{record.id}"
    body, status = research_api.handle_post(f"{path}/manuscript", {})
    assert status == 202 and _await(body["job_id"])["status"] == "done"
    assert research_api.handle_post(f"{path}/reset", {})[1] == 200
    for action in ("audit", "manuscript", "submission"):
        assert research_api.handle_get(f"{path}/{action}")[1] == 404
    again = study_mod.load_study(record.id)
    again.evaluation = record.evaluation
    again.set_stage("reported")
    study_mod.save_study(again)
    assert research_api.handle_get(f"{path}/submission")[1] == 404


def test_batch_comparison_change_retires_old_paper_and_review(env):
    record = _batch_record()
    path = f"/api/research/batches/{record['id']}"
    body, status = batches_api.handle_post(f"{path}/manuscript", {})
    assert status == 202 and _await(body["job_id"])["status"] == "done"
    record["cells"][0]["result"]["hypotheses"][0]["mean_effect"] = 1.0
    batches.save(record)
    for action in ("audit", "manuscript", "submission"):
        assert batches_api.handle_get(f"{path}/{action}")[1] == 404


@pytest.mark.parametrize("action", ["audit", "manuscript"])
def test_unscored_study_does_not_start_paid_review(env, action):
    _, record = env
    record.evaluation = {}
    study_mod.save_study(record)
    body, status = research_api.handle_post(f"/api/research/studies/{record.id}/{action}", {})
    assert status == 400, body


def test_deleted_study_cannot_be_recreated_by_an_inflight_review(env, monkeypatch):
    _, record = env
    path = f"/api/research/studies/{record.id}"
    directory = study_mod.study_dir(record.id)

    def delete_during_review(prompt):
        assert research_api.handle_post(f"{path}/delete", {})[1] == 200
        return _fake_llm(prompt)

    monkeypatch.setattr(runtime, "_llm", lambda *args: delete_during_review)
    body, status = research_api.handle_post(f"{path}/audit", {})
    assert status == 202
    assert _await(body["job_id"])["status"] == "error"
    assert not directory.exists()


def test_review_job_is_never_shown_as_simulation_progress(env):
    _, record = env
    record.set_stage("reported")
    study_mod.save_study(record)
    job_id = runtime._new_job("run")
    runtime._update_job(job_id, study_id=record.id, status="done")
    body, status = research_api.handle_post(f"/api/research/studies/{record.id}/audit", {})
    assert status == 202 and _await(body["job_id"])["status"] == "done"
    assert research_api.study_detail(record.id)["run_status"]["id"] == job_id


def test_late_manuscript_cannot_publish_against_new_batch_cells(env, monkeypatch):
    record = _batch_record()
    path = f"/api/research/batches/{record['id']}"

    def change_during_writing(prompt):
        if "审稿人" not in prompt:
            record["cells"][0]["status"] = "failed"
            batches.save(record)
        return _fake_llm(prompt)

    monkeypatch.setattr(runtime, "_llm", lambda *args: change_during_writing)
    body, status = batches_api.handle_post(f"{path}/manuscript", {})
    assert status == 202
    assert _await(body["job_id"])["status"] == "error"
    assert batches_api.handle_get(f"{path}/manuscript")[1] == 404


def test_submission_requires_the_matching_review_and_intact_text(env):
    _, record = env
    path = f"/api/research/studies/{record.id}"
    body, status = research_api.handle_post(f"{path}/manuscript", {})
    assert status == 202 and _await(body["job_id"])["status"] == "done"
    directory = study_mod.study_dir(record.id)
    audit_file = directory / "audit.json"
    original = audit_file.read_text(encoding="utf-8")
    audit_file.write_text(json.dumps({**json.loads(original), "verdict": "publishable"}), encoding="utf-8")
    error, status = research_api.handle_get(f"{path}/submission")
    assert status == 400
    draft, status = research_api.handle_get(f"{path}/manuscript")
    assert status == 200
    assert draft["verdict"] == json.loads(original)["verdict"]
    assert draft["submission_ready"] is False
    assert draft["submission_blocked_reason"] == error["error"]
    audit_file.write_text(original, encoding="utf-8")
    (directory / "manuscript.md").write_text("# different draft", encoding="utf-8")
    assert research_api.handle_get(f"{path}/manuscript")[1] == 400
    assert research_api.handle_get(f"{path}/submission")[1] == 400


@pytest.mark.parametrize("action", ["audit", "manuscript"])
def test_batch_review_needs_a_completed_cell(env, action):
    record = _batch_record()
    record["cells"][0]["status"] = "failed"
    batches.save(record)
    path = f"/api/research/batches/{record['id']}/{action}"
    assert batches_api.handle_post(path, {})[1] == 400


def test_unversioned_legacy_review_does_not_survive_reset(env):
    _, record = env
    directory = study_mod.study_dir(record.id)
    (directory / "manuscript.md").write_text("# paper", encoding="utf-8")
    (directory / "audit.json").write_text('{"verdict":"publishable"}', encoding="utf-8")
    path = f"/api/research/studies/{record.id}"
    assert research_api.handle_get(path + "/submission")[1] == 200
    assert research_api.handle_post(path + "/reset", {})[1] == 200
    assert research_api.handle_get(path + "/submission")[1] == 404
