"""Exercise the city, population and country views in a temporary installation."""

import re
import shutil
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from gaworld.apps import city_api, dashboard_server, population_api, world_paths
from gaworld.city import bundle
from gaworld.city.agents import add_agent, add_population
from gaworld.city.bundle import CityBundle, city_root, new_manifest
from gaworld.interview import roster


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(city_api, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(city_api, "DASHBOARD_CONFIG", tmp_path / "dashboard_config.json")
    monkeypatch.setattr(roster, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(population_api.job_store, "root", lambda: tmp_path / "population-jobs")
    monkeypatch.setattr(population_api, "_JOBS", {})
    monkeypatch.setattr(population_api, "_LAST_POPULATION", {})
    site = Path(__file__).resolve().parents[1] / "site"
    shutil.copytree(site / "dashboard", tmp_path / "site/dashboard")
    shutil.copytree(site / "console", tmp_path / "site/console")
    for asset in (
        "tokens.css",
        "theme.js",
        "url.js",
        "brand.css",
        "city-lab.css",
        "community/context.js",
        "community/navigation.js",
    ):
        target = tmp_path / "site" / asset
        target.parent.mkdir(exist_ok=True)
        shutil.copy(site / asset, target)
    for slug in ("东港", "西港"):
        manifest = new_manifest(slug=slug, name=slug, display_name=slug, place={}, scale="small")
        city = CityBundle(city_root(tmp_path) / slug, manifest)
        city.save()
        for index in (1, 2):
            add_agent(city, name=f"{slug}居民{index}", age=24 + index, seed=index)
    with ThreadingHTTPServer(("127.0.0.1", 0), dashboard_server.DashboardHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def test_create_assign_publish_withdraw_and_reload(dashboard):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(dashboard + "/site/dashboard/countries.html")
        pw.expect(page.locator("#countryTotals")).to_have_text("2 座城市 · 4 名建档居民")
        page.get_by_text("创建国家", exact=True).first.click()
        page.get_by_label("国家名称").fill("群岛国")
        page.get_by_role("button", name="创建国家").click()
        pw.expect(page.locator("#countrySelect")).to_have_value("custom-群岛国")
        for slug in ("东港", "西港"):
            page.locator("#assignCity").select_option(slug)
            page.locator("#assignCountry").select_option("custom-群岛国")
            page.get_by_role("button", name="保存归属").click()
            pw.expect(page.locator("#countryCities")).to_contain_text(slug)
        pw.expect(page.locator("#countryTotals")).to_have_text("2 座城市 · 4 名建档居民")
        page.locator("#daily").fill("35")
        page.get_by_role("button", name="发布标准").click()
        pw.expect(page.locator("#policyList")).to_contain_text("35 元")
        page.reload()
        pw.expect(page.locator("#policyVersion")).to_have_text("当前版本 v1")
        pw.expect(page.locator("#countryCities tr")).to_have_count(2)
        page.get_by_role("button", name="撤回此项标准").click()
        pw.expect(page.locator("#policyVersion")).to_have_text("当前版本 v2")
        pw.expect(page.locator("#policyList")).to_contain_text("尚无生效")
        page.evaluate("setLocale('en')")
        pw.expect(page.get_by_role("heading", level=1)).to_have_text("Countries and governance")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errors
        browser.close()


def test_city_console_navigation_preserves_forms_and_selected_places(dashboard):
    import requests

    pw = pytest.importorskip("playwright.sync_api")
    country = requests.post(dashboard + "/api/countries", json={"name": "群岛国"}).json()
    requests.post(
        dashboard + "/api/countries/assign", json={"city": "东港", "country": country["id"]}
    ).raise_for_status()
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(dashboard + "/console#city")
        frame = page.frame_locator('iframe[title="city"]')
        cities = frame.get_by_role("tab", name="城市管理")
        population = frame.locator("#tabPopulation")
        governance = frame.get_by_role("tab", name="国家与治理")
        frame.get_by_label("地名", exact=True).fill("建城草稿")
        cities.focus()
        cities.press("ArrowRight")
        pw.expect(population).to_be_focused()
        pw.expect(population).to_have_attribute("aria-selected", "true")
        population.press("ArrowRight")
        pw.expect(governance).to_be_focused()
        pw.expect(frame.locator("#countrySelect")).to_have_value(country["id"])
        pw.expect(page).to_have_url(re.compile(r"#city\?.*tab=countries"))
        frame.locator("#daily").fill("19")
        frame.get_by_role("link", name="东港", exact=True).click()
        pw.expect(frame.locator("#cityDetailCard")).to_be_focused()
        pw.expect(frame.locator("#cityName")).to_have_value("建城草稿")
        page.go_back()
        pw.expect(governance).to_have_attribute("aria-selected", "true")
        pw.expect(frame.locator("#daily")).to_have_value("19")
        page.go_forward()
        frame.locator("#cityDetail").get_by_role("link", name="群岛国").click()
        pw.expect(frame.locator("#daily")).to_have_value("19")
        pw.expect(governance).to_have_attribute("aria-selected", "true")
        pw.expect(page).to_have_url(re.compile(r"#city\?.*tab=countries"))
        page.reload()
        pw.expect(frame.locator("#countrySelect")).to_have_value(country["id"])
        frame.get_by_role("link", name="国家资料库").click()
        frame.get_by_role("link", name="返回国家与治理").click()
        pw.expect(governance).to_have_attribute("aria-selected", "true")
        pw.expect(frame.locator("#countrySelect")).to_have_value(country["id"])
        child = next(f for f in page.frames if "/city.html" in f.url)
        assert child.locator("html").get_attribute("data-theme") == "dark"
        assert child.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
        browser.close()


def _prepare_replacement(frame):
    frame.locator("#cityWriteForms details:has(#cityPopForm) > summary").click()
    frame.locator("#popSize").fill("20")
    frame.locator("#popReplace").check()
    return frame.locator('#cityPopForm button[type="submit"]')


def test_city_directory_paging_cancel_replace_and_switch_population_target(dashboard, tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    east = bundle.resolve_city("东港", root=tmp_path)
    add_population(east, size=51, seed=3)
    files = (east.state_csv_path, east.profiles_md_path, east.manifest_path)
    original = [path.read_bytes() for path in files]
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(8000)
        errors, confirmations, writes = [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda req: writes.append(req.url) if req.url.endswith("/api/city/population") else None,
        )
        page.goto(dashboard + "/console#city")
        frame = page.frame_locator('iframe[title="city"]')
        names = frame.locator('#cityList [data-slug]:not([data-slug=""]) .city-item-head b')
        frame.locator("#citySort").select_option("smallest")
        pw.expect(names).to_have_text(["西港", "东港"])
        frame.locator("#citySort").select_option("largest")
        pw.expect(names).to_have_text(["东港", "西港"])
        frame.locator('#cityList [data-slug="东港"]').click()
        rows = frame.locator("#cityAgents [data-agent-id]")
        prev = frame.locator("#cityAgentsPrev")
        next_page = frame.locator("#cityAgentsNext")
        pw.expect(rows).to_have_count(50)
        pw.expect(prev).to_be_disabled()
        next_page.click()
        pw.expect(rows).to_have_count(3)
        pw.expect(rows.first).to_have_attribute("data-agent-id", "51")
        pw.expect(rows.last).to_have_attribute("data-agent-id", "53")
        pw.expect(next_page).to_be_disabled()
        prev.click()
        pw.expect(rows.first).to_have_attribute("data-agent-id", "1")
        next_page.click()
        pw.expect(rows).to_have_count(3)
        search = frame.locator("#cityAgentsSearch")
        search.fill("东港居民1")
        pw.expect(rows).to_have_count(1)
        pw.expect(rows.first).to_contain_text("东港居民1")
        pw.expect(frame.locator("#cityPager")).to_be_hidden()
        search.clear()
        pw.expect(rows).to_have_count(50)
        pw.expect(prev).to_be_disabled()

        def cancel(dialog):
            confirmations.append(dialog.message)
            dialog.dismiss()

        submit = _prepare_replacement(frame)
        page.once("dialog", cancel)
        submit.click()
        assert len(confirmations) == 1 and all(part in confirmations[0] for part in ("东港", "53", "20"))
        frame.locator("#cityPlanPopulation").click()
        pw.expect(frame.locator("#tabPopulation")).to_have_attribute("aria-selected", "true")
        target = frame.locator("#popTarget")
        pw.expect(target).to_have_value("东港")
        target.select_option("西港")
        frame.locator("#popReturn").click()
        pw.expect(frame.locator("#cityDetailName")).to_have_text("西港")
        pw.expect(rows).to_have_count(2)
        pw.expect(rows.first).to_contain_text("西港居民1")
        pw.expect(frame.locator("#popReplace")).not_to_be_checked()
        assert not errors
        assert not writes
        browser.close()
    assert [path.read_bytes() for path in files] == original


def test_profile_job_protects_active_roster_and_city_selection(dashboard, tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    config = tmp_path / "dashboard_config.json"
    config.write_text('{"city":"东港"}', encoding="utf-8")
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(8000)
        writes = []
        page.on(
            "request",
            lambda req: writes.append(req.url) if "/api/city/" in req.url and req.method == "POST" else None,
        )
        page.route("**/api/persona-generate", lambda route: route.fulfill(json={"job_id": "sample"}))
        page.route(
            "**/api/persona-generate/jobs/sample",
            lambda route: route.fulfill(json={"status": "running", "message": "正在撰写"}),
        )
        page.goto(dashboard + "/console#city?city=东港")
        frame = page.frame_locator('iframe[title="city"]')
        frame.locator("#cityEnrichment > summary").click()
        frame.locator("#enrichIds").fill("1")
        frame.locator("#enrichStartBtn").click()
        pw.expect(frame.locator("#enrichStatus")).to_contain_text("正在撰写")
        _prepare_replacement(frame).click()
        pw.expect(frame.locator("#cityActionStatus")).to_contain_text("档案正在生成")
        frame.locator('#cityList [data-slug="西港"]').click()
        pw.expect(frame.locator("#cityDetailName")).to_have_text("西港")
        frame.locator("#cityUseBtn").click()
        pw.expect(frame.locator("#cityActionStatus")).to_contain_text("档案正在生成")
        assert not writes
        browser.close()
    assert config.read_text(encoding="utf-8") == '{"city":"东港"}'


def test_population_link_appends_the_reviewed_batch_to_the_named_city(dashboard, tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    config = tmp_path / "dashboard_config.json"
    config.write_text('{"city":"西港"}', encoding="utf-8")
    west = city_root(tmp_path) / "西港"
    original_files = {path.name: path.read_bytes() for path in west.iterdir() if path.is_file()}
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
        page.set_default_timeout(8000)
        errors, confirmations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(dashboard + "/console#population?city=东港")
        frame = page.frame_locator('iframe[title="city"]')
        population = frame.locator("#tabPopulation")
        target = frame.locator("#popTarget")
        append = frame.locator("#popAppend")
        pw.expect(population).to_have_attribute("aria-selected", "true")
        pw.expect(target).to_have_value("东港")
        pw.expect(append).to_be_disabled()
        route, _, query = urlsplit(page.url).fragment.partition("?")
        assert route == "city"
        assert parse_qs(query) == {"city": ["东港"], "tab": ["population"]}
        pw.expect(page.locator('iframe[title="population"]')).to_have_count(0)
        pw.expect(page.locator('[data-tab="city"]')).to_have_attribute("aria-selected", "true")

        frame.locator('#popPanel [data-path="size"]').fill("24")
        frame.locator('#popPanel [data-path="seed"]').fill("3")
        frame.locator('#popSteps [data-step="2"]').click()
        with page.expect_response("**/api/population/generate") as generation:
            frame.locator("#popGenerate").click()
        assert generation.value.status == 202
        job_id = generation.value.json()["job_id"]
        pw.expect(append).to_be_enabled(timeout=15000)
        first_name = frame.locator('#popRosterBody [data-person="1"] td').nth(1).inner_text()
        frame.locator("#popRosterQ").fill(first_name)
        assert frame.locator("html").evaluate("el => el.scrollWidth <= innerWidth")

        def confirm(dialog):
            confirmations.append(dialog.message)
            dialog.accept()

        page.once("dialog", confirm)
        with page.expect_response("**/api/city/population") as transfer:
            append.click()
        assert len(confirmations) == 1 and "东港" in confirmations[0] and "24" in confirmations[0]
        assert transfer.value.request.post_data_json == {"city": "东港", "population_job_id": job_id}
        assert transfer.value.ok, transfer.value.text()
        receipt = transfer.value.json()["population"]
        assert receipt["added"] == 24 and receipt["total"] == 26
        pw.expect(frame.locator("#popTransferStatus")).to_contain_text("26")
        pw.expect(append).to_be_disabled()
        frame.locator("#popReturn").click()
        pw.expect(frame.locator("#cityDetailName")).to_contain_text("东港")
        pw.expect(frame.locator('#cityAgents [data-agent-id="1"]')).to_contain_text("东港居民1")
        pw.expect(frame.locator('#cityAgents [data-agent-id="3"]')).to_contain_text(first_name)
        pw.expect(frame.locator("#cityAgentsCount")).to_contain_text("26")
        search = frame.locator("#citySearch")
        search.fill("东港")
        pw.expect(frame.locator("#cityList")).to_contain_text("东港")
        pw.expect(frame.locator("#cityList")).not_to_contain_text("西港")

        page.go_back()
        pw.expect(population).to_have_attribute("aria-selected", "true")
        pw.expect(target).to_have_value("东港")
        pw.expect(frame.locator("#popRosterQ")).to_have_value(first_name)
        pw.expect(append).to_be_disabled()
        page.go_forward()
        pw.expect(frame.locator("#tabCities")).to_have_attribute("aria-selected", "true")
        pw.expect(search).to_have_value("东港")
        pw.expect(frame.locator("#cityAgentsCount")).to_contain_text("26")

        # Replacement removes the original import. The same reviewed job may now be used again.
        submit = _prepare_replacement(frame)
        page.once("dialog", confirm)
        with page.expect_response("**/api/city/population") as replacement:
            submit.click()
        assert replacement.value.request.post_data_json["replace"] is True
        assert replacement.value.json()["population"]["total"] == 20
        pw.expect(frame.locator("#cityAgentsCount")).to_contain_text("20")
        frame.locator("#cityPlanPopulation").click()
        pw.expect(target).to_have_value("东港")
        pw.expect(append).to_be_enabled()
        page.once("dialog", confirm)
        with page.expect_response("**/api/city/population") as restored:
            append.click()
        assert restored.value.request.post_data_json == {"city": "东港", "population_job_id": job_id}
        assert restored.value.json()["population"]["total"] == 44
        pw.expect(frame.locator("#popTransferStatus")).to_contain_text("44")
        pw.expect(append).to_be_disabled()
        frame.locator("#popReturn").click()
        pw.expect(frame.locator('#cityAgents [data-agent-id="21"]')).to_contain_text(first_name)
        assert not errors
        browser.close()
    assert config.read_text(encoding="utf-8") == '{"city":"西港"}'
    assert {path.name: path.read_bytes() for path in west.iterdir() if path.is_file()} == original_files
