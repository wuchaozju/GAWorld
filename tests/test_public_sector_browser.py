"""Drive government plans and historical records through the offline dashboard."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from gaworld.apps import external_systems_api as api
from gaworld.apps import kernel_api, world_paths
from gaworld.kernel import remote
from gaworld.settings.public_sector import public_sector_settings

pw = pytest.importorskip("playwright.sync_api")

SITE = Path(__file__).resolve().parents[1] / "site"
URL = "http://gaworld.test/site/dashboard/external.html?tab=public"
OVERVIEW = "/api/external-systems/overview"
CONFIG = "/api/external-systems/config"
DECREE = "/api/external-systems/public/decree"


@pytest.fixture(scope="module")
def chromium():
    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        yield browser
        browser.close()


@pytest.fixture
def panel(chromium, tmp_path, monkeypatch):
    # The real handlers read and write only this tree. Skip local environment
    # files and the user's selected city when building the starting defaults.
    config = tmp_path / "dashboard_config.json"
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(world_paths, "DASHBOARD_CONFIG_PATH", str(config))
    monkeypatch.setattr(world_paths, "current_world", lambda: None)
    monkeypatch.setattr(world_paths, "records_dir", lambda: str(tmp_path))
    monkeypatch.setattr(kernel_api, "_queue_path", lambda: str(tmp_path / "interventions.json"))

    def effective_config():
        cfg = public_sector_settings()
        world_paths.deep_update(cfg, world_paths.dashboard_config())
        return cfg

    monkeypatch.setattr(world_paths, "effective_config", effective_config)
    page = chromium.new_page(viewport={"width": 1340, "height": 860})
    page.set_default_timeout(6000)
    writes, errors = [], []

    def respond(route):
        request = route.request
        path = urlsplit(request.url).path
        if request.method == "POST":
            writes.append(path)
        if path in (CONFIG, DECREE) and request.method == "POST":
            body, status = api.handle_post(path, request.post_data_json)
            return route.fulfill(json=body, status=status)
        if path == OVERVIEW:
            body, status = api.handle_get(path)
            return route.fulfill(json=body, status=status)
        if path in {"/api/worlds", "/api/auth/me"}:
            return route.fulfill(json={"mode": "single"})
        if path.startswith("/site/"):
            asset = (SITE / path.removeprefix("/site/")).resolve()
            if asset.is_relative_to(SITE) and asset.is_file():
                return route.fulfill(path=asset)
        return route.abort()

    page.route("**/*", respond)
    page.on("pageerror", lambda error: errors.append(str(error)))
    yield page, config, writes
    page.close()
    assert not errors


def _save_and_reload(page):
    with page.expect_response("**" + CONFIG) as posted:
        page.locator("#pubApply").click()
    assert posted.value.ok and posted.value.json()["saved"]
    pw.expect(page.locator("#extStatus.ok")).to_be_visible()
    page.reload()
    pw.expect(page.locator("#pubPlan")).to_be_visible()


def _expect_blocked(page, writes):
    button = page.locator("#pubApply")
    if button.is_enabled():
        button.click()
        pw.expect(page.locator("#extStatus.err")).to_be_visible()
    assert not writes


def test_console_government_search_keeps_unsaved_form(panel):
    page, config, writes = panel
    page.goto("http://gaworld.test/site/console/index.html#external")
    frame = page.frame_locator('iframe[title="external"]')
    frame.locator("#ivNote").fill("暂存的货币干预")
    page.locator("#quickSwitchBtn").click()
    page.locator("#quickSearch").fill("政府")
    page.locator("#quick-tab-government").click()
    page.wait_for_url("**#external?tab=public")
    pw.expect(frame.locator("#pubPlan")).to_be_visible()
    frame.locator("#pubGovernment").select_option("welfare")
    frame.locator("#extTab-currency").click()
    page.wait_for_url("**#external")
    pw.expect(frame.locator("#ivNote")).to_have_value("暂存的货币干预")
    frame.locator("#extTab-public").click()
    pw.expect(frame.locator("#pubGovernment")).to_have_value("welfare")
    assert not config.exists() and not writes


def test_read_only_legacy_history_labels_missing_evidence(panel, tmp_path, monkeypatch):
    page, config, writes = panel
    monkeypatch.setattr(api, "_panel_context", lambda: {"world_id": "archived", "can_edit": False})
    row = {"day": 1, "government": "welfare", "effective_policies": {"min_hourly_wage": 14}}
    (tmp_path / "public_sector.daily.jsonl").write_text(json.dumps(row) + "\n")
    page.goto(URL)
    pw.expect(page.locator("#pubRun")).to_contain_text("没有运行编号")
    pw.expect(page.locator("#pubRun")).to_contain_text("未保存当时的完整政策")
    pw.expect(page.locator("#pubRun td.num")).to_have_text(["—", "14"])
    pw.expect(page.locator("#pubPayouts tbody tr").first.locator("td")).to_have_text(["—", "—", "—"])
    for control in ("#pubEnabled", "#pubApply", "#pubAdd", '[data-pick="welfare"]'):
        pw.expect(page.locator(control)).to_be_disabled()
    page.locator('[data-jump="pubRun"]').click()
    pw.expect(page.locator("#pubRun")).to_be_focused()
    assert not writes and not config.exists()


def test_plan_validation_preview_save_and_remove(panel):
    page, config, writes = panel
    page.goto(URL)
    pw.expect(page.locator("#extTab-public")).to_have_attribute("aria-selected", "true")
    pw.expect(page.locator("#pubEnabled")).not_to_be_checked()
    page.locator("#pubEnabled").check()
    page.locator("#pubGovernment").select_option("welfare")
    pw.expect(page.locator("#pubPreview h2")).to_have_text("福利型政府")
    pw.expect(page.locator("#pubRun")).to_have_count(0)

    rows = page.locator("#pubSchedule [data-row]")
    for government, note in [("minimal", "后任"), ("baseline", "过渡")]:
        page.locator("#pubAdd").click()
        rows.last.locator('[data-entry="day"]').fill("25")
        rows.last.locator("select").select_option(government)
        rows.last.locator('[data-entry="note"]').fill(note)
    pw.expect(page.locator("#pubScheduleError")).to_contain_text("25")
    _expect_blocked(page, writes)
    rows.last.locator('[data-entry="day"]').fill("7")
    pw.expect(page.locator("#pubScheduleError")).to_be_empty()
    pw.expect(page.locator("#pubPreview li b")).to_have_text(["福利型政府", "现行体制", "小政府"])
    assert not config.exists()

    _save_and_reload(page)
    saved = json.loads(config.read_text())["public_sector"]
    assert saved["enabled"] and saved["government"] == "welfare"
    assert saved["schedule"] == [
        {"day": 7, "government": "baseline", "note": "过渡"},
        {"day": 25, "government": "minimal", "note": "后任"},
    ]
    pw.expect(rows.first.locator('[data-entry="day"]')).to_have_value("7")
    pw.expect(rows.last.locator('[data-entry="note"]')).to_have_value("后任")
    rows.first.locator("[data-remove]").click()
    _save_and_reload(page)
    pw.expect(rows).to_have_count(1)
    pw.expect(rows.first.locator("select")).to_have_value("minimal")
    assert writes == [CONFIG, CONFIG]


def test_edit_nullable_policy_and_pair_then_restore_inheritance(panel):
    page, config, writes = panel
    page.goto(URL)
    profile = page.locator('[data-profile="baseline"]')
    threshold = profile.locator('[data-path$=".income_tax_exemption"]')
    limits = profile.locator('[data-path$=".medical_reimbursement"]')
    page.locator("#pubProfiles > summary").click()
    profile.locator("summary").click()
    threshold.fill("7200")
    limits.first.fill("0.6")
    _expect_blocked(page, writes)
    limits.last.fill("0.3")
    _expect_blocked(page, writes)
    limits.last.fill("0.8")
    pw.expect(page.locator("#pubComparison")).to_contain_text("60%–80%")
    _save_and_reload(page)
    stored = json.loads(config.read_text())["public_sector"]["governments"]["baseline"]
    assert stored["policies"] == {"income_tax_exemption": 7200, "medical_reimbursement": [0.6, 0.8]}

    page.locator("#pubProfiles > summary").click()
    profile.locator("summary").click()
    pw.expect(threshold).to_have_value("7200")
    for field in (threshold, limits.first, limits.last):
        field.clear()
    _save_and_reload(page)
    stored = json.loads(config.read_text())["public_sector"]["governments"]["baseline"]
    assert stored["policies"] == {"income_tax_exemption": None, "medical_reimbursement": None}
    pw.expect(threshold).to_have_value("")
    pw.expect(limits.last).to_have_value("")
    assert writes == [CONFIG, CONFIG]


def test_live_decree_checks_bounds_and_keeps_next_run_draft(panel, tmp_path):
    page, config, writes = panel
    queue = tmp_path / "interventions.json"
    registered = [api.SWITCH_INTERVENTION, api.DECREE_INTERVENTION]
    queue.write_text(
        json.dumps({"active": True, "pid": os.getpid(), "registered": registered, "pending": []})
    )
    page.goto(URL)
    page.locator("#pubEnabled").check()
    page.locator("#pubGovernment").select_option("welfare")
    page.locator("#pubAdd").click()
    page.locator('[data-entry="note"]').fill("下一届试点")

    page.locator("#pubLever").select_option("medical_reimbursement")
    page.locator("#pubValueLow").fill("0.7")
    page.locator("#pubValueHigh").fill("0.5")
    page.locator("#pubDecree").click()
    pw.expect(page.locator("#extStatus.err")).to_contain_text("下限")
    assert not writes and not remote.read(str(queue))["pending"]

    page.locator("#pubValueHigh").fill("0.95")
    page.locator("#pubDecreeNote").fill("调整报销")
    with page.expect_response("**" + DECREE) as response:
        page.locator("#pubDecree").click()
    assert response.value.status == 202
    pw.expect(page.locator("#extStatus.ok")).to_be_visible()
    (item,) = remote.read(str(queue))["pending"]
    assert item["name"] == api.DECREE_INTERVENTION
    assert item["kwargs"] == {
        "lever": "medical_reimbursement",
        "value": [0.7, 0.95],
        "note": "调整报销",
        "broadcast": False,
    }
    pw.expect(page.locator("#pubEnabled")).to_be_checked()
    pw.expect(page.locator("#pubGovernment")).to_have_value("welfare")
    pw.expect(page.locator('[data-entry="note"]')).to_have_value("下一届试点")
    pw.expect(page.locator("#pubApply")).to_be_enabled()
    assert writes == [DECREE] and not config.exists()


def test_mobile_history_stays_separate_from_next_run(panel, tmp_path):
    page, config, writes = panel
    config.write_text('{"country":{"standards":[{"lever":"pension_daily","daily":135}]}}')

    def record(table, **fields):
        row = {"run": "term-b", "day": 9, **fields}
        with (tmp_path / f"public_sector.{table}.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")

    record("change", government="welfare", name="北城旧政府", source="election")
    record(
        "daily",
        government="welfare",
        target_policies={"min_hourly_wage": 31},
        effective_policies={"min_hourly_wage": 24},
        transfers={"pension_daily": 380},
        recipients={"pension_daily": 2},
        transfers_total=380,
        government_balance=830,
    )
    record("opinion", residents=32, mean_support=0.65, mean_trust=0.46, top_grievances=["登记等待过久"])
    record(
        "election",
        candidates=["welfare", "minimal"],
        names={"welfare": "北城旧政府", "minimal": "候选政府"},
        counts={"welfare": 13, "minimal": 19},
        weighted={"welfare": 11.25, "minimal": 9.6},
        cast=32,
        winner="welfare",
    )
    record("commitment", event="made", lever="pension_daily", floor=190, note="保留养老补贴")
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    page.goto(URL)
    pw.expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    pw.expect(page.locator("#pubPreview")).to_contain_text("135")
    pw.expect(page.locator("#pubEnabled")).not_to_be_checked()
    page.locator('[data-pick="welfare"]').click()
    pw.expect(page.locator("#pubGovernment")).to_have_value("welfare")
    pw.expect(page.locator("#pubPreview h2")).to_have_text("福利型政府")
    pw.expect(page.locator("#pubComparison td.is-current", has_text="135")).to_have_count(1)
    pw.expect(page.locator("#pubRun .ext-gov b")).to_have_text("北城旧政府")
    pw.expect(page.locator("#pubRun td.num").first).to_have_text("31")
    pw.expect(page.locator("#pubRun td.num").last).to_contain_text("24")
    pw.expect(page.locator("#pubFiscal")).to_contain_text("380")
    pension = page.locator('#pubPayouts tr:has(th:first-child:has-text("养老金"))')
    pw.expect(pension.locator("td").first).to_have_text("2")
    pw.expect(page.locator("#pubOpinion")).to_contain_text("65%")
    pw.expect(page.locator("#pubOpinion")).to_contain_text("登记等待过久")
    winner = page.locator("#pubElections .pub-winner")
    pw.expect(winner).to_contain_text("13 票")
    pw.expect(winner).to_contain_text("11.25")
    pw.expect(page.locator("#pubElections")).to_contain_text("保留养老补贴")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    page.evaluate("setLocale('en')")
    pw.expect(page.locator("#extTab-public")).to_contain_text("Government and policy")
    pw.expect(winner).to_contain_text("13 votes")
    pw.expect(page.locator("#pubGovernment")).to_have_value("welfare")
    page.locator("#pubAdd").click()
    page.locator("#pubOptions > summary").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not writes
