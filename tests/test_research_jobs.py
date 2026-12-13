"""Planning tasks retain their outcome across refreshes and server restarts."""

from gaworld.apps import research_api
from gaworld.research import runtime, workbench


def test_finished_job_can_be_recovered_after_memory_eviction(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    job_id = runtime._new_job("plan")
    runtime._update_job(job_id, status="done", result={"plan_id": "saved-plan"}, message="完成")
    runtime._JOBS.clear()
    recovered = research_api.job_status(job_id)
    assert recovered["status"] == "done"
    assert recovered["result"] == {"plan_id": "saved-plan"}


def test_restart_marks_an_unfinished_planning_job_interrupted(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    job_id = runtime._new_job("study")
    runtime._JOBS.clear()
    recovered = research_api.job_status(job_id)
    assert recovered["status"] == "error"
    assert "中断" in recovered["message"]
    assert recovered["result"] is None


def test_persisted_jobs_respect_workspace_visibility(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    job_id = runtime._new_job("digest")
    runtime._JOBS.clear()
    monkeypatch.setattr(runtime.workspaces, "visible", lambda record: False)
    assert research_api.job_status(job_id) is None


def test_single_model_job_does_not_invent_progress_based_eta(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    job_id = runtime._new_job("plan")
    runtime._update_job(job_id, progress=0.1)
    runtime._JOBS[job_id]["_timing"]._started -= 60
    assert research_api.job_status(job_id)["remaining_seconds"] is None


def test_repeated_submission_id_reuses_job_without_another_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    workers = []
    monkeypatch.setattr(runtime, "_run_in_background", lambda job_id, work: workers.append(job_id))
    payload = {"text": "a research question", "request_id": "same-submission-123"}
    first = research_api.start_digest(payload)
    second = research_api.start_digest(payload)
    assert first["job_id"] == second["job_id"]
    assert workers == [first["job_id"]]
    runtime._JOBS.clear()
    assert research_api.start_digest(payload)["job_id"] == first["job_id"]
    assert workers == [first["job_id"]]


def test_digest_task_keeps_source_material_for_refresh_recovery(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    monkeypatch.setattr(
        runtime,
        "_llm",
        lambda *args: (
            lambda prompt: json.dumps(
                {
                    "title": "paper",
                    "paper_digest": {"theory": "mechanism"},
                    "research_questions": ["why?"],
                    "hypotheses": ["H1"],
                }
            )
        ),
    )
    workers = []
    monkeypatch.setattr(runtime, "_run_in_background", lambda jid, work: workers.append(work))
    research_api.start_digest({"text": "original paper material", "title": "paper"})
    result = workers[0](lambda *args: None)
    assert result["source"]["text"] == "original paper material"
    assert result["source"]["kind"] == "paper"


def test_context_recovery_accepts_dashboard_parse_qs_shape(tmp_path, monkeypatch):
    from urllib.parse import parse_qs

    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    jid, _ = runtime._claim_job("digest", {"request_id": "recover-with-query"})
    runtime._update_job(jid, status="done", result={"title": "paper"})
    monkeypatch.setattr(runtime, "_providers", list)
    result, status = research_api.handle_get(
        "/api/research/context", parse_qs("request_id=recover-with-query")
    )
    assert status == 200
    assert [record["id"] for record in result["jobs"]] == [jid]


def test_submission_identity_is_bound_to_input_after_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    workers = []
    monkeypatch.setattr(runtime, "_run_in_background", lambda jid, work: workers.append(jid))
    for endpoint in ("digest", "analyze"):
        url = "/api/research/" + endpoint
        payload = {"text": "a research question", "request_id": "recover-" + endpoint}
        body, code = research_api.handle_post(url, payload)
        assert code == 202
        runtime._JOBS.clear()
        retry, code = research_api.handle_post(url, {**payload, "text": " a research question "})
        assert code == 202 and retry["job_id"] == body["job_id"]
        conflict, code = research_api.handle_post(url, {**payload, "text": "a different question"})
        assert code == 409, conflict
        assert "request_id" in conflict["error"]
        assert not any("hash" in key for key in research_api.job_status(body["job_id"]))
    assert len(workers) == 2


def test_context_only_checks_matching_jobs_and_caps_the_work(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    monkeypatch.setattr(runtime, "_providers", list)
    ids = []
    for index in range(16):
        jid = runtime._new_job("plan", f"submission-{index}")
        runtime._update_job(jid, status="done", result={"plan_id": str(index)})
        ids.append(jid)
    checked = []
    original = runtime.job_status

    def tracked(job_id):
        checked.append(job_id)
        return original(job_id)

    monkeypatch.setattr(runtime, "job_status", tracked)
    jobs = runtime.context("submission-2")["jobs"]
    assert [j["id"] for j in jobs] == [ids[2]]
    assert set(checked) <= {ids[2]}
    checked.clear()
    assert [j["id"] for j in runtime.context()["jobs"]] == ids[::-1][:10]
    assert len(checked) <= 10


def test_same_request_in_memory_does_not_scan_stored_paper_text(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    first = runtime._claim_job("plan", {"request_id": "local-request"})
    scans = []
    monkeypatch.setattr(runtime.job_store, "recent", lambda: scans.append(True) or [])
    assert runtime._claim_job("plan", {"request_id": "local-request"}) == (first[0], False)
    assert scans == []


def test_job_history_does_not_retain_paper_payloads(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    job_id = runtime._new_job("digest")
    runtime._update_job(job_id, status="done", result={"source": {"text": "full manuscript"}})
    runtime._JOBS.clear()
    summary = runtime.job_store.recent()[0]
    assert "result" not in summary
    assert runtime.job_status(job_id)["result"]["source"]["text"] == "full manuscript"


def test_failed_reservation_can_retry_same_request_without_phantom_job(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    payload = {"text": "research question", "request_id": "retry-storage"}
    workers = []
    monkeypatch.setattr(runtime, "_run_in_background", lambda jid, work: workers.append(jid))

    def fail(record):
        raise OSError("job store full")

    with monkeypatch.context() as patch:
        patch.setattr(runtime.job_store, "save", fail)
        body, code = research_api.handle_post("/api/research/analyze", payload)
        assert code == 503 and body.get("error")
        assert not workers and not runtime._JOBS
    body, code = research_api.handle_post("/api/research/analyze", payload)
    assert code == 202 and workers == [body["job_id"]]


def test_failed_event_log_cannot_keep_completed_job_running(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_JOBS", {})
    jid = runtime._new_job("run")
    runtime._update_job(jid, _event_log=str(tmp_path / "events.log"))
    (tmp_path / "events.log").unlink()
    (tmp_path / "events.log").mkdir()
    runtime._update_job(jid, status="done", message="完成", result={"stage": "reported"})
    job = runtime.job_status(jid)
    assert job["status"] == "done"
    assert job["event_log_unavailable"] is True


def test_planning_contract_describes_conflicts_and_failed_reservations():
    from gaworld.apps.openapi import spec

    paths = spec()["paths"]
    for endpoint in ("digest", "analyze", "studies"):
        responses = paths["/api/research/" + endpoint]["post"]["responses"]
        assert {"202", "400", "409", "503"} <= responses.keys()
