"""The resident picker edits the original form controls without submitting a command."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

SITE = Path(__file__).resolve().parents[1] / "site"
FORM = """
<!doctype html><html lang="zh-CN" data-theme="dark">
<meta charset="utf-8">
<link rel="stylesheet" href="/dashboard/styles.css">
<link rel="stylesheet" href="/dashboard/organizations.css">
<link rel="stylesheet" href="/dashboard/organization-residents.css">
<form class="org-shell"><fieldset>
  <div class="org-form-row">
    <label class="field"><span>负责人</span><input name="leader_id" type="number" required></label>
    <label class="field"><span>初始资金</span><input name="amount" value="500"></label>
  </div>
  <label class="field"><span>其他成员</span><input name="member_ids" value="9，2"></label>
  <button type="submit">提交</button>
</fieldset></form>
<script src="/dashboard/organization-residents.js"></script>
<script>
  OrgResidents.attach();
  OrgResidents.attach();
  let edits = [];
  document.forms[0].oninput = event => edits.push(event.target.name);
</script>
"""


@pytest.fixture
def picker():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        page = browser.new_page(viewport={"width": 360, "height": 716})
        page.set_default_timeout(3000)
        roster = [
            {"id": 1, "name": "王珊", "job": "教师", "configured": True},
            {"id": 2, "name": "林青", "job": "记者"},
            {"id": 12, "name": "李梅", "job": "UI 设计师"},
            {"id": 13, "name": "<img src=x>", "job": "销售" * 100},
        ]
        errors, calls = [], []

        def serve(route):
            path = urlsplit(route.request.url).path
            if path == "/":
                return route.fulfill(content_type="text/html", body=FORM)
            if path == "/api/agents":
                calls.append(route.request.method)
                return route.fulfill(json={"agents": roster, "scope": {"city": "here"}})
            asset = (SITE / path.lstrip("/")).resolve()
            if asset.is_relative_to(SITE) and asset.is_file():
                return route.fulfill(path=asset)
            return route.abort()

        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", serve)
        page.goto("http://org-picker.test/")
        yield page, pw.expect, calls
        browser.close()
        assert not errors


def test_select_leader_and_edit_multiple_members(picker):
    page, expect, calls = picker
    find = page.locator
    dialog = page.get_by_role("dialog")
    search = page.get_by_role("searchbox")
    page.get_by_role("button", name="选择负责人").press("Enter")
    expect(search).to_be_focused()
    expect(dialog).to_contain_text("<img src=x>")
    expect(find("dialog img")).to_have_count(0)
    search.fill("ui")
    page.get_by_role("button", name="李梅 #12").press("Enter")
    expect(find("[name=leader_id]")).to_have_value("12")
    expect(find("form")).to_contain_text("李梅 #12")
    assert page.evaluate("OrgResidents.roster().scope.city") == "here"
    members = page.get_by_role("button", name="选择其他成员")
    members.click()
    expect(dialog).to_contain_text("已排除负责人 #12")
    expect(page.get_by_role("checkbox", name="李梅")).to_have_count(0)
    search.fill("#1")
    expect(find("dialog .org-resident-option")).to_have_count(1)
    page.get_by_role("checkbox", name="王珊").check()
    page.keyboard.press("Escape")
    expect(find("[name=member_ids]")).to_have_value("9，2")
    members.click()
    search.fill("王珊")
    page.get_by_role("checkbox", name="王珊").check()
    search.clear()
    page.get_by_role("checkbox", name="只看已选").check()
    page.get_by_role("checkbox", name="林青").click()
    expect(page.get_by_role("checkbox", name="林青")).to_have_count(0)
    assert page.evaluate("document.querySelector('dialog').scrollWidth <= innerWidth")
    page.get_by_role("button", name="确认选择（2 人）").click()
    expect(find("[name=member_ids]")).to_have_value("9, 1")
    assert page.evaluate("edits") == ["leader_id", "member_ids"]
    assert page.evaluate("Object.fromEntries(new FormData(document.forms[0]))") == {
        "leader_id": "12",
        "member_ids": "9, 1",
        "amount": "500",
    }
    assert calls == ["GET"]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_manual_ids_and_retry_after_roster_failure(picker):
    page, expect, calls = picker
    page.evaluate("OrgResidents.load()")
    assert page.evaluate("OrgResidents.label(2)") == "林青 #2"
    page.route("**/api/agents", lambda route: route.fulfill(status=503))
    assert page.evaluate("OrgResidents.load(true)") is None
    assert page.evaluate("OrgResidents.label(2)") == "#2"
    page.locator("[name=leader_id]").fill("2")
    trigger = page.get_by_role("button", name="选择负责人")
    trigger.click()
    expect(page.get_by_role("dialog")).to_contain_text("请手填编号")
    page.keyboard.press("Escape")
    page.unroute("**/api/agents")
    trigger.click()
    expect(page.locator("[aria-current=true]")).to_contain_text("林青 #2")
    page.keyboard.press("Escape")
    page.evaluate("document.querySelector('fieldset').disabled = true")
    expect(trigger).to_be_disabled()
    assert calls == ["GET", "GET"]
