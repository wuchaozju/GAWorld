"""Find saved records from the workbench without starting a research job."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("width", "variant"), [(390, "dashboard"), (1440, "dashboard"), (1440, "terminal")])
def test_search_and_filter_research_history(width, variant):
    pw = pytest.importorskip("playwright.sync_api")
    plan = {"id": "P-ABC-012", "title": "租金补贴", "kind": "idea"}
    study = {"id": "S-ABC-120", "title": "租金补贴", "stage": "running", "history_status": "paused"}
    batch = {
        "id": "B-ABC-213",
        "title": "租金补贴",
        "status": "paused",
        "matrix": {"providers": ["one"], "cities": [""], "repeats": 1},
    }
    studies = [study, {"id": "S-900", "stage": "reported", "title": "公共交通", "hypotheses": 1}]
    responses = {
        "/api/research/context": {"plans": [plan], "studies": studies},
        "/api/research/studies": {"studies": studies},
        "/api/research/batches": {"batches": [batch]},
        "/api/research/plans/" + plan["id"]: plan,
        "/api/research/studies/" + study["id"]: {**study, "protocol": {"sample": {}}, "paused": True},
        "/api/research/batches/" + batch["id"]: {**batch, "cells": [], "protocol": {}},
    }
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))

        def serve(route):
            path = urlsplit(route.request.url).path
            if path.startswith("/api/"):
                return route.fulfill(json=responses.get(path, {}))
            if path.startswith("/terminal/"):
                path = "/site" + path
            asset = (ROOT / path.lstrip("/")).resolve()
            if asset.is_relative_to(ROOT) and asset.is_file():
                return route.fulfill(path=asset)
            return route.abort()

        page.route("**/*", serve)
        url = f"http://gaworld.test/site/{variant}/research.html"
        page.goto(url)
        search = page.get_by_role("searchbox", name="标题或编号")
        expect = pw.expect
        expect(search).to_be_visible(timeout=3000)
        if width == 390:
            page.get_by_role("button", name="查找历史记录", exact=True).click()
            expect(search).to_be_focused()
        status = page.get_by_label("记录状态")
        results = page.locator("#rwHistoryCount")
        search.fill("  补贴  ")
        expect(results).to_have_text("找到 3 条记录")
        status.select_option("paused")
        expect(results).to_have_text("找到 2 条记录")
        expect(page.locator("#rwHistory")).to_be_hidden()
        page.locator("#rwBatches button").click()
        expect(page.locator("#rwBatchViewer")).to_contain_text(batch["id"])
        page.locator("#rwStudies .rw-history-item").click()
        expect(page).to_have_url(f"{url}?study_id={study['id']}")

        # A regular background poll moves the study out of the paused list.
        study.update(history_status="running")
        expect(results).to_have_text("找到 1 条记录", timeout=9000)
        expect(page.locator("#rwStudies")).to_be_hidden()
        search.fill("abc-01")
        expect(results).to_contain_text("没有匹配")
        status.select_option("")
        expect(page.locator("#rwHistory .rw-history-item")).to_contain_text(plan["id"])
        page.locator("#rwHistory .rw-history-item").click()
        expect(page).to_have_url(f"{url}?plan_id={plan['id']}")
        search.fill("ＡＢＣ")
        page.evaluate("setLocale('en', false)")
        expect(results).to_have_text("3 matching records")
        page.get_by_role("button", name="Clear filters").click()
        search = page.get_by_role("searchbox", name="Title or ID")
        expect(search).to_be_focused()
        expect(search).to_have_value("")
        expect(page.locator("#rwStudies .rw-history-item")).to_have_count(2)
        status = page.get_by_label("Record status")
        status.select_option("done")
        expect(results).to_have_text("1 matching record")
        expect(page.locator("#rwStudies .rw-history-item")).to_contain_text("S-900")
        status.select_option("saved")
        expect(page.locator("#rwHistory .rw-history-item")).to_contain_text(plan["id"])
        expect(page.locator("#rwStudies")).to_be_hidden()
        assert not errors
        browser.close()
