"""Follow both dashboard entry points through document management over HTTP."""

import shutil
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from gaworld.apps import city_api, dashboard_server, world_paths
from gaworld.city import bundle
from gaworld.city.bundle import CityBundle, city_root, new_manifest


def test_library_in_browser(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(bundle, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(city_api, "PROJECT_ROOT", tmp_path)
    site = Path(__file__).resolve().parents[1] / "site"
    shutil.copytree(site / "dashboard", tmp_path / "site/dashboard")
    for asset in ("tokens.css", "theme.js", "community/context.js", "city-lab.css", "brand.css"):
        target = tmp_path / "site" / asset
        target.parent.mkdir(exist_ok=True)
        shutil.copy(site / asset, target)
    manifest = new_manifest(
        slug="海港",
        name="海港",
        display_name="海港",
        place={"country_code": "cn", "country": "中国"},
        scale="small",
    )
    CityBundle(city_root(tmp_path) / "海港", manifest).save()
    with ThreadingHTTPServer(("127.0.0.1", 0), dashboard_server.DashboardHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with pw.sync_playwright() as driver:
                browser = driver.chromium.launch()
                page = browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                root = f"http://127.0.0.1:{server.server_port}/site/dashboard/"
                page.goto(root + "place-library.html")
                pw.expect(page.locator("#status")).to_have_text(
                    "请先选择城市或国家，再从详情页打开对应的资料库。"
                )
                pw.expect(page.locator("#search")).to_be_hidden()
                page.get_by_role("link", name="去选择城市或国家").click()
                assert page.url.endswith("/city.html")
                page.goto(root + "countries.html")
                page.get_by_role("link", name="国家资料库").click()
                page.get_by_label("资料类型").select_option("file")
                pw.expect(page.get_by_label("标题", exact=True)).to_have_attribute(
                    "placeholder", "默认使用文件名，可自行修改"
                )
                blob = "南线渡轮每天早晨开航。".encode()
                page.locator("#file").set_input_files(
                    {"name": "航线.md", "mimeType": "text/markdown", "buffer": blob}
                )
                page.get_by_role("button", name="保存到资料库").click()
                page.get_by_role("button", name="航线.md").click()
                pw.expect(page.locator("#readerText")).to_have_text(blob.decode())
                with page.expect_download() as downloaded:
                    page.get_by_role("link", name="下载原文档").click()
                assert downloaded.value.suggested_filename == "航线.md"
                assert downloaded.value.path().read_bytes() == blob
                page.goto(root + "city.html?city=海港")
                page.get_by_role("link", name="城市资料库").click()
                page.get_by_role("searchbox", name="搜索资料").fill("渡轮")
                pw.expect(page.locator(".excerpt")).to_have_text(blob.decode())
                page.get_by_role("button", name="航线.md").click()
                pw.expect(page.get_by_role("button", name="删除资料")).to_have_count(0)
                page.get_by_role("button", name="关闭").click()
                page.get_by_label("标题", exact=True).fill("渡口")
                page.get_by_label("正文").fill("渡轮站在东门。")
                page.get_by_role("button", name="保存到资料库").click()
                pw.expect(page.locator("#results li")).to_have_count(2)
                page.reload()
                page.get_by_role("button", name="渡口").click()
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="删除资料").click()
                pw.expect(page.locator("#results li")).to_have_count(1)
                page.get_by_role("link", name="查看所属国家资料库", exact=False).click()
                page.get_by_role("button", name="航线.md").click()
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="删除资料").click()
                pw.expect(page.locator("#count")).to_have_text("这里还没有资料。")
                page.evaluate("setLocale('en')")
                pw.expect(page.locator("h1")).to_contain_text("library")
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors
                browser.close()
        finally:
            server.shutdown()
            thread.join()
