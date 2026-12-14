"""Interaction contracts for the illustrated homepage, without model calls."""

import functools
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def landing_browser():
    api = pytest.importorskip("playwright.sync_api")

    class LandingHandler(SimpleHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            aliases = {
                "/": "/site/index.html",
                "/workspace": "/site/community/workspace.html",
                "/console": "/site/console/index.html",
                "/dashboard": "/site/dashboard/index.html",
            }
            if url.path in aliases:
                self.path = aliases[url.path] + ("?" + url.query if url.query else "")
            super().do_GET()

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(LandingHandler, directory=str(ROOT)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with api.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except Exception as exc:
            server.server_close()
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            yield browser, f"http://127.0.0.1:{server.server_port}"
        finally:
            browser.close()
            server.shutdown()
            server.server_close()


def test_animation_pause_stops_and_resumes_the_city(landing_browser):
    browser, base = landing_browser
    page = browser.new_page()
    page.set_default_timeout(3000)
    try:
        page.goto(base)
        canvas = page.locator("#world-canvas")
        canvas.wait_for(state="visible", timeout=3000)
        page.locator("#motion-toggle").click()
        assert page.locator("html").get_attribute("data-motion") == "paused"
        before = canvas.evaluate("el => el.toDataURL()")
        page.wait_for_timeout(160)
        assert canvas.evaluate("el => el.toDataURL()") == before
        page.locator("#motion-toggle").click()
        page.wait_for_function(
            "before => document.getElementById('world-canvas').toDataURL() !== before", arg=before
        )
    finally:
        page.close()


def test_reduced_motion_is_static_until_user_requests_animation(landing_browser):
    browser, base = landing_browser
    context = browser.new_context(reduced_motion="reduce")
    try:
        page = context.new_page()
        page.goto(base)
        assert page.locator("html").get_attribute("data-motion") == "paused"
        assert page.locator("#motion-toggle").get_attribute("aria-pressed") == "true"
        assert page.locator(".hero-copy").evaluate("el => getComputedStyle(el).opacity") == "1"
        assert page.locator(".world-stage").evaluate("el => getComputedStyle(el).opacity") == "1"
        page.locator("#motion-toggle").click()
        assert page.locator("html").get_attribute("data-motion") == "running"
    finally:
        context.close()


@pytest.mark.parametrize(("width", "language"), [(320, "en"), (390, "zh"), (768, "zh"), (1440, "en")])
def test_home_scene_controls_stay_inside_hero_and_switch_views(landing_browser, width, language):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    try:
        page.add_init_script(f"localStorage.setItem('gaworld-language', '{language}')")
        page.goto(base)
        assert page.locator(".hero").evaluate("""hero => {
            const {bottom} = hero.getBoundingClientRect();
            const stage = hero.querySelector('.world-stage').getBoundingClientRect();
            const canvas = hero.querySelector('canvas').getBoundingClientRect();
            const controls = hero.querySelectorAll('.hero-actions a, .scene-controls button, #scene-link');
            return Math.abs(canvas.x + canvas.width / 2 - stage.x - stage.width / 2) < 1 &&
                [...controls].every(control => {
                    const r = control.getBoundingClientRect();
                    return r.left >= 0 && r.right <= innerWidth && r.bottom <= bottom;
                });
        }""")
        assert page.locator(".hero-secondary").get_attribute("href") == "#intro-video"
        assert (
            page.locator("#platform").bounding_box()["y"] < page.locator("#intro-video").bounding_box()["y"]
        )
        images = set()
        page.locator("#tab-0").focus()
        for index, destination in enumerate(["city", "survey", "worlds"]):
            if index:
                page.keyboard.press("ArrowRight")
            assert page.locator('[role="tab"][aria-selected="true"]').get_attribute("id") == f"tab-{index}"
            assert page.locator("#world-panel").get_attribute("aria-labelledby") == f"tab-{index}"
            assert page.locator("#scene-link").get_attribute("href") == f"/console#{destination}"
            images.add(page.locator("#world-canvas").evaluate("c => c.toDataURL()"))
        assert len(images) == 3
    finally:
        page.close()


@pytest.mark.parametrize(
    ("width", "language"), [(320, "en"), (390, "zh"), (768, "zh"), (1101, "en"), (1440, "en")]
)
def test_homepage_follows_one_resident_across_views(landing_browser, width, language):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    try:
        page.add_init_script(f"localStorage.setItem('gaworld-language', '{language}')")
        page.goto(base)
        pins = page.locator(".resident-pin:visible")
        assert pins.count() == 4
        name = page.locator("#resident-name")
        first = name.inner_text()
        pins.last.press("Enter")
        selected = name.inner_text()
        assert selected != first
        assert pins.last.get_attribute("aria-pressed") == "true"
        quotes = set()
        for tab in ("#tab-0", "#tab-1", "#tab-2"):
            page.locator(tab).click()
            assert name.inner_text() == selected
            quotes.add(page.locator("#resident-quote").inner_text())
            assert page.locator(".quotation").evaluate("""bubble => {
                const rect = bubble.getBoundingClientRect();
                const buttons = bubble.closest('#world-panel').querySelectorAll('.resident-pin:not([hidden])');
                return rect.left >= 0 && rect.right <= innerWidth && [...buttons].every(button => {
                    const b = button.getBoundingClientRect();
                    return b.right <= rect.left || b.left >= rect.right || b.bottom <= rect.top ||
                        b.top >= rect.bottom;
                });
            }""")
        assert len(quotes) == 3
        assert pins.count() == 1
        pins.first.click()
        assert name.inner_text() == first
        page.locator("#tab-0").click()
        assert pins.first.get_attribute("aria-pressed") == "true"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator(".demo-link").click()
        assert page.locator("#intervention-level").evaluate("""slider => {
            const r = slider.getBoundingClientRect();
            return r.top >= document.querySelector('header').getBoundingClientRect().bottom &&
                r.bottom <= innerHeight;
        }""")
    finally:
        page.close()


@pytest.mark.parametrize(("width", "language"), [(320, "en"), (390, "zh"), (768, "en"), (1440, "zh")])
def test_morning_waits_match_the_selected_resident_and_examples(landing_browser, width, language):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    try:
        page.add_init_script(f"localStorage.setItem('gaworld-language', '{language}')")
        page.goto(base)
        comparison = page.locator("#world-waits")
        assert comparison.is_hidden()
        page.locator("#tab-2").click()
        assert comparison.is_visible()
        rows = page.locator("#morning-examples tr")
        assert rows.count() == 4
        for index, minute in enumerate([6, 12, 9, 16]):
            usual = 20 - minute
            extra = usual - 10 if minute <= 10 else usual
            arrival = f"07:{minute:02d}"
            name = page.locator("#resident-name").inner_text()
            assert arrival in page.locator("#story-time").inner_text()
            assert rows.nth(index).locator("th, td").all_text_contents() == [
                name,
                arrival,
                str(usual),
                str(extra),
                "−10" if extra < usual else "0",
            ]
            assert comparison.locator("strong").all_text_contents() == [
                f"{wait} min wait" if language == "en" else f"等 {wait} 分钟" for wait in (usual, extra)
            ]
            assert page.locator(".speaker").evaluate("""speaker =>
                [...speaker.children].every(el => {
                    const size = parseFloat(getComputedStyle(el).fontSize);
                    return el.getBoundingClientRect().height < size * 1.8;
                }) && speaker.scrollWidth <= speaker.clientWidth
            """)
            page.locator(".resident-pin:visible").click()
        page.locator("#tab-1").click()
        assert comparison.is_hidden()
    finally:
        page.close()


def test_diagram_controls_change_the_explanation_and_comparison(landing_browser):
    browser, base = landing_browser
    page = browser.new_page()
    page.set_default_timeout(3000)
    try:
        page.goto(base)
        page.locator('[data-network="work"]').click()
        assert page.locator("#social-network").get_attribute("data-layer") == "work"
        assert page.locator('[data-network="work"]').get_attribute("aria-pressed") == "true"
        page.locator(".demo-link").click()
        assert urlsplit(page.url).fragment == "bus-demo"
        slider = page.locator("#intervention-level")
        curve = page.locator("#intervention-curve")
        previous = curve.get_attribute("d")
        for count, minutes in [("85", "8.5"), ("0", "0.0"), ("100", "10.0")]:
            slider.fill(count)
            assert curve.get_attribute("d") != previous
            previous = curve.get_attribute("d")
            assert page.locator("#intervention-value").text_content() == count
            assert page.locator("#minutes-saved").text_content() == minutes
            assert page.locator("#mean-change").text_content() == ("−" if count != "0" else "") + minutes
            assert minutes in slider.get_attribute("aria-valuetext")
        page.locator('[data-persona="work"]').click()
        assert "工作" in page.locator("#persona-insight").text_content()
    finally:
        page.close()


def test_feature_scenes_and_research_design_are_concrete(landing_browser):
    browser, base = landing_browser
    context = browser.new_context(reduced_motion="reduce")
    try:
        page = context.new_page()
        page.goto(base)
        assert page.locator("#platform .feature-card .feature-vignette svg").count() == 6
        assert page.locator("#research .protocol-step").count() == 6
        assert page.locator("#research .paired-estimator").is_visible()
        assert page.locator("#research .uncertainty-diagram").is_visible()
        assert page.locator('#research a[href="/console#research"]').count() >= 1
    finally:
        context.close()


def test_offscreen_diagrams_stay_paused_when_global_motion_resumes(landing_browser):
    browser, base = landing_browser
    page = browser.new_page()
    page.set_default_timeout(3000)
    try:
        page.goto(base)
        page.wait_for_function("document.getElementById('social-network').classList.contains('is-outside')")
        page.locator("#motion-toggle").click()
        page.locator("#motion-toggle").click()
        assert page.locator(".network-art").evaluate("svg => svg.animationsPaused()")
        page.locator("#social-network").scroll_into_view_if_needed()
        page.wait_for_function("!document.querySelector('.network-art').animationsPaused()")
        page.wait_for_function("document.getElementById('world-panel').classList.contains('is-outside')")
        frozen = page.locator("#world-canvas").evaluate("el => el.toDataURL()")
        page.wait_for_timeout(160)
        assert page.locator("#world-canvas").evaluate("el => el.toDataURL()") == frozen
    finally:
        page.close()


def _console_page(browser, base, *, width=390, role=None):
    """Exercise the real shell, with inert child documents and local API fixtures."""
    page = browser.new_page(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    page.set_default_timeout(3000)
    user = {"id": "u1", "role": role, "nickname": "很长的研究者名字" * 10}
    world = {"id": "w1", "name": "很长的研究世界名称" * 10, "owner": "u1", "can_write": False}

    def respond(route):
        request = route.request
        if request.resource_type == "document" and request.frame.parent_frame:
            route.fulfill(content_type="text/html", body="<h1>Test view</h1><input aria-label='Draft'>")
        elif "/api/" in request.url:
            data = {"mode": "single"}
            if role and request.url.endswith("/api/auth/me"):
                data = {"mode": "accounts", "user": user}
            elif role and request.url.endswith("/api/worlds"):
                data = {"mode": "accounts", "worlds": [world], "current": world}
            route.fulfill(content_type="application/json", body=json.dumps(data))
        else:
            route.continue_()

    page.route("**/*", respond)
    page.goto(base + "/site/console/index.html#dashboard")
    page.locator("#crumbView").filter(has_text="控制台").wait_for()
    return page


@pytest.mark.parametrize("width", [1440, 1024, 768, 390, 320])
@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_home_navigation_keeps_primary_entry_and_fits_viewport(landing_browser, width, language, theme):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    try:
        page.add_init_script(
            f"localStorage.setItem('gaworld-language', '{language}');"
            f"localStorage.setItem('gaworld.theme', '{theme}');"
        )
        page.goto(base)
        entry = page.locator(".header .nav-console")
        assert entry.is_visible()
        box = entry.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
        assert page.locator(".header").bounding_box()["height"] <= 90
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()


@pytest.mark.parametrize(("width", "language"), [(390, "zh"), (1101, "en")])
def test_home_opens_printable_teaching_guide(landing_browser, width, language):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 844})
    try:
        page.add_init_script(f"localStorage.setItem('gaworld-language', '{language}')")
        page.goto(base)
        if width < 1101:
            page.locator("#menu-toggle").click()
        page.locator('#main-nav a[href="/site/home/teaching/index.html"]').click()
        page.wait_for_url("**/site/home/teaching/index.html")
        page.wait_for_function(
            "lang => document.documentElement.lang === lang", arg="en" if language == "en" else "zh-CN"
        )
        assert page.locator(".schedule li").count() == 5
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.evaluate("window.print = () => { window.printRequested = true; }")
        page.locator("#print").click()
        assert page.evaluate("window.printRequested")
        page.emulate_media(media="print")
        assert page.locator("#plan-title").is_visible()
        assert page.locator("#print").is_hidden()
        page.emulate_media(media="screen")
        page.locator(".cta").click()
        assert urlsplit(page.url).fragment == "survey"
    finally:
        page.close()


def test_home_mobile_menu_focus_escape_and_breakpoint_cleanup(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    page.set_default_timeout(3000)
    try:
        page.goto(base)
        page.locator("#menu-toggle").click()
        assert page.locator("#main-nav a").first.evaluate("el => el === document.activeElement")
        assert page.locator("main").evaluate("el => el.inert")
        assert page.locator("#themeMode").is_visible()
        assert page.locator("#language").is_visible()
        page.locator("#language").click()
        assert page.locator("html").get_attribute("lang") == "en"
        page.keyboard.press("Escape")
        assert page.locator("#menu-toggle").get_attribute("aria-expanded") == "false"
        assert page.locator("#menu-toggle").evaluate("el => el === document.activeElement")
        assert page.locator("#themeMode").is_hidden()
        page.locator("#menu-toggle").click()
        page.set_viewport_size({"width": 1440, "height": 900})
        assert page.locator("#main-nav").is_visible()
        assert page.locator("main").evaluate("el => !el.inert")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.locator("#menu-toggle").get_attribute("aria-expanded") == "false"
        assert page.locator("#main-nav").is_hidden()
    finally:
        page.close()


def test_console_job_board_sidebar_and_search_reuse_the_same_view(landing_browser):
    from playwright.sync_api import expect

    page = _console_page(*landing_browser, width=1440)
    try:
        page.locator('[data-tab="job-board"]').click()
        page.wait_for_url("**#job-board")
        expect(page.locator("#crumbView")).to_have_text("工作介绍所")
        assert page.locator("#openNew").get_attribute("href") == "/site/dashboard/job-board.html"
        draft = page.frame_locator('iframe[title="job-board"]').get_by_label("Draft")
        draft.fill("task draft")
        page.locator('[data-tab="dashboard"]').click()
        page.wait_for_url("**#dashboard")
        page.evaluate("setLocale('en')")
        page.locator("#quickSwitchBtn").click()
        page.locator("#quickSearch").fill("接单")
        page.locator("#quick-tab-job-board").get_by_text("Job Board").click()
        page.wait_for_url("**#job-board")
        expect(page.locator("#crumbView")).to_have_text("Job Board")
        assert draft.input_value() == "task draft"
    finally:
        page.close()


def test_console_quick_switch_keyboard_and_remembered_views(landing_browser):
    page = _console_page(*landing_browser, width=1440)
    search = page.locator("#quickSearch")
    try:
        dashboard = page.frame_locator('iframe[title="dashboard"]')
        draft = dashboard.get_by_label("Draft")
        draft.fill("unsaved")
        draft.press("Control+k")
        search.wait_for()
        assert search.evaluate("el => document.activeElement === el")
        search.press("Escape")
        dashboard.locator("input:focus").wait_for()
        page.keyboard.press("Control+k")
        search.fill("interview")
        assert search.get_attribute("aria-activedescendant") == "quick-tab-survey"
        search.press("ArrowDown")
        assert search.get_attribute("aria-activedescendant") == "quick-tab-studio"
        search.press("ArrowUp")
        assert search.get_attribute("aria-activedescendant") == "quick-tab-survey"
        search.fill("平行世界")
        search.press("Enter")
        page.wait_for_url("**#research")
        tool = page.frame_locator('iframe[title="research"]').get_by_label("Draft")
        tool.fill("my design")
        tool.evaluate(
            """el => el.ownerDocument.defaultView.parent.postMessage(
              {type: "gaworld-research-tool", query: "tab=worlds"}, location.origin)"""
        )
        page.wait_for_url("**#research?tab=worlds")
        tool.press("Meta+k")
        search.wait_for()
        assert page.locator(".quick-section").first.inner_text() == "最近访问"
        assert search.get_attribute("aria-activedescendant") == "quick-tab-dashboard"
        search.press("Enter")
        page.wait_for_url("**#dashboard")
        assert draft.input_value() == "unsaved"
        page.locator("#quickSwitchBtn").click()
        page.locator("#quick-tab-research").click()
        page.wait_for_url("**#research?tab=worlds")
        assert tool.input_value() == "my design"
        page.reload()
        page.locator("#quickSwitchBtn").click()
        assert search.get_attribute("aria-activedescendant") == "quick-tab-dashboard"
        search.press("Escape")
        assert page.locator("#quickSwitchBtn").evaluate("el => document.activeElement === el")
    finally:
        page.close()


@pytest.mark.parametrize("role", [None, "member", "admin"])
def test_console_quick_switch_respects_unauthorized_views_and_mobile_language(landing_browser, role):
    page = _console_page(*landing_browser, width=320, role=role)
    try:
        page.evaluate("setLocale('en')")
        page.locator("#quickSwitchBtn").click()
        assert page.locator("#quickSwitch").evaluate("el => el.scrollWidth <= el.clientWidth")
        assert page.locator("#quickResults").evaluate("el => el.scrollWidth <= el.clientWidth")
        assert page.locator("#quick-tab-admin").is_visible() == (role == "admin")
        assert page.locator("#quick-tab-moderation").is_visible() == (role == "admin")
        assert page.locator("#quick-tab-account").is_visible() == bool(role)
        search = page.locator("#quickSearch")
        search.fill("no matching item")
        assert page.locator(".quick-empty").is_visible()
        assert search.get_attribute("aria-activedescendant") is None
        search.press("Enter")
        assert search.is_visible()
        search.fill("回放")
        item = page.locator("#quick-tab-analytics")
        assert item.locator(".quick-name").inner_text() == "Replay & Analysis"
        item.click()
        page.wait_for_url("**#analytics")
        assert page.locator("#quickSwitch").is_hidden()
        assert page.locator("#sidebar").evaluate("el => el.inert")
    finally:
        page.close()


def test_console_quick_switch_yields_to_child_shortcuts_and_dialogs(landing_browser):
    page = _console_page(*landing_browser, width=1440)
    try:
        draft = page.frame_locator('iframe[title="dashboard"]').get_by_label("Draft")
        draft.evaluate("el => el.addEventListener('keydown', e => { if (e.metaKey) e.preventDefault(); })")
        draft.press("Meta+k")
        assert page.locator("#quickSwitch").is_hidden()
        draft.evaluate("""el => {
            const doc = el.ownerDocument;
            const child = doc.createElement("dialog");
            child.innerHTML = "<button>Child dialog</button>";
            doc.body.append(child);
            child.showModal();
        }""")
        page.keyboard.press("Control+k")
        assert page.locator("#quickSwitch").is_hidden()
        page.keyboard.press("Escape")
        page.keyboard.press("Control+k")
        page.locator("#quickSearch").wait_for()
    finally:
        page.close()


def test_console_search_preserves_deep_linked_studio_draft(landing_browser):
    page = _console_page(*landing_browser, width=1440)
    try:
        route = "studio?agent=7&view=interview"
        page.evaluate("route => location.hash = route", route)
        draft = page.frame_locator('iframe[title="studio"]').get_by_label("Draft")
        draft.fill("下一条问题")
        page.locator('[data-tab="dashboard"]').click()
        page.locator("#quickSwitchBtn").click()
        page.locator("#quick-tab-studio").click()
        page.wait_for_url("**#" + route)
        assert draft.input_value() == "下一条问题"
    finally:
        page.close()


def test_console_mobile_drawer_focus_and_background_isolation(landing_browser):
    browser, base = landing_browser
    page = _console_page(browser, base)
    try:
        assert page.locator("#crumbView").is_visible()
        assert page.locator("#sidebar").evaluate("el => el.inert")
        page.locator("#navToggle").click()
        assert page.locator('[data-tab="dashboard"]').evaluate("el => el === document.activeElement")
        assert page.locator("#frames").evaluate("el => el.inert")
        page.keyboard.press("End")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.closest('#sidebar') !== null")
        page.keyboard.press("Shift+Tab")
        assert page.locator('[data-tab="docs"]').evaluate("el => el === document.activeElement")
        page.keyboard.press("Escape")
        assert page.locator("#navToggle").evaluate("el => el === document.activeElement")
        assert page.locator("#frames").evaluate("el => !el.inert")
        page.locator("#navToggle").click()
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_function("!document.body.classList.contains('nav-open')")
        assert page.locator("#sidebar").evaluate("el => !el.inert")
        assert page.locator("#frames").evaluate("el => !el.inert")
        assert page.locator("#navBackdrop").is_hidden()
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(base + "/site/console/index.html#account")
        page.locator("#navToggle").click()
        assert page.locator('[data-tab="workspace"]').evaluate("el => el === document.activeElement")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.closest('#sidebar') !== null")
    finally:
        page.close()


@pytest.mark.parametrize("role", [None, "member", "admin"])
def test_console_tools_and_long_world_names_fit_mobile(landing_browser, role):
    browser, base = landing_browser
    page = _console_page(browser, base, width=320, role=role)
    try:
        if role:
            page.locator("#worldChip").wait_for(state="visible")
        assert page.locator(".console-bar").bounding_box()["height"] <= 120
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#consoleTools > summary").click()
        assert page.locator("#themeMode").is_visible()
        assert page.locator("#openNew").is_visible()
        assert page.locator("#userChip").is_visible() == bool(role)
        page.locator("#lang-en-btn").click()
        page.wait_for_function("document.documentElement.lang === 'en'")
        page.locator("#themeMode").select_option("dark")
        assert page.locator("html").get_attribute("data-theme") == "dark"
        panel = page.locator(".console-tools-panel").bounding_box()
        assert panel["x"] >= 0 and panel["x"] + panel["width"] <= 320
        page.keyboard.press("Escape")
        assert not page.locator("#consoleTools").evaluate("el => el.open")
        assert page.locator("#consoleTools > summary").evaluate("el => el === document.activeElement")
        page.locator("#navToggle").click()
        assert page.locator('[data-tab="admin"]').is_visible() == (role == "admin")
    finally:
        page.close()


def test_console_navigation_preserves_drafts_history_and_collapsed_preference(landing_browser):
    browser, base = landing_browser
    page = _console_page(browser, base, width=1440)
    try:
        page.frame_locator("#frames iframe:not([hidden])").get_by_label("Draft").fill("keep this")
        page.locator('[data-tab="city"]').click()
        page.wait_for_url("**#city")
        page.go_back()
        assert (
            page.frame_locator("#frames iframe:not([hidden])").get_by_label("Draft").input_value()
            == "keep this"
        )
        page.go_forward()
        assert page.locator('[data-tab="city"]').get_attribute("aria-selected") == "true"
        page.locator("#navToggle").click()
        page.reload()
        assert page.locator("body").evaluate("el => el.classList.contains('nav-collapsed')")
        page.goto(base + "/site/console/index.html#worlds")
        assert (
            page.locator("#frames iframe:not([hidden])")
            .get_attribute("src")
            .endswith("research.html?tab=worlds")
        )
        page.goto(base + "/site/console/index.html#simviz?run=test&frame=17")
        assert (
            page.locator("#frames iframe:not([hidden])")
            .get_attribute("src")
            .endswith("analytics.html?run=test&frame=17")
        )
    finally:
        page.close()


@pytest.mark.parametrize("width", [1440, 1024, 768, 390, 320])
@pytest.mark.parametrize("language", ["zh-CN", "en"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_console_layout_across_languages_themes_and_widths(landing_browser, width, language, theme):
    browser, base = landing_browser
    page = _console_page(browser, base, width=width, role="member")
    try:
        page.locator("#worldChip").wait_for(state="visible")
        page.locator("#consoleTools > summary").click()
        page.locator("#lang-en-btn" if language == "en" else "#lang-zh-btn").click()
        page.wait_for_function("lang => document.documentElement.lang === lang", arg=language)
        page.locator("#themeMode").select_option(theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        for selector in ("#worldSelect", "#worldManageBtn", "#crumbView", ".console-tools-panel"):
            box = page.locator(selector).bounding_box()
            assert box and box["x"] >= 0 and box["x"] + box["width"] <= width, selector
        page.keyboard.press("Escape")
        assert page.locator(".console-bar").bounding_box()["height"] <= (120 if width <= 860 else 64)
        if width <= 860:
            page.locator("#navToggle").click()
        sidebar = page.locator("#sidebar")
        heading = sidebar.locator(".nav-group-label").first
        assert heading.inner_text().strip().lower() == (
            "我的工作空间" if language == "zh-CN" else "my workspace"
        )
        assert heading.bounding_box()["y"] - sidebar.bounding_box()["y"] <= 24
        if width <= 860:
            close_box = page.locator("#navClose").bounding_box()
            first_tab = sidebar.get_by_role("tab").first.bounding_box()
            assert close_box["y"] + close_box["height"] <= first_tab["y"]
            page.locator("#navClose").click()
            assert page.locator("#navToggle").get_attribute("aria-expanded") == "false"
    finally:
        page.close()


def test_home_desktop_tools_close_and_restore_focus(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page.goto(base)
        page.locator("#homeTools > summary").click()
        assert page.locator("#themeMode").is_visible()
        page.locator("#themeMode").select_option("dark")
        page.keyboard.press("Escape")
        assert page.locator("#homeTools > summary").evaluate("el => el === document.activeElement")
        assert not page.locator("#homeTools").evaluate("el => el.open")
        page.locator("#homeTools > summary").click()
        page.locator(".hero h1").click()
        assert not page.locator("#homeTools").evaluate("el => el.open")
    finally:
        page.close()


def test_console_world_controls_remain_directly_usable(landing_browser):
    browser, base = landing_browser
    page = _console_page(browser, base, role="member")
    try:
        page.locator("#worldManageBtn").click()
        assert page.locator("#worldDialog").evaluate("el => el.open")
        page.locator("#worldCloseBtn").click()
        assert page.locator("#worldManageBtn").evaluate("el => el === document.activeElement")
        with page.expect_request("**/api/worlds/select") as selected:
            page.locator("#worldSelect").select_option("")
        assert selected.value.post_data_json == {"id": ""}
    finally:
        page.close()


def test_console_world_switch_failure_preserves_current_view_and_allows_retry(landing_browser):
    browser, base = landing_browser
    page = _console_page(browser, base, width=320, role="member")
    picker = page.locator("#worldSelect")
    manage = page.locator("#worldManageBtn")
    error = page.locator("#worldSwitchError")
    attempts = []

    def switch_world(route):
        attempts.append((picker.input_value(), picker.is_disabled(), manage.is_disabled(), error.is_hidden()))
        if len(attempts) == 1:
            route.fulfill(status=403, json={"error": "没有访问权限"})
        elif len(attempts) == 2:
            route.abort()
        else:
            route.fulfill(json={"ok": True, "id": ""})

    page.route("**/api/worlds/select", switch_world)
    try:
        draft = page.frame_locator("#frames iframe:not([hidden])").get_by_label("Draft")
        draft.fill("保留草稿")
        picker.select_option("")
        error.wait_for()
        assert "没有访问权限" in error.inner_text()
        assert picker.input_value() == "w1"
        assert picker.is_enabled() and manage.is_enabled()
        assert page.locator("#worldDialog").is_hidden()
        assert draft.input_value() == "保留草稿"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        error.get_by_role("button").click()
        assert error.is_hidden()
        page.evaluate("setLocale('en')")
        picker.select_option("")
        error.wait_for()
        assert "switch worlds" in error.inner_text()
        assert picker.input_value() == "w1"
        assert picker.is_enabled() and manage.is_enabled()
        assert draft.input_value() == "保留草稿"

        with page.expect_navigation():
            picker.select_option("")
        assert attempts == [("w1", True, True, True)] * 3
    finally:
        page.close()


@pytest.mark.parametrize("mode", ["single", "accounts", "token_admin"])
@pytest.mark.parametrize("width", [1440, 390])
def test_workspace_uses_one_shell_in_every_mode(landing_browser, mode, width):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    page.set_default_timeout(4000)
    errors, requests = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    user = {"id": 1, "nickname": "研究员", "role": "member", "email_verified": True}
    if mode == "token_admin":
        user.update(id=0, role="admin")

    def respond(route):
        path = urlsplit(route.request.url).path
        requests.append(path)
        data = {"mode": "single" if mode == "single" else "accounts"}
        if path == "/api/auth/me" and mode != "single":
            data["user"] = user
        elif path == "/api/worlds" and mode != "single":
            data.update(worlds=[], current=None)
        elif path == "/api/workspace/overview":
            data = {
                "user": user,
                "plans": [],
                "studies": [],
                "worlds": [],
                "usage": {"today": 0},
                "current_world": "",
            }
        route.fulfill(content_type="application/json", body=json.dumps(data))

    page.route("**/api/**", respond)
    try:
        page.goto(base + "/workspace")
        page.wait_for_url("**/console#workspace")
        workspace = page.frame_locator("#frames iframe:not([hidden])")
        workspace.locator("#app h1").wait_for()
        assert page.locator("#crumbView").inner_text() == "空间总览"
        assert workspace.locator(".topbar, .work-nav").count() == 0
        assert len(page.frames) == 2
        assert workspace.locator("body").evaluate("el => el.scrollWidth <= innerWidth")
        if mode != "accounts":
            assert "/api/workspace/overview" not in requests
            assert workspace.locator('a[href="/console#dashboard"]').is_visible()
            cards = workspace.locator(".workspace-start .card")
            assert cards.count() == 4
            positions = cards.evaluate_all("links => links.map(a => a.getBoundingClientRect().top)")
            assert len(set(positions)) == (1 if width == 1440 else 4)
        else:
            assert "研究员" in workspace.locator("#app h1").inner_text()
        workspace.locator('a[href="/console#research"]').first.click()
        page.wait_for_url("**/console#research")
        page.go_back()
        page.wait_for_url("**/console#workspace")
        if mode != "accounts":
            page.goto(base + "/workspace?view=account&from=legacy")
            page.wait_for_url("**/console#account?from=legacy")
            private_view = page.frame_locator("#frames iframe:not([hidden])")
            private_view.get_by_role("heading", name="个人内容需要账号").wait_for()
            private_view.get_by_role("link", name="返回空间总览").click()
            page.wait_for_url("**/console#workspace")
            assert "/api/workspace/overview" not in requests
            page.locator("#consoleTools > summary").click()
            page.locator("#lang-en-btn").click()
            workspace.get_by_role("heading", name="Where would you like to start?").wait_for()
            page.locator("#themeMode").select_option("dark")
            workspace.locator('html[data-theme="dark"]').wait_for(state="attached")
        assert not errors
    finally:
        page.close()


@pytest.mark.parametrize("width", [390, 1440])
def test_find_research_tool_from_question(landing_browser, width):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.set_default_timeout(3000)
    writes = []

    def api(route):
        if route.request.method != "GET":
            writes.append(route.request.url)
        route.fulfill(json={})

    page.route("**/api/**", api)
    try:
        page.goto(base + "/console#research")
        view = page.frame_locator('iframe[title="research"]')
        guide = view.locator("#rwToolGuide")
        guide.locator("summary").wait_for()
        assert not guide.evaluate("el => el.open")
        guide.locator("summary").click()
        question = guide.get_by_role("searchbox", name="你的研究问题")
        question.wait_for()
        assert guide.get_by_role("link").count() == 8
        combined = guide.locator('a[data-tool="organization-intelligence"]')
        assert combined.get_attribute("href") == "?tab=organization-intelligence"
        for query, tab in [
            ("怎样把想法变成实验设计？", "plan"),
            ("怎么复现一篇真人调查论文的结果？", "replication"),
            ("模拟居民更支持哪种政策？", "policy"),
            ("怎样设置平行世界做反事实比较？", "worlds"),
            ("怎么通过协作规则避免多智能体重复执行？", "governance"),
            ("团队分工与集体投票，哪种组织方式表现更好？", "organization-intelligence"),
            ("如何发现隐藏信息？", "governance"),
            ("让多方角色协商电梯改造", "game"),
            ("未来半年模拟城市会发生什么？", "forecast"),
            ("实验已经结束，怎么写论文并做评审？", "manuscript"),
        ]:
            question.fill(query)
            choice = guide.get_by_role("link").first
            assert choice.get_attribute("href") == f"?tab={tab}"
            choice.press("Enter")
            top = "organization-intelligence" if tab == "governance" else tab
            tab_button = view.locator(f'.rw-tab[data-tab="{top}"]')
            pane = view.locator("#" + tab_button.get_attribute("aria-controls"))
            pane.wait_for()
            assert pane.evaluate("el => el === document.activeElement")
            if top == "organization-intelligence":
                assert tab_button.get_attribute("aria-selected") == "true"
                assert pane.get_attribute("id") == "rwPaneOrganizationIntelligence"
                assert pane.locator("#rwPaneGovernance").is_visible() == (tab == "governance")
                assert pane.locator("#oiComparisonPane").is_visible() == (tab == top)
                assert view.locator("#rwToolSelect").input_value() == top
            assert not guide.evaluate("el => el.open")
            if tab == "plan":
                assert view.locator("#rwText").input_value() == query
            expected = "#research" if tab == "plan" else f"#research?tab={tab}"
            page.wait_for_function("hash => location.hash === hash", arg=expected)
            guide.locator("summary").click()
        question.fill("量子纠缠")
        assert "没有" in guide.get_by_role("status").inner_text()
        assert guide.get_by_role("link").count() == 8
        guide.locator('a[data-tool="plan"]').click()
        assert view.locator("#rwText").input_value() == "怎样把想法变成实验设计？"
        guide.locator("summary").click()
        question.fill("加装电梯")
        assert guide.get_by_role("link").first.get_attribute("href") == "?tab=game"
        guide.get_by_role("button", name="清除问题").click()
        assert question.input_value() == ""
        assert guide.get_by_role("link").count() == 8
        assert combined.get_attribute("href") == "?tab=organization-intelligence"
        assert not writes
    finally:
        page.close()


def test_tool_guide_language_drafts_and_shared_links(landing_browser):
    browser, base = landing_browser
    page = browser.new_page()
    page.set_default_timeout(3000)
    page.route("**/api/**", lambda route: route.fulfill(json={}))
    try:
        page.goto(base + "/site/dashboard/research.html?tab=policy")
        guide = page.locator("#rwToolGuide")
        assert not guide.evaluate("el => el.open")
        page.locator("#psPolicy").fill("保留这份草案")
        guide.locator("summary").click()
        question = guide.get_by_role("searchbox")
        question.fill("replicate a published survey")
        page.evaluate("setLocale('en', false)")
        assert question.input_value() == "replicate a published survey"
        result = guide.get_by_role("link").first
        assert "published survey" in result.inner_text().lower()
        result.click()
        page.locator("#rwPaneReplication").wait_for()
        page.locator("#rwTabPolicy").click()
        assert page.locator("#psPolicy").input_value() == "保留这份草案"
        page.locator("#rwTabPlan").click()
        page.locator('input[name="rwKind"][value="paper"]').check()
        guide.locator("summary").click()
        question.fill("research idea")
        guide.get_by_role("link").first.click()
        assert page.locator("#rwText").input_value() == ""
        page.goto(base + "/site/dashboard/research.html?tab=game&session=demo&seat=player")
        assert guide.is_hidden()
    finally:
        page.close()


def test_terminal_opens_chooser_and_can_follow_a_direct_tool_link(landing_browser):
    browser, base = landing_browser
    context = browser.new_context()
    context.route("**/api/**", lambda route: route.fulfill(json={}))
    try:
        terminal = context.new_page()
        terminal.goto(base + "/site/terminal/research.html")
        terminal.locator("#rwText").fill("原来的研究材料")
        with context.expect_page() as opened:
            terminal.get_by_role("link", name="按研究问题选工具", exact=False).click()
        guide = opened.value.locator("#rwToolGuide")
        guide.get_by_role("searchbox").wait_for()
        link = guide.locator('a[data-tool="organization-intelligence"]')
        direct = link.evaluate("el => el.href")
        opened.value.goto(direct)
        opened.value.locator("#rwPaneOrganizationIntelligence #ocExample").wait_for()
        assert opened.value.locator("#rwPaneGovernance").is_hidden()
        assert not guide.evaluate("el => el.open")
        assert terminal.locator("#rwText").input_value() == "原来的研究材料"
    finally:
        context.close()


def test_research_tool_link_keyboard_and_mobile_picker(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(5000)
    page.route("**/api/**", lambda route: route.fulfill(json={}))
    try:
        page.goto(base + "/console#research")
        research = page.frame_locator('iframe[title="research"]')
        research.locator("#rwTabGame").focus()
        page.keyboard.press("ArrowRight")
        page.wait_for_function("location.hash === '#research?tab=policy'")
        assert research.locator("#rwTabPolicy").evaluate("el => el === document.activeElement")
        policy = research.locator("#rwPanePolicy")
        draft = policy.locator("textarea:visible").first
        draft.fill("修改后的政策草案")
        page.locator('#tabs [data-tab="city"]').click()
        page.locator('#tabs [data-tab="research"]').click()
        assert draft.input_value() == "修改后的政策草案"
        assert page.url.endswith("#research?tab=policy")
        page.set_viewport_size({"width": 390, "height": 844})
        research.locator("#rwToolSelect").select_option("worlds")
        page.wait_for_function("location.hash === '#research?tab=worlds'")
        page.reload()
        research.locator("#rwPaneWorlds").wait_for()
        assert research.locator("#rwToolSelect").input_value() == "worlds"
        assert research.locator("h1:visible").inner_text() == research.locator("#rwTabWorlds").text_content()
        assert research.locator(".rw-tabs").is_hidden()
        picker = research.locator("#rwToolSelect")
        assert picker.locator('option[value="governance"]').count() == 0
        picker.select_option("organization-intelligence")
        shared = research.locator("#rwPaneOrganizationIntelligence")
        shared.locator("#rwTabGovernance").click()
        page.wait_for_function("location.hash === '#research?tab=governance'")
        page.reload()
        shared.locator("#rwPaneGovernance").wait_for()
        assert shared.locator("#oiComparisonPane").is_hidden()
        assert shared.locator("#rwTabGovernance").get_attribute("aria-current") == "step"
        assert picker.input_value() == "organization-intelligence"
        assert picker.locator("option:checked").text_content() == "组织智能与治理"
        assert research.locator("h1:visible").inner_text() == "组织智能与治理"
    finally:
        page.close()


def test_mobile_studio_toolbar_and_dark_city_fields(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 375, "height": 812}, color_scheme="dark")
    page.route("**/api/**", lambda route: route.fulfill(json={}))
    try:
        page.goto(base + "/site/dashboard/studio.html")
        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        box = page.locator("#saveBtn").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 375
        assert box["y"] >= 0 and box["y"] + box["height"] <= 812
        page.locator(".studio-more summary").click()
        assert page.locator("#bulkImportBtn").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.goto(base + "/site/dashboard/city.html")
        for selector in ["#cityName", "#cityScale", "#citySize", ".city-mode.is-active"]:
            contrast = page.locator(selector).evaluate("""el => {
              function luminance(color) {
                const rgb = color.match(/\\d+/g).slice(0, 3).map(n => Number(n) / 255)
                  .map(x => x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4);
                return .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2];
              }
              const style = getComputedStyle(el);
              const levels = [luminance(style.color), luminance(style.backgroundColor)].sort((a,b) => a-b);
              return (levels[1] + .05) / (levels[0] + .05);
            }""")
            assert contrast >= 4.5, selector
    finally:
        page.close()


@pytest.mark.parametrize("embedded", [False, True], ids=["standalone", "console"])
def test_studio_header_shows_the_agent_used_for_a_run(landing_browser, embedded):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(5000)
    page.add_init_script("localStorage.setItem('gaworld-lang', 'zh-CN')")
    agents = [{"id": 1, "name": "林青"}, {"id": 2, "name": "陈安"}]
    runs = []
    queued = embedded
    started_at = "2026-12-11 12:00:00"

    def api(route):
        path = urlsplit(route.request.url).path
        if path == "/api/run/start":
            runs.append(route.request.post_data_json["config"]["agent_ids"])
        configured_ids = runs[-1] if runs else [1]
        status = {
            "running": bool(runs) and not queued,
            "queued": 2 if runs and queued else None,
            "started_at": started_at if runs and not queued else "2026-12-10 12:00:00",
        }
        data = {
            "/api/run/start": status,
            "/api/run/status": status,
            "/api/config": {"agent_ids": configured_ids},
            "/api/worlds": {"mode": "single"},
            "/api/agents": {
                "scope": {"world": "test-world", "city": "test-city"},
                "agents": [dict(a, configured=a["id"] in configured_ids) for a in agents],
            },
            "/api/city/catalogue": {"cities": [], "selected": ""},
            **{f"/api/agents/{agent['id']}/detail": {"identity": agent, "state": {}} for agent in agents},
        }
        route.fulfill(json=data.get(path, {}))

    try:
        page.route("**/api/**", api)
        if embedded:
            page.goto(base + "/console#dashboard", wait_until="domcontentloaded")
            page.frame_locator('iframe[title="dashboard"]').locator(
                '#agentSelect option[value="1"]'
            ).wait_for(state="attached")
            page.locator('[data-tab="studio"]').click()
            studio = page.frame_locator('iframe[title="studio"]')
        else:
            page.goto(base + "/site/dashboard/studio.html", wait_until="domcontentloaded")
            studio = page
        studio.locator('[data-idt="name"]').wait_for()
        studio.locator("#agentSelect").select_option("2")
        studio.locator("#subjectName", has_text="陈安").wait_for()
        editor = studio.locator(".resident-editor")
        actions = editor.locator(".top-actions")
        for selector in ("#citySelect", "#agentSelect"):
            picker = studio.locator("header").locator(selector).bounding_box()
            assert picker["y"] + picker["height"] <= editor.bounding_box()["y"]
        bar = actions.bounding_box()
        rail = editor.locator("#stepRail").bounding_box()
        assert abs(rail["y"] - bar["y"] - bar["height"]) <= 1
        assert editor.locator("#stepBody").is_visible()
        assert actions.locator("#actionName").inner_text() == "陈安"
        assert actions.locator("#actionId").inner_text() == "#2"
        subject = actions.locator(".action-subject").bounding_box()
        save = actions.get_by_role("button", name="保存", exact=True).bounding_box()
        assert 0 <= save["x"] - (subject["x"] + subject["width"]) <= 20
        page.route(
            "**/api/run/start",
            lambda route: route.fulfill(status=409, json={"error": "已有仿真在运行"}),
            times=1,
        )
        run_button = actions.get_by_role("button", name="用此智能体运行仿真", exact=True)
        run_button.click()
        studio.locator("#footMsg", has_text="已有仿真在运行").wait_for()
        if not embedded:
            page.set_viewport_size({"width": 390, "height": 844})
            page.emulate_media(color_scheme="dark")
        run_button.click()
        page.wait_for_url("**/console#dashboard", wait_until="domcontentloaded")
        dashboard = page.frame_locator('iframe[title="dashboard"]')
        notice = dashboard.locator("#studioRunNotice")
        if queued:
            notice.get_by_text("陈安（#2）的仿真已排队，当前第 2 位。", exact=True).wait_for()
            queued = False
        notice.get_by_text("已用陈安（#2）启动仿真。", exact=True).wait_for()
        assert notice.evaluate("el => el.getBoundingClientRect().bottom <= innerHeight")
        assert dashboard.locator("#agentSelect").input_value() == "2"
        notice.get_by_role("button", name="查看运行日志").click()
        assert dashboard.locator("#runLogBox").is_visible()
        started_at = "2026-12-11 13:00:00"
        notice.wait_for(state="hidden")
        assert runs == [[2]]
        if embedded:
            page.locator('[data-tab="studio"]').click()
        else:
            page.go_back(wait_until="domcontentloaded")
        studio.locator("#newAgentBtn").click()
        assert actions.locator("#actionId").text_content() == ""
        assert actions.locator("#actionName").inner_text() == studio.locator("#subjectName").inner_text()
    finally:
        page.close()


def test_arena_qualification_preview_precedes_confirmation(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 390, "height": 844})
    roster = [{"id": 1, "name": "林青"}, {"id": 2, "name": "陈安"}]
    ranking = [
        {"agent_id": row["id"], "name": row["name"], "accuracy": 1, "median_latency_s": 1} for row in roster
    ]
    confirmations = []

    def api(route):
        path = urlsplit(route.request.url).path
        if path == "/api/arena/retain":
            confirmations.append(route.request.post_data_json["k"])
        data = {
            "/api/worlds": {"mode": "single"},
            "/api/city/catalogue": {"cities": [{"slug": "test"}]},
            "/api/arena/agents": {"agents": roster},
            "/api/arena/tasks": {"tasks": [{"id": "test", "prompt": "问题"}]},
            "/api/arena/run": {"job_id": "sample"},
            "/api/arena/jobs/sample": {"status": "done", "result": {"leaderboard": ranking}},
            "/api/arena/retain": {"all_eliminated": [2]},
        }
        route.fulfill(json=data.get(path, {}))

    try:
        page.route("**/api/**", api)
        page.goto(base + "/site/dashboard/arena.html")
        page.locator("#arenaContestants input").first.wait_for()
        page.locator("#arenaTasks input").first.wait_for()
        page.locator("#arenaPickAll").click()
        page.locator("#arenaPickTasksAll").click()
        page.get_by_role("button", name="开始答题比赛").click()
        page.locator("#arenaSurvivors").get_by_text("#2 陈安").wait_for()
        page.get_by_label("晋级人数").fill("1")
        assert page.locator("#arenaSurvivors").inner_text() == "#1 林青"
        assert confirmations == []
        with page.expect_response(lambda r: r.url.endswith("/api/arena/retain")):
            page.get_by_role("button", name="确认晋级，淘汰其余选手").click()
        assert confirmations == [1]
    finally:
        page.close()


def test_knowledge_preview_and_recipient_before_delivery(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 390, "height": 844})
    material = {"title": "图书馆开放时间", "text": "周六开放", "source": "资料库"}
    requests = []
    scope = {"id": "a", "label": "甲城", "agents": [{"id": 1, "name": "林青"}]}

    def api(route):
        path = urlsplit(route.request.url).path
        if route.request.method == "POST":
            requests.append((path, route.request.post_data_json))
        data = {
            "/api/worlds": {"mode": "single"},
            "/api/knowledge/targets": {"scopes": [scope], "active": "a", "max_materials": 100},
            "/api/knowledge/preview": {"materials": [material]},
            "/api/knowledge/send": {"delivered": 1, "added": 1, "failed": []},
        }
        route.fulfill(json=data.get(path, {}))

    try:
        page.route("**/api/**", api)
        page.goto(base + "/site/dashboard/knowledge.html")
        page.locator("#query").fill("   ")
        page.locator("#preview").click()
        page.get_by_text("请先输入搜索关键词。").wait_for()
        assert requests == []
        page.locator("#query").fill("  图书馆  ")
        page.locator("#preview").click()
        page.get_by_text("请在预览清单中勾选要发送的资料。").wait_for()
        page.get_by_label(material["title"]).check()
        assert requests == [("/api/knowledge/preview", {"kind": "search", "query": "图书馆"})]
        page.get_by_text("请选择至少一位接收居民，或更改投递范围。").wait_for()
        assert page.locator("#send").is_disabled()
        page.locator("#residents input").check()
        with page.expect_response(lambda r: r.url.endswith("/api/knowledge/send")):
            page.locator("#send").click()
        assert requests[-1] == (
            "/api/knowledge/send",
            {"mode": "selected", "recipients": {"a": [1]}, "materials": [material]},
        )
    finally:
        page.close()


def test_novel_form_explains_missing_fields(landing_browser):
    browser, base = landing_browser
    page = browser.new_page()
    routes = {
        "/api/worlds": {"mode": "single"},
        "/api/city/catalogue": {"cities": [{"slug": "a"}]},
        "/api/games/novel/catalogue": {"styles": [{"id": "real", "title": "写实", "text": "日常生活"}]},
        "/api/games/novel/agents": {"agents": [{"id": 1, "name": "林青"}, {"id": 2, "name": "李明"}]},
        "/api/games/novel/runs": {"runs": []},
    }
    try:
        page.route(
            "**/api/**", lambda route: route.fulfill(json=routes.get(urlsplit(route.request.url).path, {}))
        )
        page.goto(base + "/site/dashboard/novel.html")
        button = page.locator("#nRunBtn")
        page.get_by_text("请选择至少两位主角。", exact=True).wait_for()
        assert button.is_disabled()
        page.locator("#nAgents input").first.check()
        page.locator("#nAgents input").last.check()
        assert button.is_enabled()
        page.locator("#nStyle").select_option("__custom__")
        page.get_by_text("请填写自定义写作风格。").wait_for()
        assert button.is_disabled()
        page.locator("#nCustomStyleText").fill("用日记写作")
        page.locator("#nTargetWords").fill("999")
        page.get_by_text("目标字数须在 1,000–80,000 之间。").wait_for()
        assert button.is_disabled()
        page.locator("#nTargetWords").fill("1325")
        assert button.is_enabled() and not page.locator("#nRunHint").inner_text()
    finally:
        page.close()


def test_selected_research_record_reopens_in_a_new_console(landing_browser):
    browser, base = landing_browser
    context = browser.new_context()
    plan = {"id": "plan-example", "title": "通勤实验", "kind": "idea"}
    opened = []

    def api(route):
        path = urlsplit(route.request.url).path
        if path == "/api/research/context":
            return route.fulfill(json={"plans": [plan]})
        if path == "/api/research/plans/plan-example":
            opened.append(path)
            return route.fulfill(json=plan)
        return route.fulfill(json={})

    try:
        context.route("**/api/**", api)
        page = context.new_page()
        page.goto(base + "/console#research")
        view = page.frame_locator('iframe[title="research"]')
        view.locator('#rwHistory [data-id="plan-example"]').click()
        page.wait_for_function("location.hash === '#research?plan_id=plan-example'")
        shared = page.url
        view.locator("#rwTabPolicy").click()
        page.wait_for_function("location.hash === '#research?tab=policy'")
        view.locator("#rwTabPlan").click()
        page.wait_for_url(shared)
        fresh = context.new_page()
        fresh.goto(shared)
        fresh.frame_locator('iframe[title="research"]').locator("#rwResult").wait_for()
        assert len(opened) == 2
    finally:
        context.close()


@pytest.mark.parametrize(("width", "language"), [(375, "zh-CN"), (320, "en")])
def test_studio_scrolled_field_stays_below_mobile_actions(landing_browser, width, language):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 812})
    page.add_init_script(f"localStorage.setItem('gaworld-lang', '{language}')")
    resident = {"id": 1, "name": "林青"}

    def api(route):
        path = urlsplit(route.request.url).path
        data = {
            "/api/worlds": {"mode": "single"},
            "/api/agents": {"agents": [resident]},
            "/api/agents/1/detail": {"identity": resident, "state": {}},
            "/api/city/catalogue": {"cities": [], "selected": ""},
        }
        route.fulfill(json=data.get(path, {}))

    try:
        page.route("**/api/**", api)
        page.goto(base + "/site/dashboard/studio.html")
        page.locator('[data-idt="name"]').wait_for()
        page.locator('#stepRail [data-step="2"]').click()
        field = page.locator("#stepBody input:visible").last
        field.evaluate("el => { el.focus(); el.scrollIntoView({block:'start'}); }")
        assert field.evaluate("""el => el.getBoundingClientRect().top >=
            document.querySelector('.top-actions').getBoundingClientRect().bottom""")
    finally:
        page.close()


@pytest.mark.parametrize(("width", "theme"), [(390, "dark"), (1440, "light")])
def test_open_hypothesis_evidence_and_download_report(landing_browser, tmp_path, monkeypatch, width, theme):
    from gaworld.apps import research_api
    from gaworld.research import study as study_store
    from gaworld.research import workbench
    from tests.test_research_study import _evaluated_study

    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    _, study = _evaluated_study()
    study.plan_id = ""
    study_store.save_study(study)
    path = f"/api/research/studies/{study.id}"

    def api_response(route):
        request_path = urlsplit(route.request.url).path
        if request_path in {path, path + "/report"}:
            payload, status = research_api.handle_get(request_path)
            return route.fulfill(json=payload, status=status)
        return route.fulfill(json={})

    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    try:
        page.route("**/api/**", api_response)
        page.goto(f"{base}/site/dashboard/research.html?study_id={study.id}")
        page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
        cards = page.locator("#rwStudy .rw-reading-finding")
        card = cards.first
        card.wait_for(timeout=5000)
        assert cards.count() == 2
        assert card.get_by_role("heading", name="H1 · 补贴降低压力").is_visible()
        assert card.locator(".rw-finding-verdict").inner_text() == "本次仿真支持预测"
        assert "补贴" in card.locator(".rw-finding-comparison").inner_text()
        assert card.locator("dt").all_text_contents() == ["观察依据", "不确定性"]
        evidence, uncertainty = card.locator("dd").all_inner_texts()
        assert "2 次符合预测方向" in evidence and "超过了" in evidence
        assert "95%" in uncertainty and "全部低于 0" in uncertainty
        record = card.locator("details")
        assert not record.evaluate("el => el.open")
        record.locator("summary").focus()
        page.keyboard.press("Enter")
        assert record.evaluate("el => el.open")
        assert "2/2 次重复" in record.inner_text()
        assert card.evaluate(
            "el => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().right <= innerWidth"
        )
        with page.expect_download() as event:
            page.locator("#rwDownloadStudy").click()
        report = event.value.path().read_text(encoding="utf-8")
        for line in card.locator("dd p").all_inner_texts():
            assert line in report
    finally:
        page.close()


@pytest.mark.parametrize(("width", "variant"), [(390, "dashboard"), (1280, "terminal")])
def test_next_step_reaches_the_selected_hypothesis(landing_browser, tmp_path, monkeypatch, width, variant):
    from gaworld.apps import research_api
    from gaworld.research import runtime, workbench
    from gaworld.research import study as study_store
    from tests.test_research_study import _evaluated_study

    monkeypatch.setattr(workbench, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runtime, "_repo_root", lambda: str(tmp_path))
    monkeypatch.setattr(runtime, "_base_config", lambda: {"agent_ids": [1]})
    _, study = _evaluated_study()
    study.plan_id = ""
    data, repeat = study.evaluation["hypotheses"]
    data.update(verdict="unmeasured", seeds_with_data=0, effects=[], mean_effect=None, seed_ci=None)
    repeat.update(
        verdict="inconclusive", effects=[{"seed": 42, "effect": 0.1}, {"seed": 43, "effect": -0.01}]
    )
    design = dict(study.protocol["hypotheses"][0], id="H3", min_effect=0.3)
    study.protocol["hypotheses"].append(design)
    study.evaluation["hypotheses"].append(
        dict(
            design,
            verdict="inconclusive",
            mean_effect=-0.15,
            seeds_with_data=2,
            effects=[{"seed": 42, "effect": -0.1}, {"seed": 43, "effect": -0.2}],
        )
    )
    study_store.save_study(study)
    posts = []

    def respond(route):
        path = urlsplit(route.request.url).path
        if path.startswith("/api/research/studies/"):
            if route.request.method == "POST":
                assert path.endswith("/revise")
                posts.append(route.request.post_data_json)
                payload, status = research_api.handle_post(path, posts[-1])
            else:
                payload, status = research_api.handle_get(path)
            return route.fulfill(json=payload, status=status)
        return route.fulfill(json={})

    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    url = f"{base}/site/{variant}/research.html?study_id={study.id}"
    try:
        page.route("**/api/**", respond)
        page.goto(url)
        details = page.locator('[data-rw-follow-up="H1"] details')
        details.locator("summary").focus()
        page.keyboard.press("Enter")
        assert details.locator("tbody tr").count() == 2
        assert "未记录" in details.inner_text() and not posts
        assert details.evaluate("el => el.getBoundingClientRect().right <= innerWidth")
        for hid, kind in [("H2", "repeat"), ("H3", "design")]:
            panel = page.locator(f'[data-rw-follow-up="{hid}"]')
            panel.locator("summary").click()
            if kind == "repeat":
                panel.get_by_label("新草稿的总重复次数").select_option("4")
            else:
                panel.get_by_label("待检验的预测").fill("重新设定观测时段")
                panel.get_by_label("观测时段").select_option("mean")
            panel.get_by_role("button", name="创建草稿并检查预算").click()
            page.wait_for_function(
                "id => new URL(location.href).searchParams.get('study_id') !== id", arg=study.id
            )
            assert page.locator(".rw-follow-origin").inner_text().count(hid) == 1
            assert page.locator("#rwPreflightHeading").evaluate("el => el === document.activeElement")
            child = study_store.load_study(page.url.split("study_id=")[-1])
            assert child.parent_study_id == study.id and child.stage == "protocol"
            if kind == "repeat":
                assert len(child.protocol["validity"]["seeds"]) == 4
            else:
                assert child.protocol["hypotheses"][2]["aggregation"] == "mean"
                assert child.protocol["hypotheses"][0] == study.protocol["hypotheses"][0]
            page.goto(url)
        assert [p["follow_up"]["hypothesis_id"] for p in posts] == ["H2", "H3"]
        assert study_store.load_study(study.id).protocol == study.protocol
    finally:
        page.close()
