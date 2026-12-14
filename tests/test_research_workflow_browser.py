"""Exercise the workbench with isolated study and batch responses, without model calls."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://gaworld.test/site/dashboard/research.html"


@pytest.fixture(scope="module")
def chromium():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def workbench(chromium):
    page = chromium.new_page(reduced_motion="reduce", viewport={"width": 1440, "height": 900})
    page.set_default_timeout(4000)
    writes, errors = [], []
    plan = {
        "id": "P1",
        "title": "租金补贴",
        "kind": "idea",
        "material": "原始问题",
        "recommended_design": 0,
        "designs": [
            {"name": "直接对照", "population": "50 人", "timeline": "14 天", "measures": [{"name": "压力"}]},
            {"name": "比较力度", "population": "100 人", "timeline": "28 天", "weaknesses": "需增加重复次数"},
        ],
    }
    study = {
        "id": "S1",
        "title": "补贴影响",
        "plan_id": "P1",
        "stage": "reported",
        "protocol": {"sample": {}, "conditions": [{"id": "control"}, {"id": "treatment"}]},
        "evaluation": {"hypotheses": [{"id": "H1", "verdict": "inconclusive"}]},
    }
    other = {"id": "S2", "title": "通勤时间", "stage": "protocol", "protocol": {"sample": {}}}
    other["preflight"] = {"ok": True}
    batch = {
        "id": "B1",
        "title": "跨城比较",
        "source_study_id": "S1",
        "status": "done",
        "cells": [],
        "matrix": {"providers": ["alpha"], "cities": ["a"], "repeats": 3},
        "protocol": {},
        "comparison": {"counts": {}},
    }
    studies = [other, study]
    providers = [{"name": "alpha"}, {"name": "beta"}]
    fixtures = {
        "context": {"plans": [plan], "studies": studies, "providers": providers},
        "plans": {"plans": [plan]},
        "plans/P1": plan,
        "studies": {"studies": studies},
        "studies/S1": study,
        "studies/S2": other,
        "batches/context": {"providers": providers, "max_cells": 10},
        "batches": {"batches": [batch]},
        "batches/B1": batch,
        "jobs/plan": {"status": "done", "result": {"plan_id": "P1"}},
        "jobs/compile": {"status": "done", "result": {"study_id": "S1"}},
    }

    def serve(route):
        path = urlsplit(route.request.url).path
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path.startswith("/api/"):
            key = path.removeprefix("/api/research/")
            if route.request.method == "POST":
                writes.append((key, route.request.post_data_json))
                return route.fulfill(json={"job_id": "plan" if key == "analyze" else "compile"})
            return route.fulfill(json=fixtures.get(key, {}))
        if path.startswith("/terminal/"):
            path = "/site" + path
        asset = (ROOT / path.lstrip("/")).resolve()
        if asset.is_relative_to(ROOT) and asset.is_file():
            return route.fulfill(path=asset)
        return route.abort()

    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.route("**/*", serve)
    yield page, writes
    page.close()
    assert not errors


@pytest.mark.parametrize(("width", "variant"), [(390, "dashboard"), (1440, "dashboard"), (1280, "terminal")])
def test_design_choice_survives_reload_and_selects_the_right_study_for_review(workbench, width, variant):
    page, writes = workbench
    page.set_viewport_size({"width": width, "height": 900})
    url = BASE.replace("dashboard", variant)
    page.goto(url)
    page.wait_for_selector("#rwRun:enabled")
    assert page.locator("#rwRun").evaluate("el => el.getBoundingClientRect().bottom <= innerHeight")
    assert page.locator("#rwBatchPanel").is_hidden()
    assert page.locator('[data-step="study"]').is_disabled()
    page.locator('[data-example="rent"]').click()
    material = page.locator("#rwText").input_value()
    assert "补贴" in material and not writes
    page.locator("#rwRun").click()
    page.wait_for_url(url + "?plan_id=P1")
    assert writes[0][0] == "analyze" and writes[0][1]["text"] == material
    assert page.locator("#rwForm").is_hidden()
    assert "50 人" in page.locator(".rw-design-tab").first.inner_text()
    assert "28 天" in page.locator(".rw-design-tab").last.inner_text()
    page.locator(".rw-design-tab").last.press("Enter")
    page.wait_for_url(url + "?plan_id=P1&design=2")
    assert page.locator(".rw-design-tab").last.evaluate("el => document.activeElement === el")
    page.locator('[data-step="material"]').click()
    assert page.locator("#rwText").input_value() == material
    page.locator('[data-step="plan"]').click()
    page.reload()
    page.wait_for_selector('.rw-design-tab[data-index="1"][aria-pressed="true"]')
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#rwCompileProvider").select_option("beta")
    page.locator("#rwToStudy").click()
    page.wait_for_url(url + "?study_id=S1")
    method, body = writes[1]
    assert method == "studies" and body["design_index"] == 1 and body["plan_id"] == "P1"
    assert body["provider"] == "beta" and body["autopilot"] is False
    assert page.locator("#rwResult").is_hidden()
    page.locator('[data-step="review"]').click()
    page.wait_for_url(url + "?tab=manuscript&manuscript_study=S1")
    assert page.locator("#rwManuscriptStudy").input_value() == "S1"
    assert len(writes) == 2


@pytest.mark.parametrize(("width", "variant"), [(390, "dashboard"), (1440, "dashboard"), (1280, "terminal")])
def test_finished_study_drafts_once_and_keeps_the_review_gate(workbench, width, variant):
    page, writes = workbench
    page.set_viewport_size({"width": width, "height": 900})
    url = BASE.replace("dashboard", variant)
    paper = {
        "study_id": "S1",
        "markdown": "# 补贴影响\n\n## 摘要\n\n模拟居民的压力。\n\n```json\n" + "x" * 300 + "\n```",
        "submission_ready": False,
        "submission_blocked_reason": "评审判定为不建议发表",
        "warnings": {"unresolved_tokens": ["H9.mean"]},
    }
    audit = {
        "checks": {"checks": [{"id": "A01", "label": "证据不足", "severity": "fatal"}]},
        "verdict": "not_publishable",
    }

    def artifact(route):
        if route.request.method == "POST":
            return route.fallback()
        if not writes:
            return route.fulfill(status=404, json={"error": "尚未生成"})
        return route.fulfill(json=paper if route.request.url.endswith("/manuscript") else audit)

    page.route("**/studies/S1/{manuscript,audit}", artifact)
    page.goto(url + "?study_id=S1")
    if width == 1440:
        # A completed review restored on entry must not consume the click to write.
        page.route("**/jobs/review", lambda route: route.fulfill(json={"status": "done"}))
        page.evaluate("""localStorage.setItem('gaworld.research.audit:S1',
            JSON.stringify({id:'review',kind:'audit'}))""")
    page.locator("#rwDraftStudy").click()
    page.wait_for_url(url + "?tab=manuscript&manuscript_study=S1")
    page.locator("#rwManuscriptBody h2").wait_for()
    assert writes == [("studies/S1/manuscript", {})]
    assert "模拟居民" in page.locator("#rwManuscriptBody").inner_text()
    assert "H9.mean" in page.locator("#rwPaneManuscript").inner_text()
    assert "证据不足" in page.locator("#rwAuditChecks").text_content()
    assert "不建议发表" in page.locator("#rwPaneManuscript").inner_text()
    assert page.locator("#rwSubmissionExport").is_disabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    with page.expect_download() as download:
        page.locator("#rwDraftDownload").click()
    assert download.value.suggested_filename == "S1-draft.md"
    text = download.value.path().read_text(encoding="utf-8")
    assert "粗稿" in text and paper["markdown"] in text
    page.goto(url + "?study_id=S1")
    page.locator("#rwDraftStudy").click()
    page.locator("#rwManuscriptBody h2").wait_for()
    assert len(writes) == 1
    page.evaluate("setLocale('en', false)")
    assert page.locator("#rwManuscriptRun").inner_text() == "Regenerate draft"
    assert page.locator("#rwDraftDownload").inner_text() == "Download draft (Markdown)"


def test_draft_recovers_a_running_job_and_does_not_overwrite_on_read_failure(workbench):
    page, writes = workbench
    page.route("**/studies/S1/audit", lambda route: route.fulfill(status=404, json={}))

    def fail_read(route):
        if route.request.method == "POST":
            return route.fallback()
        return route.fulfill(status=503, json={"error": "读取失败"})

    page.route("**/studies/S1/manuscript", fail_read)
    page.goto(BASE + "?study_id=S1")
    page.locator("#rwDraftStudy").click()
    page.locator("#rwManuscriptProgress.is-error").wait_for()
    assert "读取失败" in page.locator("#rwManuscriptProgress").inner_text()
    page.unroute("**/studies/S1/manuscript")
    page.route("**/studies/S1/manuscript", lambda route: route.fulfill(status=404, json={}))
    page.route(
        "**/jobs/paper", lambda route: route.fulfill(json={"status": "running", "message": "正在写作"})
    )
    page.evaluate("""localStorage.setItem('gaworld.research.manuscript:S1',
        JSON.stringify({id:'paper',kind:'manuscript'}))""")
    page.goto(BASE + "?study_id=S1")
    page.locator("#rwDraftStudy").click()
    page.get_by_text("正在写作", exact=True).wait_for()
    assert page.locator("#rwManuscriptRun").is_disabled()
    page.reload()
    page.get_by_text("正在写作", exact=True).wait_for()
    assert page.locator("#rwManuscriptStudy").input_value() == "S1"
    assert not writes


def test_unavailable_manuscript_link_never_opens_the_first_other_study(workbench):
    page, writes = workbench
    url = BASE + "?tab=manuscript&manuscript_study=S2"
    page.goto(url)
    page.locator("#rwManuscriptStudy option[disabled]").wait_for(state="attached")
    assert page.url == url
    assert page.locator("#rwManuscriptStudy").input_value() == ""
    assert page.locator("#rwManuscriptRun").is_disabled()
    page.locator("#rwManuscriptStudy").select_option("S1")
    page.wait_for_url(BASE + "?tab=manuscript&manuscript_study=S1")
    page.locator("#rwManuscriptRun:enabled").wait_for()
    assert not writes


def test_view_existing_draft_never_regenerates_a_draft_invalidated_elsewhere(workbench):
    page, writes = workbench
    page.route(
        "**/studies/S1/manuscript",
        lambda route: route.fulfill(json={"study_id": "S1", "markdown": "# 补贴影响"}),
        times=1,
    )
    page.goto(BASE + "?study_id=S1")
    page.locator("#rwReviewStudy").click()
    page.locator("#rwManuscriptBody h2").wait_for()
    page.locator("#rwTabPlan").click()
    page.route("**/studies/S1/manuscript", lambda route: route.fulfill(status=404, json={}), times=1)
    page.get_by_role("button", name="查看论文粗稿").click()
    page.get_by_text("这项研究还没有论文粗稿。", exact=True).wait_for()
    assert page.locator("#rwDraftCard").is_hidden()
    assert not writes


@pytest.mark.parametrize(("stage", "live"), [("protocol", False), ("evaluated", True), ("error", False)])
def test_unfinished_study_has_no_draft_shortcut(workbench, stage, live):
    page, writes = workbench
    record = {
        "id": "S1",
        "stage": stage,
        "live": live,
        "protocol": {},
        "evaluation": {"hypotheses": [{"id": "H1"}]},
    }
    page.route("**/studies/S1", lambda route: route.fulfill(json=record))
    page.goto(BASE + "?study_id=S1")
    page.locator("#rwDownloadStudy").wait_for()
    assert not page.locator("#rwDraftStudy").count()
    assert not writes


def test_type_filters_batch_link_and_matrix_validation(workbench):
    page, writes = workbench
    page.goto(BASE)
    page.locator('#rwHistoryTypes [data-kind="batch"]').click()
    page.locator("[data-batch=B1]").click()
    page.wait_for_url(BASE + "?batch_id=B1")
    assert page.locator("#rwBatchForm").is_hidden()
    assert page.locator("#rwHistoryCount").inner_text() == "找到 1 条记录"
    page.reload()
    page.locator("#rwBatchViewer .rb-batch-head").wait_for()
    assert page.locator("[data-batch=B1]").evaluate("el => el.classList.contains('is-active')")
    page.locator("#rwBatchSource").click()
    page.wait_for_url(BASE + "?study_id=S1")
    page.locator('#rwHistoryTypes [data-kind="study"]').click()
    page.locator("#rwHistoryStatus").select_option("done")
    assert page.locator("#rwStudies [data-id]").count() == 1
    page.locator("[data-id=S1]").click()
    page.wait_for_url(BASE + "?study_id=S1")
    assert page.locator("#rwBatchPanel").is_hidden()
    page.locator("#rwCreateBatch").click()
    page.locator("#rbRepeats").fill("4")
    assert "8 " in page.locator("#rbPreview").inner_text()
    page.locator('[name="rbModel"]').first.uncheck()
    assert page.locator("#rbCreate").is_disabled()
    page.locator('[name="rbModel"]').first.check()
    page.locator("#rbRepeats").fill("11")
    assert page.locator("#rbCreate").is_disabled()
    page.locator("#rbRepeats").fill("2")
    assert page.locator("#rbCreate").is_enabled()
    page.evaluate("setLocale('en', false)")
    assert page.locator("#rbRepeats").input_value() == "2"
    assert "4 " in page.locator("#rbPreview").inner_text()
    assert not writes


def test_slow_response_and_unsaved_editor_cannot_replace_new_selection(workbench):
    page, writes = workbench
    held = []
    page.route("**/api/research/plans/P1", lambda route: held.append(route))
    page.goto(BASE)
    page.locator("#rwText").fill("未提交的想法")
    with page.expect_request("**/api/research/plans/P1"):
        page.locator("[data-id=P1]").click()
    page.locator("[data-id=S2]").click()
    page.wait_for_url(BASE + "?study_id=S2")
    with page.expect_response("**/api/research/plans/P1"):
        held.pop().fulfill(json={"id": "P1", "title": "迟到的方案"})
    page.unroute("**/api/research/plans/P1")
    page.locator("#rwEditProtocol").click()
    page.locator('#rwProtocolEditor [data-field="title"]').fill("暂未保存")
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("[data-id=P1]").click()
    page.wait_for_function("document.querySelector('#rwProgress').textContent === ''")
    assert page.url.endswith("study_id=S2")
    assert page.locator('#rwProtocolEditor [data-field="title"]').input_value() == "暂未保存"
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("[data-id=P1]").click()
    page.wait_for_url(BASE + "?plan_id=P1")
    assert page.locator("#rwStudy").is_hidden()
    assert page.locator('[data-step="study"]').is_disabled()
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#rwReuseMaterial").click()
    page.locator('[data-step="material"]').click()
    assert page.locator("#rwText").input_value() == "未提交的想法"
    assert not writes


def test_language_change_preserves_edits_and_approval_gate(workbench):
    page, writes = workbench
    page.goto(BASE + "?study_id=S2")
    page.locator("#rwApprove").wait_for()
    assert page.locator("#rwApprove").is_enabled()
    page.locator("#rwKnobDays").fill("23")
    page.evaluate("setLocale('en', false)")
    assert page.locator("#rwKnobDays").input_value() == "23"
    assert page.locator("#rwApproveRun").is_disabled()
    assert page.locator("#rwApprove").is_disabled()
    assert not writes


def test_deleting_selected_record_returns_to_draft_without_orphaned_links(workbench):
    page, writes = workbench
    page.goto(BASE)
    page.locator("#rwText").fill("保留研究草稿")
    page.locator("[data-id=P1]").click()
    page.locator(".rw-design-tab").last.click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#rwDelete").click()
    page.wait_for_url(BASE)
    assert page.locator("#rwText").input_value() == "保留研究草稿"
    assert page.locator('[data-step="plan"]').is_disabled()
    assert writes == [("delete", {"plan_id": "P1"})]
