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


def test_diagram_controls_change_the_explanation_and_comparison(landing_browser):
    browser, base = landing_browser
    page = browser.new_page()
    page.set_default_timeout(3000)
    try:
        page.goto(base)
        page.locator('[data-network="work"]').click()
        assert page.locator("#social-network").get_attribute("data-layer") == "work"
        assert page.locator('[data-network="work"]').get_attribute("aria-pressed") == "true"
        previous = page.locator("#intervention-curve").get_attribute("d")
        page.locator("#intervention-level").fill("85")
        assert page.locator("#intervention-curve").get_attribute("d") != previous
        assert page.locator("#intervention-value").text_content() == "85"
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
        assert page.locator("html").get_attribute("lang") == ("en" if language == "en" else "zh-CN")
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
            workspace.get_by_role("heading", name="Your next study starts here.").wait_for()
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
        question = guide.get_by_role("searchbox", name="你的研究问题")
        question.wait_for()
        assert guide.get_by_role("link").count() == 8
        for query, tab in [
            ("怎样把想法变成实验设计？", "plan"),
            ("怎么复现一篇真人调查论文的结果？", "replication"),
            ("模拟居民更支持哪种政策？", "policy"),
            ("怎样设置平行世界做反事实比较？", "worlds"),
            ("团队分工与集体投票，哪种组织方式表现更好？", "organization-intelligence"),
            ("让多方角色协商电梯改造", "game"),
            ("未来半年模拟城市会发生什么？", "forecast"),
            ("实验已经结束，怎么写论文并做评审？", "manuscript"),
        ]:
            question.fill(query)
            choice = guide.get_by_role("link").first
            assert choice.get_attribute("href") == f"?tab={tab}"
            choice.press("Enter")
            tab_button = view.locator(f".rw-tab[data-tab={tab}]")
            pane = view.locator("#" + tab_button.get_attribute("aria-controls"))
            pane.wait_for()
            assert pane.evaluate("el => el === document.activeElement")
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
        opened.value.locator("#rwPaneOrganizationIntelligence").wait_for()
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
def test_studio_scrolled_field_stays_above_mobile_actions(landing_browser, width, language):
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
        field.evaluate("el => { el.focus(); el.scrollIntoView({block:'end'}); }")
        assert field.evaluate("""el => el.getBoundingClientRect().bottom <=
            document.querySelector('.top-actions').getBoundingClientRect().top""")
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
