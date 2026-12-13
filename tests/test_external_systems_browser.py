"""Browser regressions for External Systems. No live services or real world writes."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from gaworld.apps import external_systems_api as api
from gaworld.apps import world_paths
from gaworld.settings.defaults import build_default_config

pw = pytest.importorskip("playwright.sync_api")
SITE = Path(__file__).resolve().parents[1] / "site"
PAGE = "http://gaworld.test/site/dashboard/external.html"
BASE = "/api/external-systems/"


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as driver:
        try:
            chromium = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        yield chromium
        chromium.close()


@pytest.fixture
def panel(browser, tmp_path, monkeypatch):
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(world_paths, "DASHBOARD_CONFIG_PATH", str(tmp_path / "dashboard_config.json"))
    monkeypatch.setattr(world_paths, "current_world", lambda: None)
    monkeypatch.setattr(world_paths, "records_dir", lambda: str(tmp_path / "records"))
    monkeypatch.setattr(api, "_live_run", lambda: {"running": False})

    def settings():
        cfg = build_default_config()
        world_paths.deep_update(cfg, world_paths.dashboard_config())
        return cfg

    monkeypatch.setattr(world_paths, "effective_config", settings)
    page = browser.new_page()
    page.set_default_timeout(20_000)
    writes, errors = [], []

    def serve(route):
        req = route.request
        path = urlsplit(req.url).path
        if path.startswith("/site/"):
            asset = (SITE / path.removeprefix("/site/")).resolve()
            if asset.is_relative_to(SITE) and asset.is_file():
                return route.fulfill(path=asset)
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path == BASE + "overview":
            return route.fulfill(json=api.handle_get(path)[0])
        if req.method == "POST":
            writes.append((path, req.post_data_json))
            if path in {BASE + key for key in ("config", "interventions", "interventions/cancel")}:
                result, status = api.handle_post(path, req.post_data_json)
                return route.fulfill(json=result, status=status)
        return route.abort()

    page.route("**/*", serve)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    yield page, writes
    page.close()
    assert not errors


def test_tab_drafts_and_validation(panel):
    page, writes = panel
    page.goto(PAGE)
    page.locator("#cfgQuery").fill("月起征点")
    tax = page.locator('[data-path="economy.tax.monthly_exemption"]')
    previous = tax.input_value()
    tax.fill("6500")
    tax.fill(previous)
    pw.expect(page.locator("#cfgSave")).to_be_disabled()
    tax.fill("6500")
    page.locator("#cfgChanged").check()
    pw.expect(page.locator("#extConfigTree [data-path]:visible")).to_have_count(1)
    page.locator("#ivNote").fill("留待讨论")

    page.locator("#extTab-environment").click()
    page.locator("#cfgQuery").fill("policy_events")
    events = page.locator('[data-path="policy_events"]')
    events.fill("{}")
    page.locator("#cfgSave").click()
    pw.expect(page.locator("#extStatus.err")).to_contain_text("policy_events")
    assert not writes
    page.locator("#extTab-currency").click()
    page.locator("#extRefresh").click()
    pw.expect(page.locator("#extStatus.ok")).to_be_visible()
    pw.expect(tax).to_have_value("6500")
    pw.expect(page.locator("#ivNote")).to_have_value("留待讨论")
    page.locator("#cfgSave").click()
    pw.expect(page.locator("#extStatus.ok")).to_contain_text("已保存 1 项配置")
    pw.expect(page.locator("#cfgSave")).to_be_disabled()
    assert writes == [(BASE + "config", {"config": {"economy": {"tax": {"monthly_exemption": 6500}}}})]
    page.locator("#extTab-environment").click()
    pw.expect(events).to_have_value("{}")
    pw.expect(events).to_have_attribute("aria-invalid", "true")


def test_single_cancel_and_failed_refresh(panel):
    page, writes = panel
    first, second = [api.queue_intervention({"sector_delta": {"bank": n}})["queued"]["id"] for n in (1, 2)]
    page.goto(PAGE)
    page.locator("#ivClear").click()  # Playwright dismisses an unhandled confirm.
    assert not writes
    page.locator(f'[data-cancel="{first}"]').click()
    pw.expect(page.locator("[data-cancel]")).to_have_count(1)
    assert writes == [(BASE + "interventions/cancel", {"id": first})]
    page.route("**/overview", lambda route: route.fulfill(status=503, json={"error": "offline"}), times=1)
    page.locator("#extRefresh").click()
    pw.expect(page.locator("#extStatus.err")).to_contain_text("offline")
    pw.expect(page.locator("#ivSubmit")).to_be_disabled()
    pw.expect(page.locator("#extQueue")).to_contain_text(second)
    page.locator("#extRefresh").click()
    pw.expect(page.locator("#extStatus.ok")).to_be_visible()
    pw.expect(page.locator("#ivSubmit")).to_be_enabled()


def test_read_only_and_event_filters(panel, monkeypatch):
    page, writes = panel
    monkeypatch.setattr(api, "_panel_context", lambda: {"world_id": "demo", "can_edit": False})
    events = [{"type": "natural", "severity": 0.6}, {"type": "economic", "severity": 0.2}]
    data = {"available": True, "days": [{"day": 1, "events": events}]}
    monkeypatch.setattr(api, "environment_runtime", lambda: data)
    page.set_viewport_size({"width": 360, "height": 800})
    page.emulate_media(color_scheme="dark")
    page.goto(PAGE + "?tab=environment")
    pw.expect(page.locator("#extTopMeta")).to_contain_text("demo")
    page.locator("#highOnly").check()
    pw.expect(page.locator("#eventDays .ext-event")).to_have_count(1)
    page.locator("#eventType").select_option("economic")
    pw.expect(page.locator("#eventDays .ext-event")).to_have_count(0)
    page.evaluate("setLocale('en')")
    page.locator("#extTab-environment").press("ArrowLeft")
    pw.expect(page.locator("#ivSubmit")).to_be_disabled()
    pw.expect(page.locator("#cfgQuery")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not writes


def test_probe_does_not_follow_changed_endpoint(panel):
    page, _ = panel
    page.goto(PAGE + "?tab=services")
    targets = api.overview()["services"]["runtime"]["targets"]
    for target in targets:
        target.update(status="ok", latency_ms=3, detail="HTTP 200")
    page.route("**/health", lambda route: route.fulfill(json={"targets": targets, "checked_at": "12:34"}))
    page.locator("#svcProbe").click()
    pw.expect(page.locator(".ext-targets")).to_contain_text("HTTP 200")
    api.save_config({"external_environment_service": {"base_url": "http://changed.test"}})
    page.locator("#extRefresh").click()
    pw.expect(page.locator(".ext-targets")).to_contain_text("changed.test")
    pw.expect(page.locator(".ext-targets")).not_to_contain_text("HTTP 200")
    page.locator("#svcProbe").click()
    pw.expect(page.locator("#extStatus.err")).to_be_visible()


def test_refresh_cannot_move_a_draft_to_another_world(panel, monkeypatch):
    page, writes = panel
    context = {"world_id": "original", "can_edit": True}
    monkeypatch.setattr(api, "_panel_context", lambda: context.copy())
    page.goto(PAGE)
    page.locator("#ivNote").fill("原世界草稿")
    context["world_id"] = "other"
    page.locator("#extRefresh").click()
    pw.expect(page.locator("#extStatus.err")).to_contain_text("世界已变更")
    pw.expect(page.locator("#extTopMeta")).to_contain_text("original")
    pw.expect(page.locator("#ivNote")).to_have_value("原世界草稿")
    pw.expect(page.locator("#ivSubmit")).to_be_disabled()
    assert not writes
