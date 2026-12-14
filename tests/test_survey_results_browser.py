"""Open a saved group interview through the UI. All API calls stay in the fixture."""

import pytest

from gaworld.interview.aggregate import aggregate
from gaworld.interview.schema import Answer, Question, Respondent, Transcript
from tests.test_survey_browser import survey_page as survey_page


def _session():
    questions = [
        Question("q1", "你最关心什么？", kind="choice", options=["票价", "班次"], multi=True),
        Question("q2", "你会乘坐吗？", kind="boolean", round=2),
    ]
    east = Respondent("agent", "east", "1", "东城 · 林青", demographics={"city": "east"})
    west = Respondent(
        "cohort", "west", "c001", "西城 · 学生", demographics={"city": "west"}, members=[1, 2, 3, 4], size=4
    )
    transcripts = [
        Transcript(east, [Answer("q1", choice=["票价"], reason="通勤花销")], error="连接中断"),
        Transcript(
            west,
            [
                Answer("q1", choice=["票价", "班次"], reason="赶早课"),
                Answer("q2", boolean=False, reason="站点远"),
            ],
        ),
    ]
    return {
        "id": "metro-interview",
        "title": "地铁线路调查",
        "context": "计划开通新线路。",
        "provider": "previous-model",
        "respondents": [east.to_dict(), west.to_dict()],
        "questions": [q.to_dict() for q in questions],
        "transcripts": {row.respondent.uid: row.to_dict() for row in transcripts},
        "rounds": [
            {"round": 1, "questions": ["q1"]},
            {"round": 2, "questions": ["q2"], "failures": ["东城"]},
        ],
        "analysis": aggregate(questions, transcripts),
    }


def _open_report(page, *, blocked=False):
    session = _session()
    if blocked:
        session["followup_blocked"] = True
    city = {"slug": "town", "name": "小城", "agents": [{"name": "赵宁", "ref": "1"}]}
    roster = {"groups": [city], "providers": [{"name": "current-model"}]}
    history = [{"id": f"other-{n}", "title": f"公交调查 {n}"} for n in range(4)]
    history.append(
        {"id": session["id"], "title": session["title"], "respondents": 2, "questions": 2, "rounds": 2}
    )
    page.route("**/api/interview/roster*", lambda route: route.fulfill(json=roster))
    page.route("**/api/interview/sessions", lambda route: route.fulfill(json={"sessions": history}))
    page.route("**/api/interview/sessions/metro-interview", lambda route: route.fulfill(json=session))
    page.goto("http://gaworld.test/site/dashboard/survey.html")
    page.locator("#svQuery").wait_for()
    page.locator("#svHistoryQuery").fill("地铁")
    page.locator("#svHistory [data-open-session]:visible").click()
    page.locator("#svFollowup").wait_for()
    assert session["title"] in page.locator("#svPanel h3").inner_text()
    return session


@pytest.mark.parametrize("width", [1440, 390])
def test_history_drill_down_filters_answers_without_changing_totals(survey_page, width):
    page, state = survey_page
    page.set_viewport_size({"width": width, "height": 844})
    _open_report(page)
    first = page.locator(".sv-result").first
    assert first.locator(".sv-outcome strong:visible").all_text_contents() == ["100%", "80%"]
    first.locator(".sv-breakdown summary").click()
    assert first.locator(".sv-group-grid section").count() == 2
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    first.locator("[data-sv-read]").click()
    questions = page.locator("#svAnswerQuestion")
    assert questions.input_value() == "q1"
    answers = page.locator("#svTranscripts")
    assert "通勤花销" in answers.inner_text()
    assert "连接中断" not in answers.inner_text()
    search = page.locator("#svAnswerQuery")
    search.fill("赶早课")
    assert "西城" in answers.inner_text()
    assert "林青" not in answers.inner_text()
    issues = page.locator("#svAnswerIssues")
    issues.check()
    assert not answers.inner_text()
    search.clear()
    questions.select_option("q2")
    assert "连接中断" in answers.inner_text()
    assert "站点远" not in answers.inner_text()
    issues.uncheck()
    assert "站点远" in answers.inner_text()
    assert "通勤花销" not in answers.inner_text()
    assert first.locator(".sv-outcome strong").nth(1).text_content() == "80%"
    assert state["posts"] == 0 and not state["errors"]


def _submit(page, text):
    page.locator('[data-text="0"]').fill(text)
    with page.expect_response("**/api/interview/run") as response:
        page.locator("#svRun").click()
    return response.value.request.post_data_json


def test_followup_locks_the_original_sample_and_sends_only_the_new_question(survey_page):
    page, state = survey_page
    session = _open_report(page)
    page.locator("#svFollowup").click()
    assert page.locator('#svSteps [data-step="1"]').is_disabled()
    assert page.locator("#svBasket .sv-basket-row").count() == 2
    assert page.locator("#svClearAll, [data-unpick]").count() == 0
    assert page.locator("#svProvider").input_value() == session["provider"]
    page.locator(".sv-previous summary").click()
    assert page.locator(".sv-previous li").all_text_contents() == [q["text"] for q in session["questions"]]
    question = "如何改善接驳？"
    payload = _submit(page, question)
    assert payload["session_id"] == session["id"]
    assert "respondents" not in payload
    assert [q["text"] for q in payload["questions"]] == [question]
    for key in ("title", "context", "provider"):
        assert payload[key] == session[key]
    assert state["posts"] == 1 and not state["errors"]


def test_new_interview_discards_followup_only_after_confirmation_and_starts_clean(survey_page):
    page, state = survey_page
    _open_report(page)
    page.locator("#svFollowup").click()
    prompt = page.locator('[data-text="0"]')
    prompt.fill("待确认的问题")
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#svNew").click()
    assert prompt.input_value() == "待确认的问题"
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#svNew").click()
    assert page.locator("#svBasket .sv-basket-row").count() == 0
    assert page.locator('#svSteps [data-step="3"]').is_disabled()
    page.locator('[data-uid="agent:town:1"]').check()
    page.locator("#svWriteQuestions").click()
    assert not prompt.input_value()
    for selector in ("#svTitle", "#svContext", "#svProvider"):
        assert not page.locator(selector).input_value()
    payload = _submit(page, "你喜欢什么运动？")
    assert "session_id" not in payload
    assert [item["uid"] for item in payload["respondents"]] == ["agent:town:1"]
    assert all(not payload.get(key) for key in ("title", "context", "provider"))
    assert state["posts"] == 1 and not state["errors"]


def test_other_world_allows_reading_and_export_but_blocks_both_followup_routes(survey_page):
    page, state = survey_page
    _open_report(page, blocked=True)
    assert page.locator("#svFollowup").is_disabled()
    assert page.locator('#svSteps [data-step="2"]').is_disabled()
    assert "原世界" in page.locator("#svCost").inner_text()
    page.locator('[data-sv-read="q1"]').click()
    assert "通勤花销" in page.locator("#svTranscripts").inner_text()
    report = {"filename": "metro.md", "markdown": "# 地铁线路调查", "bytes": 20}
    page.route("**/api/interview/sessions/metro-interview/export", lambda route: route.fulfill(json=report))
    with page.expect_download() as download:
        page.locator("#svDownload").click()
    assert download.value.suggested_filename == report["filename"]
    assert download.value.path().read_text(encoding="utf-8") == report["markdown"]
    page.locator("#svNew").click()
    assert page.locator("#svQuery").is_visible()
    assert state["posts"] == 0 and not state["errors"]
