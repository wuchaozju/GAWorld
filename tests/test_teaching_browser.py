"""Classroom flows use only public static resources, even with no dashboard running."""

from urllib.parse import parse_qs, urlsplit

import pytest

from tests.test_landing_browser import landing_browser as landing_browser

PAGE = "/site/home/teaching/index.html"


@pytest.fixture
def classroom(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 1280, "height": 720}, reduced_motion="reduce")
    page.set_default_timeout(3500)
    errors, requests = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: requests.append(request.url))
    try:
        yield page, base + PAGE
        assert not errors
        assert all(url.startswith((base + "/site/", "blob:")) for url in requests)
    finally:
        page.close()


@pytest.mark.parametrize(("width", "lang"), [(320, "en"), (390, "zh"), (768, "en"), (1440, "zh")])
def test_choose_lesson_duration_and_print_plan(classroom, width, lang):
    page, url = classroom
    page.set_viewport_size({"width": width, "height": 844})
    page.add_init_script(
        f"localStorage.setItem('gaworld-language','{lang}');localStorage.setItem('gaworld.theme','dark')"
    )
    page.goto(url + "?lesson=missing&minutes=-3")
    assert page.locator(".topics [aria-pressed=true]").get_attribute("value") == "interview"
    assert page.locator(".duration [aria-pressed=true]").get_attribute("value") == "45"
    for topic, target in (
        ("rumor", "/site/dashboard/rumor.html"),
        ("worlds", "/site/dashboard/research.html?tab=worlds"),
        ("negotiation", "/site/dashboard/research.html?tab=game"),
        ("interview", "/console#survey"),
    ):
        page.locator(f'.topics [value="{topic}"]').click()
        assert page.locator(".cta").get_attribute("href") == target
        assert page.locator("#media").is_visible() == (topic == "interview")
        assert page.locator("#rubric dd").all_text_contents() == ["2", "2", "3", "3"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for minutes in (20, 45, 90):
        page.locator(f'.duration [value="{minutes}"]').click()
        assert f"–{minutes} " in page.locator(".schedule li").last.inner_text()
        assert parse_qs(urlsplit(page.url).query)["minutes"] == [str(minutes)]
    page.reload()
    assert page.locator(".duration [aria-pressed=true]").get_attribute("value") == "90"
    page.emulate_media(media="print")
    assert page.locator("#plan-title").is_visible()
    assert page.locator(".schedule li:visible").count() == 5
    assert page.locator("#print").is_hidden()
    assert page.locator("#sheet").is_hidden()


def test_timed_steps_pause_resume_expire_and_finish(classroom):
    page, url = classroom
    page.clock.install(time="2026-01-01T08:00:00Z")
    page.clock.pause_at("2026-01-01T08:01:00Z")
    page.goto(url + "?lesson=rumor&minutes=20")
    page.locator("#start").click()
    assert page.locator("#prev").is_disabled()
    timer = page.locator("#toggle-timer")
    counter = page.locator("#counter")
    assert counter.inner_text() == "02:00"
    timer.click()
    page.clock.fast_forward(15_000)
    assert counter.inner_text() == "01:45"
    timer.click()
    page.clock.fast_forward(10_000)
    assert counter.inner_text() == "01:45"
    timer.click()
    page.clock.fast_forward(110_000)
    assert counter.inner_text() == "00:00"
    assert page.locator("#time-up").is_visible()
    assert page.locator("#step-count").inner_text() == "1 / 5"
    page.locator("#reset").click()
    assert counter.inner_text() == "02:00"
    page.keyboard.press("ArrowRight")
    assert counter.inner_text() == "03:00"
    timer.click()
    page.clock.fast_forward(12_000)
    page.keyboard.press("Escape")
    page.locator("#language").click()
    page.clock.fast_forward(10_000)
    page.locator("#start").click()
    assert page.locator("#step-count").inner_text() == "2 / 5"
    assert counter.inner_text() == "02:48"
    assert timer.inner_text() == "Resume"
    page.locator("#prev").click()
    for _ in range(5):
        page.locator("#next").click()
    assert page.locator("#projection").is_hidden()
    page.locator("#start").click()
    assert page.locator("#step-count").inner_text() == "1 / 5"


@pytest.mark.parametrize(
    ("lesson", "parts"), [("rumor", [1, 3, 5]), ("worlds", [2, 4, 6]), ("negotiation", [3, 6])]
)
def test_project_sample_in_stages_and_print_all_without_teacher_notes(classroom, lesson, parts):
    page, url = classroom
    page.goto(url + "?lesson=" + lesson)
    page.locator(".schedule button").nth(2).click()
    assert page.locator("#step-count").inner_text() == "3 / 5"
    page.locator("#projection .show-sample").click()
    visible = page.locator("#evidence div:visible")
    assert visible.count() == parts[0]
    assert page.locator("#answer").is_hidden()
    page.emulate_media(media="print")
    assert visible.count() == parts[-1]
    assert page.locator("#guide").is_hidden()
    assert page.locator("#projection").is_hidden()
    page.emulate_media(media="screen")
    for expected in parts[1:]:
        page.locator("#more-evidence").click()
        assert visible.count() == expected
    page.locator("#answer summary").click()
    assert page.locator("#answer p").is_visible()
    page.emulate_media(media="print")
    assert page.locator("#answer").is_hidden()
    page.emulate_media(media="screen")
    page.keyboard.press("Escape")
    assert page.locator("#projection").is_visible()
    page.locator("#exit").click()
    page.locator(".notice .show-sample").click()
    assert visible.count() == parts[-1]
    assert page.locator("#answer p").is_hidden()


def test_worksheet_stays_in_tab_by_lesson_and_exports_exact_text(classroom):
    page, url = classroom
    page.add_init_script(
        "Object.defineProperty(navigator,'clipboard',{value:{writeText:s=>window.copied=s}})"
    )
    page.goto(url + "?lesson=worlds&minutes=90&unrelated=private")
    page.locator("#share").click()
    shared = page.evaluate("window.copied")
    assert parse_qs(urlsplit(shared).query) == {"lesson": ["worlds"], "minutes": ["90"], "view": ["sheet"]}
    assert page.locator("#local-note").is_visible()
    page.locator("#worksheet").click()
    assert page.url == shared
    assert page.locator("#prompts textarea").count() == 5
    answer = "<b>本组预测</b>\n15 个百分点"
    page.locator("#response-0").fill(answer)
    page.locator("#language").click()
    assert page.locator("#response-0").input_value() == answer
    page.reload()
    assert page.locator("#response-0").input_value() == answer
    assert page.url == shared
    page.locator("#sheet .show-sample").click()
    assert page.locator("#answer").is_hidden()
    page.locator("#close-sample").click()
    page.emulate_media(media="print")
    assert page.locator("#prompts p").first.inner_text() == answer
    assert page.locator("#guide").is_hidden()
    page.emulate_media(media="screen")
    with page.expect_download() as download:
        page.locator("#download").click()
    assert download.value.suggested_filename == "gaworld-worlds.md"
    assert answer in download.value.path().read_text(encoding="utf-8")
    page.goto(url + "?lesson=interview&view=sheet")
    assert page.locator("#response-0").input_value() == ""
    page.goto(shared)
    assert page.locator("#response-0").input_value() == answer
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#clear").click()
    assert page.locator("#response-0").input_value() == answer
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#clear").click()
    page.reload()
    assert page.locator("#response-0").input_value() == ""


def test_storage_and_clipboard_fallbacks(classroom):
    page, url = classroom
    page.add_init_script("""for (const k of ['localStorage','sessionStorage'])
        Object.defineProperty(window, k, {get(){ throw new Error('storage disabled') }});
        Object.defineProperty(navigator, 'clipboard', {value: undefined});""")
    page.goto(url)
    page.locator("#questions summary").click()
    page.locator("#fields button").first.click()
    assert page.locator("#manual-copy").input_value() == page.locator("#scenario").inner_text()
    page.keyboard.press("Escape")
    page.locator("#worksheet").click()
    assert "无法保存" in page.locator("#save-state").inner_text()
    page.locator("#response-0").fill("草稿")
    page.locator("#language").click()
    assert page.locator("#response-0").input_value() == "草稿"
    with page.expect_download() as download:
        page.locator("#export").click()
    assert "草稿" in download.value.path().read_text(encoding="utf-8")
