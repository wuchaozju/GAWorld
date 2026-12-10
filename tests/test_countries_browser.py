"""Exercise the country dashboard through its actual HTTP routes in a temporary installation."""

import shutil
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from gaworld.apps import dashboard_server, world_paths
from gaworld.city.bundle import CityBundle, city_root, new_manifest


def test_create_assign_publish_withdraw_and_reload(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    site = Path(__file__).resolve().parents[1] / "site"
    shutil.copytree(site / "dashboard", tmp_path / "site/dashboard")
    for asset in ("tokens.css", "theme.js", "community/context.js"):
        target = tmp_path / "site" / asset
        target.parent.mkdir(exist_ok=True)
        shutil.copy(site / asset, target)
    for slug in ("东港", "西港"):
        manifest = new_manifest(slug=slug, name=slug, display_name=slug, place={}, scale="small")
        manifest["population"]["count"] = 2
        CityBundle(city_root(tmp_path) / slug, manifest).save()
    with ThreadingHTTPServer(("127.0.0.1", 0), dashboard_server.DashboardHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with pw.sync_playwright() as driver:
                browser = driver.chromium.launch()
                page = browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/site/dashboard/countries.html")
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
                pw.expect(page.locator("h1")).to_have_text("Countries and governance")
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors
                browser.close()
        finally:
            server.shutdown()
            thread.join()
