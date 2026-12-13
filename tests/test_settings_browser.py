"""Run the settings editor in Chromium with a small, in-memory configuration."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://settings.test"


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        try:
            chromium = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.fixture
def settings(browser, request):
    viewport = getattr(request, "param", {"width": 1280, "height": 780})
    page = browser.new_page(viewport=viewport, reduced_motion="reduce")
    page.set_default_timeout(5000)
    errors, writes = [], []
    defaults = {
        "agent_ids": [7],
        "sim_days": 2,
        "economy": {"inflation": 0.01, "tax": 0.1},
        "llm": {"routing": {"default": "model_a"}},
    }
    data = {
        "groups": [
            {"id": "run", "title": "运行", "title_en": "Run"},
            {"id": "society", "title": "社会", "title_en": "Society"},
        ],
        "sections": [
            {
                "id": "simulation",
                "group": "run",
                "title": "仿真运行",
                "title_en": "Simulation run",
                "keys": ["agent_ids", "sim_days"],
            },
            {
                "id": "economy",
                "group": "society",
                "title": "经济系统",
                "title_en": "Economy",
                "keys": ["economy"],
            },
            {"id": "llm", "group": "run", "title": "语言模型", "title_en": "Models", "keys": ["llm"]},
        ],
        "docs": {
            "agent_ids": {"label": "参与居民"},
            "sim_days": {"label": "仿真天数"},
            "economy": {"label": "宏观调节"},
        },
        "defaults": defaults,
        "tree": {**defaults, "sim_days": 5},
        "sources": {"sim_days": "dashboard"},
        "can_edit_config": True,
        "can_edit_model_routing": True,
        "model_routing_world": "demo",
        "choices": {"llm.routing.default": ["model_a", "model_b"]},
    }

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "settings.test":
            return route.abort()
        if url.path == "/api/worlds":
            return route.fulfill(json={"mode": "accounts", "current": {"id": "demo"}})
        if url.path == "/api/settings/overview":
            return route.fulfill(json=data)
        if route.request.method == "POST":
            body = route.request.post_data_json
            writes.append((url.path, body))
            if url.path == "/api/settings/llm/routing":
                data["tree"]["llm"] = body
                data["sources"]["llm.routing.default"] = "world"
                return route.fulfill(json={**data, "saved": True, "applied": ["llm.routing.default"]})
            if url.path == "/api/settings/save":
                patch = body["config"]
                data["tree"].update(patch)
                data["sources"].update(dict.fromkeys(patch, "dashboard"))
                return route.fulfill(json={**data, "saved": True, "applied": list(patch)})
            if url.path == "/api/settings/reset":
                for key in body["paths"]:
                    data["tree"][key] = defaults[key]
                    data["sources"].pop(key)
                return route.fulfill(json={**data, "removed": body["paths"]})
        file = ROOT / url.path.lstrip("/")
        if url.path.startswith("/site/") and file.is_file():
            return route.fulfill(path=file)
        return route.fulfill(status=404)

    try:
        page.route("**/*", serve)
        page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
        page.add_init_script("localStorage.setItem('gaworld-lang', 'zh-CN')")
        page.goto(BASE + "/site/dashboard/settings.html")
        page.wait_for_function("getLocale() === 'zh-CN'")
        page.locator('[data-path="sim_days"]').wait_for()
        yield page, writes
        assert not errors
    finally:
        page.close()


@pytest.mark.parametrize("settings", [{"width": 375, "height": 700}], indirect=True)
def test_mobile_editor_leaves_room_for_fields_and_section_switching(settings):
    page, _ = settings
    assert page.locator(".set-main").evaluate("el => el.clientHeight") > 300
    for selector in ("html", ".set-main", ".set-bottom"):
        assert page.locator(selector).evaluate("el => el.scrollWidth <= el.clientWidth")
    assert page.locator("#setSave").evaluate("el => el.getBoundingClientRect().bottom <= innerHeight")
    picker = page.locator("#setSectionSelect")
    assert picker.locator('optgroup option[value="economy"]').count() == 1
    picker.select_option("economy")
    assert "经济系统" in page.locator(".set-section-title").inner_text()


def test_group_search_crosses_sections_and_navigation_exits_results(settings):
    page, _ = settings
    search = page.locator("#setSearch")
    search.fill("宏观调节")
    page.locator('[data-path="economy.inflation"]').wait_for()
    assert page.locator('[data-path="economy.tax"]').is_visible()
    assert not page.locator('[data-path="sim_days"]').count()
    page.locator('#setRail [data-tab="simulation"]').click()
    assert not search.input_value()
    assert page.locator('[data-path="agent_ids"]').is_visible()
    page.locator('#setRail [data-tab="economy"]').click()
    page.locator("#setOnlyOverridden").check()
    assert page.locator('[data-path="sim_days"]').is_visible()
    assert page.locator('[data-path="agent_ids"]').is_hidden()
    page.locator('#setRail [data-tab="simulation"]').click()
    assert not page.locator("#setOnlyOverridden").is_checked()
    page.evaluate("setLocale('en', false)")
    assert "Simulation run" in page.locator(".set-section-title").inner_text()


def test_invalid_fields_block_saving_and_only_real_changes_are_sent(settings):
    page, writes = settings
    days = page.locator('[data-path="sim_days"]')
    agents = page.locator('[data-path="agent_ids"]')
    save = page.locator("#setSave")
    days.fill("")
    assert days.get_attribute("aria-invalid") == "true"
    assert save.is_disabled()
    days.fill("9")
    assert days.get_attribute("aria-invalid") != "true"
    agents.fill("[")
    assert agents.get_attribute("aria-invalid") == "true"
    assert save.is_disabled()
    agents.fill("7")
    assert save.is_disabled()
    assert "JSON" in page.locator(".set-row.is-bad .set-warn").inner_text()
    agents.fill("[7]")
    assert agents.get_attribute("aria-invalid") != "true"
    assert save.is_enabled()
    page.locator(".set-pending-card summary").click()
    assert page.locator(".set-pending-values").is_visible()
    # The saved value is 5, even though the code default is 2.
    assert page.locator(".set-pending-values s").inner_text() == "5"
    assert page.locator(".set-pending-values b").inner_text() == "9"
    page.locator(".set-pending-card summary").click()
    with page.expect_response(BASE + "/api/settings/save"):
        save.click()
    page.locator(".set-pending-values").wait_for(state="detached")
    assert save.is_disabled()
    assert writes == [("/api/settings/save", {"config": {"sim_days": 9}})]


def test_pending_edit_can_be_revisited_and_undone_without_an_api_write(settings):
    page, writes = settings
    page.locator('[data-step="1"]').click()
    assert page.locator('[data-path="sim_days"]').input_value() == "6"
    page.locator('#setRail [data-tab="economy"]').click()
    page.locator('[data-path="economy.tax"]').fill("0.2")
    page.locator("#setExpand").click()
    assert page.locator('[data-path="economy.tax"]').is_hidden()
    page.locator(".set-pending-card summary").click()
    page.locator('[data-jump="economy.tax"]').click()
    assert page.locator('[data-path="economy.tax"]:focus').input_value() == "0.2"
    page.locator(".set-pending-card summary").click()
    page.locator('[data-undo="economy.tax"]').click()
    assert page.locator('[data-path="economy.tax"]').input_value() == "0.1"
    assert page.locator(".set-pending-values b").text_content() == "6"
    page.locator("#setDiscard").click()
    assert page.locator("#setDiscard").is_disabled()
    assert page.locator("#setSave").is_disabled()
    assert not writes


def test_partial_save_keeps_rejected_fields_for_correction(settings):
    page, _ = settings
    data = page.evaluate("async () => (await fetch('/api/settings/overview')).json()")
    page.locator('[data-path="sim_days"]').fill("9")
    page.locator('[data-path="agent_ids"]').fill("[8]")

    def partial_save(route):
        data["tree"]["sim_days"] = 9
        route.fulfill(json={**data, "saved": True, "applied": ["sim_days"], "dropped": ["agent_ids"]})

    page.route(BASE + "/api/settings/save", partial_save, times=1)
    with page.expect_response(BASE + "/api/settings/save"):
        page.locator("#setSave").click()
    page.locator('[data-undo="sim_days"]').wait_for(state="detached")
    assert page.locator('[data-path="agent_ids"]').input_value() == "[8]"
    assert page.locator(".set-pending-values b").text_content() == "[8]"
    assert page.locator("#setSave").is_enabled()


def test_cancel_reload_then_reset_one_field_keeps_other_drafts(settings):
    page, writes = settings
    agents = page.locator('[data-path="agent_ids"]')
    agents.fill("[8]")
    dialogs = []

    def cancel(dialog):
        dialogs.append(dialog.type)
        dialog.dismiss()

    page.once("dialog", cancel)
    page.locator("#setReload").click()
    assert dialogs == ["confirm"]
    assert agents.input_value() == "[8]"
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(BASE + "/api/settings/reset"):
        page.locator('[data-revert="sim_days"]').click()
    page.locator('[data-revert="sim_days"]').wait_for(state="detached")
    assert writes == [("/api/settings/reset", {"paths": ["sim_days"]})]
    assert page.locator('[data-path="sim_days"]').input_value() == "2"
    assert agents.input_value() == "[8]"
    assert page.locator("#setSave").is_enabled()


@pytest.mark.parametrize("retry", [False, True], ids=["success", "retry-global"])
def test_mixed_save_keeps_world_routing_out_of_the_global_patch(settings, retry):
    page, writes = settings
    page.locator('[data-path="sim_days"]').fill("3")
    page.locator('#setRail [data-tab="llm"]').click()
    page.locator("#setDefaultProvider").select_option("model_b")

    def fail_global_save(route):
        writes.append(("/api/settings/save", route.request.post_data_json))
        route.fulfill(status=503, json={"error": "Global save unavailable"})

    if retry:
        page.route(BASE + "/api/settings/save", fail_global_save, times=1)
        with page.expect_response(BASE + "/api/settings/save") as failed:
            page.locator("#setSave").click()
        assert failed.value.status == 503
        page.locator("#setSave:enabled").wait_for()
        assert page.locator(".set-pending-values").count() == 1
        assert page.locator(".set-pending-values b").text_content() == "3"

    with page.expect_response(BASE + "/api/settings/save"):
        page.locator("#setSave").click()
    page.locator(".set-pending-values").wait_for(state="detached")
    world_write = ("/api/settings/llm/routing", {"routing": {"default": "model_b"}})
    global_write = ("/api/settings/save", {"config": {"sim_days": 3}})
    assert writes == [world_write, global_write] + ([global_write] if retry else [])
    assert page.locator("#setDefaultProvider").input_value() == "model_b"
    assert page.locator("#setSave").is_disabled()
