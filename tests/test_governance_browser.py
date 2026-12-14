"""Drive the workbench through the governance dispatcher with isolated storage."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from gaworld.apps import governance_api as api
from gaworld.apps import organization_comparison_api as comparisons
from gaworld.research.organization_intelligence.comparison.store import Store
from gaworld.worlds import paths

ROOT = Path(__file__).resolve().parents[1]
URL = "http://gaworld.test/site/dashboard/research.html?tab=governance"


@pytest.fixture(scope="module")
def chromium():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def lab(chromium, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "run_root", lambda: str(tmp_path))
    monkeypatch.setattr(api, "_JOBS", api.JobStore("governance"))
    monkeypatch.setattr(api, "_providers", lambda: [{"name": "fixture", "model": "fake"}])
    monkeypatch.setattr(comparisons, "database", lambda: Store(tmp_path / "studies"))
    monkeypatch.setattr(comparisons, "providers", api._providers)
    monkeypatch.setattr(
        comparisons.common, "population", lambda: [{"id": i, "name": f"m{i}"} for i in range(1, 13)]
    )
    monkeypatch.setattr(
        comparisons.common, "model_info", lambda name="": dict(api._providers()[0], fingerprint="frozen")
    )
    monkeypatch.setattr(
        api, "_model", lambda *args: ({"provider": "fixture", "model": "fake"}, lambda _: '{"action":"a"}')
    )
    page = chromium.new_page(viewport={"width": 1280, "height": 900})
    page.set_default_timeout(6000)
    writes, errors = [], []

    def respond(route):
        path = urlsplit(route.request.url).path
        if route.request.method == "POST":
            writes.append(path)
        if path.startswith((api.PREFIX, comparisons.PREFIX)):
            handler = api if path.startswith(api.PREFIX) else comparisons
            if route.request.method == "POST":
                reply, status = handler.handle_post(path, route.request.post_data_json)
            else:
                reply, status = handler.handle_get(path)
            return route.fulfill(json=reply, status=status)
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path.startswith("/api/"):
            return route.fulfill(json={"providers": [], "members": []})
        asset = (ROOT / path.lstrip("/")).resolve()
        if asset.is_relative_to(ROOT) and asset.is_file():
            return route.fulfill(path=asset)
        return route.abort()

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", respond)
    yield page, writes
    page.close()
    assert not errors


@pytest.mark.parametrize(("width", "variant"), [(390, "dashboard"), (1280, "dashboard"), (1100, "terminal")])
def test_offline_trial_history_trace_handoff_and_export(lab, width, variant):
    page, writes = lab
    page.set_viewport_size({"width": width, "height": 850})
    url = URL.replace("dashboard", variant)
    page.goto(url)
    page.wait_for_selector("#govRun:enabled")
    assert page.locator("#govScenarios button").count() == 5
    assert page.locator("#govArms input:disabled").count() == 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not writes
    page.locator("#govRun").click()
    page.wait_for_url(url + "&gov=gov-*")
    page.locator("#govResult").wait_for()
    assert page.locator(".gov-row").count() == 5
    assert page.locator(".gov-row small").count() == 4
    assert page.locator("#govTable tbody tr").count() == 4
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.reload()
    page.wait_for_selector("#govNext:enabled")
    page.locator("#govMeasure").select_option("missed")
    page.locator("#govTreatment").select_option("backup")
    page.locator("#govPair").select_option(label="47")
    trace = page.locator("#govTrace section").last
    trace.locator("summary").first.click()
    trace.locator("details details summary").first.click()
    assert "后备人选" in trace.locator("details details p").first.inner_text()
    with page.expect_download() as download:
        page.locator("#govExport").click()
    saved = json.loads(download.value.path().read_text())
    assert saved["id"] in page.url
    assert len(saved["trials"]) == 10 and saved["config"]["mode"] == "offline"
    page.locator("#govTransfer").click()
    page.locator("#ocMaterial").wait_for()
    assert "后备人选" in page.locator("#ocMaterial").input_value()
    assert saved["id"] in page.locator("#ocRuleContext a").get_attribute("href")
    assert "后备人选" in page.locator("#ocRules textarea").input_value()
    assert "tab=organization-intelligence" in page.url and "gov=" not in page.url
    page.locator("#ocMaterial").fill("我的草稿")
    page.locator("#rwTabGovernance").click()
    assert saved["id"] in page.url
    page.locator("#govTransfer").click()
    assert "保留" in page.locator("#govTransferNote").inner_text()
    assert page.locator("#ocMaterial").input_value() == "我的草稿"
    page.locator("#govTransferNote button").first.click()
    assert page.locator("#ocMaterial").input_value().startswith("我的草稿\n\n")
    assert page.locator("#ocEditor").is_hidden()
    page.locator("#rwTabGovernance").click()
    page.locator("#govNext").click()
    assert page.locator("#govSeed").input_value() == "52"
    assert page.url == url
    assert writes == [api.PREFIX + "/run"]
    page.locator("#govHistory button").click()
    page.wait_for_selector("#govDelete:enabled")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#govDelete").click()
    page.locator("#govForm").wait_for()
    assert page.locator("#govHistory button").count() == 0


def test_custom_rule_is_inert_and_explicit_model_budget_survives_locale_switch(lab):
    page, writes = lab
    page.set_viewport_size({"width": 375, "height": 820})
    page.goto(URL)
    page.locator('[data-scenario="cascade"]').click()
    page.locator("#govMode").select_option("llm")
    page.locator("#govProvider").select_option("fixture")
    page.locator('#govArms [value="custom"]').check()
    assert page.locator("#govRun").is_disabled()
    rule = '<img src=x onerror="alert(1)"> 只用私有信号'
    page.locator("#govCustom").fill(rule)
    page.locator("#govTrials").fill("11")
    assert page.locator("#govRun").is_disabled()
    page.evaluate("setLocale('en', false)")
    page.evaluate("document.documentElement.dataset.theme='dark'")
    assert "264" in page.locator("#govEstimate").inner_text()
    assert page.locator("#govCustom").input_value() == rule
    assert "raw evidence" in page.locator("#govQuestion").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#govTrials").fill("1")
    page.locator("#govRun").click()
    page.locator("#govResult").wait_for()
    page.locator("#govTreatment").select_option("custom")
    assert rule in page.locator("#govTrace").inner_text()
    assert not page.locator("#govTrace img").count()
    assert not page.locator(".gov-row small").count()
    assert "fixture" in page.locator("#govRunMeta").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#govTransfer").click()
    assert page.locator("#ocRules textarea").input_value() == rule
    assert not page.locator("#ocCompare img, #ocRules img").count()
    assert ".en.md" in page.locator("#ocGuide").get_attribute("href")
    page.locator("#rwTabGovernance").click()
    page.locator("#govEdit").click()
    assert page.locator("#govCustom").input_value() == rule
    assert page.locator("#govProvider").input_value() == "fixture"
    assert writes == [api.PREFIX + "/run"]


def test_search_all_families_link_and_factorial_reading(lab):
    page, writes = lab
    page.goto(URL)
    page.wait_for_selector("#govRun:enabled")
    assert page.locator("#govFamily option").count() == 5
    for key in ("collective", "cognition", "teams", "incentives", "institutions"):
        page.locator("#govFamily").select_option(key)
        assert page.locator("#govScenarios button").count() == 5
    page.locator("#govFind").fill("相关性忽视")
    page.locator("#govFind").press("Enter")
    assert not writes and page.url.endswith("gov_scenario=correlation")
    page.reload()
    page.wait_for_selector("#govRun:enabled")
    assert page.locator("#govFamily").input_value() == "cognition"
    assert "restud" in page.locator("#govSource").get_attribute("href")
    page.locator("#govRun").click()
    page.locator("#govResult").wait_for()
    assert "-50" in page.locator("#govInteraction").inner_text()
    assert "95%" in page.locator("#govInteraction").inner_text()
    assert "gov_scenario" not in page.url
    page.locator("#govEdit").click()
    page.locator("#govArms [value=independent]").uncheck()
    page.locator("#govRun").click()
    page.locator("#govResult").wait_for()
    assert "选齐四组" in page.locator("#govInteraction").inner_text()
    page.locator("#govEdit").click()
    page.evaluate("setLocale('en', false)")
    page.locator("#govFind").fill("Goodhart")
    page.locator("#govMatches button").click()
    page.locator("#govRun").click()
    page.locator("#govResult").wait_for()
    page.locator("#govMeasure").select_option("surplus")
    assert "%" not in page.locator("#govChart b").first.inner_text()
    assert page.locator("#govChart .gov-signed").count()
    assert not page.locator("#govResult").inner_text().count("gov.")
    assert writes == [api.PREFIX + "/run"] * 3


def test_rule_library_native_and_text_only_retest(lab):
    page, writes = lab
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(URL)
    page.wait_for_selector("#govRun:enabled")
    page.locator("#govRun").click()
    page.wait_for_selector("#govSaveRule:enabled")
    for arm in ("owner", "backup"):
        page.locator("#govTreatment").select_option(arm)
        page.locator("#govNote").fill("<em>private note</em>")
        page.locator("#govSaveRule").click()
        page.wait_for_selector("#govSaveNote button")
        page.wait_for_selector("#govSaveRule:enabled")
    page.reload()
    page.wait_for_selector("#govSaveRule:enabled")
    page.locator("#govLibrary summary").first.click()
    assert page.locator("#govShelf .gov-entry").count() == 2
    entry = page.locator("#govShelf .gov-entry").first
    entry.locator("summary").click()
    assert "<em>private note</em>" in entry.inner_text()
    assert entry.locator("em").count() == 0
    entry.get_by_text("按原机制复验").click()
    assert page.locator("#govSeed").input_value() == "52"
    assert page.locator("#govArms input:checked").count() == 2
    assert page.locator("#govArms [value=backup]").is_checked()
    page.locator("#govLibrary summary").first.click()
    for checkbox in page.locator("#govShelf input").all():
        checkbox.check()
    page.locator("#govApply").click()
    page.locator("[data-scenario=cascade]").click()
    assert page.locator("#govMode").input_value() == "llm"
    assert page.locator("#govBundleRules li").count() == 2
    assert page.locator("#govArms input:checked").count() == 2
    assert len(writes) == 3
    page.locator("#govRun").click()
    page.locator("#govOrigins").wait_for()
    assert page.locator("#govSources .gov-evidence").count() == 2
    assert "private note" not in page.locator("#govTrace").text_content()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#govNext").click()
    assert page.locator("#govBundleRules li").count() == 2
    page.locator("#govLibrary summary").first.click()
    entry.locator("summary").click()
    page.once("dialog", lambda dialog: dialog.accept())
    entry.get_by_text("删除制度").click()
    page.wait_for_selector("#govCount:text-is('1')")
    assert page.locator("#govRun").is_disabled()
    page.locator("#govDetach").click()
    assert page.locator("#govCustom").is_visible()
    assert len(writes) == 5


def test_shared_library_to_matched_study_and_reopen(lab):
    page, writes = lab
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(URL)
    page.locator("#govRun").click()
    page.wait_for_selector("#govSaveRule:enabled")
    for count, arm in enumerate(("owner", "backup"), start=1):
        page.locator("#govTreatment").select_option(arm)
        page.locator("#govNote").fill("not for the prompt")
        page.locator("#govSaveRule").click()
        page.wait_for_selector(f"#govCount:text-is('{count}')")
    page.goto(URL.replace("governance", "organization-intelligence"))
    page.wait_for_selector("#govCount:text-is('2')")
    page.locator("#ocBrowseRules").click()
    page.locator("#govShelf input").first.check()
    page.locator("#govSend").click()
    page.locator("#ocMethodName").fill("我的组织")
    page.locator("#ocRules textarea").fill("我的修改")
    page.locator("#ocBrowseRules").click()
    page.locator("#govShelf input").last.check()
    page.locator("#govSend").click()
    page.locator("#govShelfNote button").first.click()
    assert page.locator("#ocMethodName").input_value() == "我的组织"
    assert page.locator("#ocRules textarea").count() == 2
    assert page.locator("#ocRules textarea").first.input_value() == "我的修改"
    assert page.locator("#ocRuleContext a").count() == 1
    page.locator("#ocReviewRules").click()
    assert page.locator("#ocRules textarea").first.evaluate("e => document.activeElement === e")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert writes == [api.PREFIX + "/run", api.PREFIX + "/library", api.PREFIX + "/library"]
    page.locator("#ocAdopt").click()
    assert page.locator("#ocFactors input:checked").count() == 1
    assert page.locator('[data-oc-factor="rules"]').is_checked()
    assert "治理规则" in page.locator("#ocScopeNote").inner_text()
    assert "对照组不附加规则" in page.locator("#ocRuleContrast").inner_text()
    assert page.locator("#ocRandomNote").is_hidden()
    page.locator('[data-oc-factor="topology"]').check()
    page.locator('[name="ocBaseline"][value="random"]').check()
    assert page.locator("#ocRuleContrast").is_hidden()
    assert page.locator("#ocRandomNote").is_visible()
    page.locator('[data-oc-factor="topology"]').uncheck()
    assert page.locator("#ocRuleContrast").is_visible()
    assert page.locator("#ocCompare .oc-rules-preview").count() == 1
    page.locator("#ocNext").click()
    page.locator("#ocCount").fill("1")
    page.locator("#ocBuiltin").click()
    page.locator("#ocNext").click()
    with page.expect_response(lambda response: response.url.endswith(comparisons.PREFIX)) as reply:
        page.locator("#ocSave").click()
    record = reply.value.json()
    assert reply.value.status == 201, record
    protocol = record["protocol"]
    assert protocol["scope"] == "rules"
    assert protocol["scope_factors"]["candidate"] == ["rules"]
    assert protocol["baseline_kind"] == protocol["candidate"]["topology"]["kind"] == "full"
    assert protocol["baseline"]["rules"] == []
    assert len(protocol["candidate"]["rules"]) == 2
    assert "not for the prompt" not in json.dumps(protocol)
    assert record["rows"] == [] and record["status"] == "draft"
    page.wait_for_url("**&comparison=" + record["id"])
    page.reload()
    page.locator("#ocRun").wait_for()
    page.locator("#rwTabGovernance").click()
    assert "comparison=" not in page.url
    page.locator("#govLibrary summary").first.click()
    page.locator("#govShelf input").first.check()
    page.locator("#govSend").click()
    assert "存档" in page.locator("#govShelfNote").inner_text()
    page.locator('[data-oc-step="0"]').click()
    assert record["id"] in page.url
    assert page.locator("#ocRules textarea").count() == 2
    assert page.locator("#ocRuleContext a").count() == 1
    assert page.locator("#ocMethodName").input_value() == "我的组织"
    page.locator("#rwTabGovernance").click()
    page.locator("#govHistory button").first.click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#govDelete").click()
    page.wait_for_selector("#govForm")
    page.locator('[data-oc-step="0"]').click()
    assert page.locator("#ocRuleContext a").count() == 0
    assert "原实验已删除" in page.locator("#ocRuleContext").inner_text()
    assert page.locator("#ocRules textarea").count() == 2
    assert not any(p.endswith(("/analyze", "/run")) for p in writes[3:])
