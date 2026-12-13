"""Survey pages reconnect to the same paid job after gateway errors and reloads."""

import mimetypes
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
JOB_ID = "round-12345678"


@pytest.fixture
def survey_page():
    playwright = pytest.importorskip("playwright.sync_api")
    state = {"active": False, "mode": "running", "posts": 0, "polls": 0, "errors": [], "lose_post": False}
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.on("pageerror", lambda error: state["errors"].append(str(error)))

            def serve(route):
                request = route.request
                path = urlsplit(request.url).path
                if path.startswith("/api/"):
                    data = {}
                    if path == "/api/worlds":
                        data = {"mode": "accounts", "current": None}
                    elif path == "/api/interview/roster":
                        data = {"cities": [], "groups": [], "providers": []}
                    elif path == "/api/interview/jobs":
                        data = {"jobs": [{"id": JOB_ID, "status": "running"}] if state["active"] else []}
                    elif path == "/api/interview/run":
                        state["posts"] += 1
                        state["active"] = True
                        if state["lose_post"]:
                            return route.abort("connectionrefused")
                        data = {"job_id": JOB_ID, "plan": {"calls": 1}}
                    elif path == "/api/interview/jobs/" + JOB_ID:
                        state["polls"] += 1
                        if state["mode"] == "outage":
                            return route.fulfill(status=502, content_type="text/html", body="Bad Gateway")
                        if state["mode"] == "offline":
                            return route.abort("connectionrefused")
                        if state["mode"] == "done":
                            data = {"status": "done", "result": {"session_id": "saved-survey"}}
                        else:
                            data = {"status": "running", "progress": 0.4, "message": "Answering 4/10"}
                    elif path == "/api/interview/sessions/saved-survey":
                        data = {
                            "id": "saved-survey",
                            "title": "Recovered survey",
                            "respondents": [],
                            "rounds": [],
                        }
                    return route.fulfill(json=data)
                file = (ROOT / path.lstrip("/")).resolve()
                if file.is_relative_to(ROOT) and file.is_file():
                    return route.fulfill(
                        body=file.read_bytes(),
                        content_type=mimetypes.guess_type(file.name)[0] or "application/octet-stream",
                    )
                return route.abort()

            page.route("**/*", serve)
            yield page, state
        finally:
            browser.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_survey_reconnects_and_resumes_without_resubmitting(survey_page, width):
    page, state = survey_page
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto("http://gaworld.test/site/dashboard/survey.html")
    page.wait_for_function("window.__gaworldSurvey && !window.__gaworldSurvey.state.busy")
    page.evaluate("""() => {
      const app = window.__gaworldSurvey;
      app.state.step = 2;
      app.state.picked = {'agent::1': {uid:'agent::1',kind:'agent',city:'',ref:'1',label:'Test resident'}};
      app.state.draft[0].text = 'Do you agree?';
      app.render();
    }""")
    page.locator("#svRun").click()
    page.wait_for_function("document.getElementById('svProgress').textContent.includes('4/10')")
    assert state["posts"] == 1
    state["mode"] = "outage"
    page.wait_for_function("document.getElementById('svProgress').textContent.includes('请勿重复提交')")
    assert page.locator("#svRun").is_disabled()
    assert page.evaluate("window.__gaworldSurvey.state.busy")
    assert "interview_job=" + JOB_ID in page.url
    state["mode"] = "running"
    page.reload()
    page.wait_for_function("document.getElementById('svProgress').textContent.includes('4/10')")
    assert page.evaluate("window.__gaworldSurvey.state.busy")
    state["mode"] = "offline"
    page.wait_for_function("document.getElementById('svProgress').textContent.includes('请勿重复提交')")
    assert page.evaluate("window.__gaworldSurvey.state.busy")
    state["mode"] = "done"
    page.wait_for_function("window.__gaworldSurvey.state.sessionId === 'saved-survey'")
    assert state["posts"] == 1
    assert "interview_job=" not in page.url
    assert page.evaluate("sessionStorage.length") == 0
    assert not page.evaluate("window.__gaworldSurvey.state.busy")
    assert page.locator("#svPanel").inner_text().find("Recovered survey") >= 0
    page.get_by_role("button", name="编写追问").click()
    assert page.get_by_role("button", name="向原受访者发送追问").is_visible()
    assert state["posts"] == 1
    assert state["errors"] == []


def test_survey_discovers_an_active_job_when_post_response_was_lost(survey_page):
    page, state = survey_page
    state["active"] = True
    page.goto("http://gaworld.test/site/dashboard/survey.html")
    page.wait_for_function("document.getElementById('svProgress').textContent.includes('4/10')")
    assert state["posts"] == 0
    assert page.evaluate("window.__gaworldSurvey.state.busy")
    assert "interview_job=" + JOB_ID in page.url
    assert state["errors"] == []


def test_lost_submission_response_recovers_without_replaying_post(survey_page):
    page, state = survey_page
    state["lose_post"] = True
    page.goto("http://gaworld.test/site/dashboard/survey.html")
    page.wait_for_function("window.__gaworldSurvey && !window.__gaworldSurvey.state.busy")
    page.evaluate("""() => {
      const app = window.__gaworldSurvey;
      app.state.step = 2;
      app.state.picked = {'agent::1': {uid:'agent::1',kind:'agent',city:'',ref:'1',label:'Test resident'}};
      app.state.draft[0].text = 'Do you agree?';
      app.render();
    }""")
    page.locator("#svRun").click()
    page.wait_for_function("document.getElementById('svProgress').textContent.includes('4/10')")
    assert state["posts"] == 1
    assert page.locator("#svRun").is_disabled()
    assert page.evaluate("window.__gaworldSurvey.state.busy")
    assert state["errors"] == []


def test_mobile_selection_advances_from_collapsed_city(survey_page):
    page, state = survey_page
    group = {"slug": "town", "name": "小城", "agents": [{"ref": "1", "name": "林青"}]}
    page.route("**/api/interview/roster*", lambda route: route.fulfill(json={"groups": [group]}))
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("http://gaworld.test/site/dashboard/survey.html")
    city = page.locator(".sv-city")
    city.locator("summary").wait_for()
    assert not city.evaluate("el => el.open")
    city.locator("summary").click()
    city.locator("input[data-uid]").check()
    assert "1 人" in page.locator("#svSelectedCount").inner_text()
    page.locator("#svSelectedCount").click()
    assert page.evaluate("document.activeElement.id") == "svBasket"
    page.get_by_role("button", name="编写采访问题").click()
    assert page.locator("#svPanel h3").first.inner_text().startswith("2")
    assert state["posts"] == 0


def test_expanding_one_city_respects_other_city_selection_limit(survey_page):
    page, _ = survey_page
    groups = [
        {"slug": slug, "name": slug, "agents": [{"name": str(i), "ref": str(i)} for i in range(41)]}
        for slug in ("east", "west")
    ]
    page.route("**/api/interview/roster*", lambda route: route.fulfill(json={"groups": groups}))
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("http://gaworld.test/site/dashboard/survey.html")
    east, west = (page.locator(f'.sv-city[data-slug="{slug}"]') for slug in ("east", "west"))
    east.locator("summary").click()
    east.locator("[data-sv-more]").click()
    assert east.locator(".sv-person").count() == 41
    assert west.locator(".sv-person").count() == 30
    assert east.locator(".sv-person input").nth(30).evaluate("el => el === document.activeElement")
    west.locator("summary").click()
    west.locator("[data-pick-all]").click()
    assert "30 人" in page.locator("#svSelectedCount").inner_text()


def _open_picker(page, *, variant="dashboard", count=3):
    groups = []
    for slug, city in [("", "默认世界"), ("west", "西城, 北区, 中国")]:
        people = [
            {
                "ref": str(i),
                "name": f"林青{i}",
                "job": "UI 设计师" if i % 2 else "教师",
                "age_band": "18-34" if i % 2 else "35-59",
                "gender": "女" if i % 2 else "男",
            }
            for i in range(1, count + 1)
        ]
        groups.append(
            {
                "slug": slug,
                "name": city,
                "agents": people,
                "cohorts": [
                    {
                        "uid": f"cohort:{slug}:c001",
                        "kind": "cohort",
                        "city": slug,
                        "ref": "c001",
                        "members": [1, 2],
                        "size": 2,
                        "demographics": {"city": slug or "default", "age_band": "18-34"},
                    }
                ],
            }
        )
    roster = {"groups": groups, "axes": ["age_band", "gender"], "selected_axes": ["age_band"]}
    page.route("**/api/interview/roster*", lambda route: route.fulfill(json=roster))
    page.goto(f"http://gaworld.test/site/{variant}/survey.html")
    page.wait_for_function("window.__gaworldSurvey?.state.roster && !window.__gaworldSurvey.state.busy")
    return roster


def test_filtered_random_sample_includes_hidden_pages_and_skips_selections(survey_page):
    page, state = survey_page
    _open_picker(page, count=61)
    page.locator("#svCity").select_option("")
    assert page.locator(".sv-city").count() == 1
    page.locator('[data-uid="agent::1"]').check()
    page.locator("#svCity").select_option(label="全部城市")
    page.locator("#svAge").select_option("18-34")
    page.locator("#svGender").select_option("女")
    page.locator("#svQuery").fill("ui")
    assert page.locator(".sv-city").count() == 2
    assert page.locator(".sv-person").count() == 60
    page.locator("#svSampleSize").fill("62")
    page.locator("#svSample").click()
    assert "61" in page.locator("#svProgress").inner_text()
    assert page.locator("#svBasketCount").inner_text() == "1"
    page.locator("#svSampleSize").fill("61")
    page.locator("#svSample").click()
    assert page.locator("#svBasketCount").inner_text() == "62"
    assert page.locator('[data-unpick="agent:west:61"]').count() == 1
    assert page.locator('[data-unpick="agent::2"]').count() == 0
    page.locator("#svReset").click()
    assert page.locator("#svBasketCount").inner_text() == "62"
    assert not state["errors"] and state["posts"] == 0


def test_mixed_sample_overlap_and_failed_regroup_preserve_the_right_people(survey_page):
    page, state = survey_page
    roster = _open_picker(page)
    page.locator('[data-uid="agent::1"]').check()
    page.locator('.sv-city[data-slug="west"] summary').click()
    page.locator('[data-uid="agent:west:1"]').check()
    page.locator('[data-mode="cohort"]').click()
    page.locator('[data-uid="cohort::c001"]').check()
    assert "1 名居民既被单独选中，也在已选群体中" in page.locator("#svCost").inner_text()
    page.locator("#svDedupe").click()
    assert page.locator('[data-unpick="agent::1"]').count() == 0
    assert page.locator('[data-unpick="agent:west:1"]').count() == 1
    assert page.locator(".sv-totals strong").all_text_contents() == ["1", "1", "3"]
    age = page.locator('[data-axis="age_band"]')
    age.click()
    assert age.is_checked()
    page.route(
        "**/api/interview/roster?*", lambda route: route.fulfill(status=400, json={"error": "暂不可用"})
    )
    gender = page.locator('[data-axis="gender"]')
    gender.click()
    page.get_by_text("暂不可用").wait_for()
    assert not gender.is_checked()
    assert page.locator("#svBasketCount").inner_text() == "2"
    roster["selected_axes"].append("gender")
    page.route("**/api/interview/roster?*", lambda route: route.fulfill(json=roster))
    gender.click()
    page.wait_for_function("document.getElementById('svBasketCount').textContent === '1'")
    assert gender.is_checked()
    assert page.locator('[data-unpick="agent:west:1"]').count() == 1
    assert not state["errors"] and state["posts"] == 0


def test_question_order_options_materials_and_validation_before_submission(survey_page):
    page, state = survey_page
    _open_picker(page)
    page.locator("[data-pick-all]").first.click()
    page.locator("#svWriteQuestions").click()
    run = page.locator("#svRun")
    run.click()
    assert page.locator("[data-text]").evaluate("el => el.matches(':invalid')")
    page.locator("[data-text]").fill("平时怎么出行？")
    page.locator("[data-url]").fill("https://example.org/metro")
    page.locator('[data-kind="choice"]').click()
    assert page.locator("[data-url]").input_value() == "https://example.org/metro"
    run.click()
    assert page.locator("[data-url]").evaluate("el => el.matches(':invalid')")
    page.locator("[data-add-url]").click()
    page.locator("[data-caption]").fill("线路图")
    page.locator('[data-option="0:0"]').fill("地铁")
    page.locator('[data-option="0:1"]').fill("地铁 ")
    run.click()
    assert page.locator('[data-option="0:1"]').evaluate("el => el.matches(':invalid')")
    assert state["posts"] == 0
    page.locator('[data-option="0:1"]').fill("步行")
    page.locator("[data-multi]").check()
    page.locator("#svAddQ").click()
    page.locator('[data-text="1"]').fill("是否需要通勤？")
    page.locator('[data-q="1"][data-kind="boolean"]').click()
    page.locator('[data-up="1"]').click()
    assert "预计提问 6 次" in page.locator("#svEstimate").inner_text()
    with page.expect_request("**/api/interview/run") as sent:
        run.click()
    payload = sent.value.post_data_json
    assert [q["kind"] for q in payload["questions"]] == ["boolean", "choice"]
    question = payload["questions"][1]
    assert question["options"] == ["地铁", "步行"] and question["multi"]
    assert question["attachments"] == [
        {"kind": "url", "value": "https://example.org/metro", "caption": "线路图"}
    ]
    assert run.is_disabled() and not state["errors"]


@pytest.mark.parametrize(("variant", "width"), [("dashboard", 360), ("terminal", 1152)])
def test_survey_dark_english_and_terminal_navigation(survey_page, variant, width):
    page, state = survey_page
    page.set_viewport_size({"width": width, "height": 800})
    page.emulate_media(color_scheme="dark")
    _open_picker(page, variant=variant)
    page.evaluate("window.setLocale('en')")
    assert page.locator('html[data-theme="dark"] #svSample').inner_text() == "Random sample"
    assert page.locator("#svSteps").evaluate("el => getComputedStyle(el).display") == "flex"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.locator("#svSampleSize").fill("1")
    page.locator("#svSample").click()
    page.locator("#svWriteQuestions").click()
    page.locator('[data-kind="choice"]').click()
    page.locator("[data-text]").fill("Which option?")
    assert "1 × 1 = 1" in page.locator("#svEstimate").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not state["errors"] and state["posts"] == 0


def test_completed_round_retries_only_the_result_when_opening_it_fails(survey_page):
    page, state = survey_page
    state["mode"] = "done"
    _open_picker(page)
    page.route(
        "**/api/interview/sessions/saved-survey",
        lambda route: route.fulfill(status=404, json={"error": "暂时无法读取"}),
        times=1,
    )
    page.locator('[data-uid="agent::1"]').check()
    page.locator("#svWriteQuestions").click()
    page.locator("[data-text]").fill("有什么想法？")
    page.locator("#svRun").click()
    page.get_by_text("暂时无法读取").wait_for()
    assert not page.locator("#svRun").count()
    page.locator("#svRetryResult").click()
    page.locator("#svFollowup").wait_for()
    assert "interview_job" not in page.url
    assert state["posts"] == 1 and not state["errors"]
