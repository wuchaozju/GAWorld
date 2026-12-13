"""Exercise Agent Studio drafts against a local page and an in-memory roster."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATE = dict.fromkeys(
    [
        "emotion",
        "stress",
        "econ_security",
        "city_identity",
        "policy_sensitivity",
        "platform_dependence",
        "risk_preference",
        "voice_propensity",
        "mobility_intent",
    ],
    0.5,
)


@pytest.fixture(scope="module")
def chromium():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch()
        yield browser, pw.expect
        browser.close()


@pytest.fixture
def editor(chromium):
    browser, expect = chromium
    page = browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(5000)
    page.add_init_script("localStorage.setItem('gaworld-lang', 'zh-CN')")
    roster = [
        {"id": 1, "name": "林青", "age": 28, "job": "记者"},
        {"id": 2, "name": "张宁", "age": 37, "job": "工程师"},
    ]
    city = "town"
    writes, errors = [], []

    def serve(route):
        nonlocal city
        path = urlsplit(route.request.url).path
        if not path.startswith("/api/"):
            asset = (ROOT / path.lstrip("/")).resolve()
            if asset.is_relative_to(ROOT / "site") and asset.is_file():
                return route.fulfill(path=asset)
            return route.abort()
        if route.request.method == "POST":
            body = route.request.post_data_json
            writes.append((path, body))
            if path == "/api/city/select":
                city = body["city"]
                return route.fulfill(json={"selected": city})
            if path == "/api/agents/1/state":
                roster[0]["name"] = body["name"]
                return route.fulfill(json={"ok": True})
            return route.fulfill(status=400, json={"error": "Unexpected write"})
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path == "/api/city/catalogue":
            cities = [{"slug": "town", "name": "青城"}, {"slug": "empty", "name": "空城"}]
            return route.fulfill(json={"selected": city, "cities": cities})
        if path == "/api/agents":
            scope = {"city": city, "world": ""}
            return route.fulfill(json={"agents": roster if city == "town" else [], "scope": scope})
        if path.startswith("/api/agents/") and path.endswith("/detail"):
            resident = roster[int(path.split("/")[3]) - 1]
            return route.fulfill(json={"identity": resident, "state": STATE, "profile_text": ""})
        return route.fulfill(json={})

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", serve)
    page.goto("http://studio.test/site/dashboard/studio.html")
    expect(page.locator('[data-idt="name"]')).to_have_value("林青")
    yield page, expect, writes
    page.close()
    assert not errors


def test_search_never_switches_the_editor_implicitly(editor):
    page, expect, writes = editor
    search = page.locator("#studioSearch")
    options = page.locator("#agentSelect option:not(:disabled)")
    search.fill("工程师")
    expect(options).to_have_count(1)
    expect(options).to_contain_text("张宁")
    expect(page.locator("#agentSelect")).to_have_value("")
    expect(page.locator("#actionId")).to_have_text("#1")
    search.fill("#99")
    expect(options).to_have_count(0)
    expect(page.locator("#agentNext")).to_be_disabled()
    expect(page.locator('[data-idt="name"]')).to_have_value("林青")
    page.locator("#studioResetFilters").click()
    expect(search).to_have_value("")
    expect(options).to_have_count(2)
    expect(page.locator("#agentSelect")).to_have_value("1")
    search.fill("#2")
    search.press("Enter")
    expect(page.locator('[data-idt="name"]')).to_have_value("张宁")
    assert not writes


def test_cancel_or_failed_switch_keeps_the_draft_and_empty_city_has_no_editor(editor):
    page, expect, writes = editor
    discard = False
    prompts = []

    def respond(dialog):
        prompts.append(dialog.type)
        if discard:
            dialog.accept()
        else:
            dialog.dismiss()

    page.on("dialog", respond)
    name = page.locator('[data-idt="name"]')
    pending = page.locator("#pendingChanges")
    name.fill("改名草稿")
    expect(pending).to_be_visible()
    page.locator("#agentNext").click()
    expect(page.locator("#agentSelect")).to_have_value("1")
    page.locator("#citySelect").select_option("empty")
    expect(page.locator("#citySelect")).to_have_value("town")
    expect(name).to_have_value("改名草稿")
    assert prompts == ["confirm", "confirm"]
    assert not writes

    discard = True
    page.route(
        "**/api/agents/2/detail", lambda r: r.fulfill(status=503, json={"error": "暂时不可用"}), times=1
    )
    page.locator("#agentNext").click()
    expect(page.locator("#footMsg")).to_contain_text("暂时不可用")
    expect(page.locator("#agentSelect")).to_have_value("1")
    expect(page.locator("#actionId")).to_have_text("#1")
    expect(name).to_have_value("改名草稿")
    expect(pending).to_be_visible()
    page.locator("#agentNext").click()
    expect(name).to_have_value("张宁")
    expect(pending).to_be_hidden()
    page.locator("#citySelect").select_option("empty")
    expect(name).to_have_count(0)
    expect(page.locator("#actionId")).to_be_empty()
    expect(page.locator("#saveBtn")).to_be_disabled()
    assert prompts == ["confirm"] * 4
    assert writes == [("/api/city/select", {"city": "empty"})]


def test_identity_save_keeps_a_separate_memory_draft_until_switching_residents(editor):
    page, expect, writes = editor
    memory = page.locator('#stepRail [data-step="4"]')
    pending = page.locator("#pendingChanges")
    memory.click()
    page.locator("#memKind").select_option("rag")
    page.locator("#memText").fill("未写入的访谈材料")
    expect(pending).to_be_visible()
    page.locator('#stepRail [data-step="1"]').click()
    page.locator('[data-idt="name"]').fill("林青新")
    page.locator("#saveBtn").click()
    expect(page.locator("#agentSelect option:checked")).to_contain_text("林青新")
    expect(pending.get_by_role("button")).to_have_count(1)
    pending.get_by_role("button", name="记忆").click()
    expect(page.locator("#memText")).to_be_focused()
    expect(page.locator("#memKind")).to_have_value("rag")
    expect(page.locator("#memText")).to_have_value("未写入的访谈材料")
    assert [path for path, _ in writes] == ["/api/agents/1/state"]
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#agentNext").click()
    expect(page.locator("#actionId")).to_have_text("#2")
    expect(page.locator("#memText")).to_have_value("")
    expect(page.locator("#memKind")).to_have_value("memory")
    expect(pending).to_be_hidden()


def test_confirming_profile_keeps_an_independent_job_edit(editor):
    page, expect, writes = editor
    job = page.locator('[data-idt="job"]')
    job.fill("电台编辑")
    page.locator("#editProfileBtn").click()
    page.locator("[data-profile-edit]").fill("新的背景资料")
    page.locator("#saveBtn").click()
    expect(page.locator("#footMsg")).to_contain_text("请先确认或取消")
    assert not writes
    page.route("**/api/agents/1/profile", lambda route: route.fulfill(json={"ok": True}))
    page.route(
        "**/api/agents/1/detail",
        lambda route: route.fulfill(
            json={
                "identity": {"id": 1, "name": "林青", "age": 28, "job": "记者", "education": "本科"},
                "profile_text": "新的背景资料",
                "state": STATE,
            }
        ),
    )
    page.locator("#confirmProfileBtn").click()
    expect(page.locator("#editProfileBtn")).to_be_visible()
    expect(job).to_have_value("电台编辑")
    expect(page.locator('[data-idt="education"]')).to_have_value("本科")
    expect(page.locator("#pendingChanges button")).to_have_text("身份")


def test_run_and_new_resident_respect_unsaved_edits_and_reverted_sliders(editor):
    page, expect, writes = editor
    page.locator('[data-step="2"]').click()
    emotion = page.locator('[data-state="emotion"]')
    emotion.press("ArrowRight")
    expect(page.locator("#pendingChanges")).to_be_visible()
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#runBtn").click()
    expect(emotion).to_have_value("0.51")
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#newAgentBtn").click()
    expect(page.locator("#actionId")).to_have_text("#1")
    emotion.press("ArrowLeft")
    expect(page.locator("#pendingChanges")).to_be_hidden()
    expect(page.locator("#confirmStateBtn")).to_be_disabled()
    page.locator("#newAgentBtn").click()
    expect(page.locator("#agentSelect")).to_have_value("")
    expect(page.locator("#runBtn")).to_be_disabled()
    expect(page.locator('[data-idt="name"]')).to_have_value("")
    expect(page.locator('[data-idt="residence"]')).to_have_value("青城")
    expect(page.locator("#openDepthInterview")).to_be_hidden()
    assert not writes


def test_narrow_filters_and_resident_switch_in_flight(editor):
    page, expect, writes = editor
    page.set_viewport_size({"width": 320, "height": 750})
    page.locator("#studioToggleFilters").click()
    expect(page.locator("#studioFilters")).to_be_visible()
    page.locator("#studio-age_min").fill("32")
    expect(page.locator("#agentSelect option:not(:disabled)")).to_have_count(1)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#studioResetFilters").click()
    page.locator("#studioToggleFilters").click()
    pending = []
    page.route("**/api/agents/2/detail", lambda route: pending.append(route))
    page.locator("#agentNext").click()
    expect(page.locator(".studio-grid")).to_have_attribute("inert", "")
    expect(page.locator(".subject-buttons")).to_have_attribute("inert", "")
    expect(page.locator("#actionId")).to_have_text("#1")
    pending[0].fulfill(json={"identity": {"id": 1, "name": "错误的档案"}, "state": STATE})
    expect(page.locator("#footMsg")).to_contain_text("编号不符")
    expect(page.locator("#agentSelect")).to_have_value("1")
    expect(page.locator('[data-idt="name"]')).to_have_value("林青")
    assert not writes


def test_skill_reader_compares_versions_and_distinguishes_shared_work(editor):
    page, expect, writes = editor
    old = {
        "name": "初稿",
        "description": "排版",
        "body": "先试色",
        "origin": "consolidation",
        "triggers": ["海报"],
        "day": 2,
        "kind": "snapshot",
        "diaries": [{"day": 1, "trigger": "海报", "text": "当日做了海报。"}],
    }
    current = {
        **old,
        "name": "网格排版",
        "body": "先试色，再**检查** <img src=x>",
        "triggers": ["海报", "网格"],
        "day": 5,
        "kind": "revised",
        "diaries": [],
        "episode_count": 6,
        "episodes": [{"day": 4, "time": "14:00", "text": "调整网格。"}],
    }
    data = {
        "agent_id": 1,
        "scope": {"world": "", "city": "town"},
        "private_skills": [
            {
                **current,
                "source": "private",
                "created_day": 5,
                "skill_id": "layout",
                "versions": [old, current],
            }
        ],
        "skills": [
            {"name": "配色", "source": "global", "skill_id": "colors", "triggers": [], "body": "选主色"}
        ],
        "work": [{"day": 6, "time": "08:30", "task": "排公告", "skill_ids": ["colors"], "status": "failed"}],
    }
    page.route("**/api/skills/residents/1", lambda r: r.fulfill(json=data))
    page.locator('[data-step="3"]').click()
    detail = page.locator("#skillDetail")
    expect(detail.locator(".sk-body strong")).to_have_text("检查")
    expect(detail.locator("img")).to_have_count(0)
    expect(detail).to_contain_text("海报")
    expect(page.locator(".sk-list")).to_contain_text("2 个版本")
    page.locator("[data-history]").click()
    expect(page.locator(".sk-top h3")).to_contain_text("网格排版")
    events = page.locator(".sk-events")
    expect(events.locator("li")).to_have_count(2)
    expect(events.locator(".sk-when").first).to_have_text("第 5 天")
    events.locator(".sk-diff summary").click()
    expect(events.locator(".sk-old").last).to_contain_text("先试色")
    expect(events.locator(".sk-new").last).to_contain_text("检查")
    events.get_by_text("查看当时的完整内容").click()
    expect(events.locator(".sk-body")).to_have_text("先试色")
    events.locator(".sk-inputs summary").first.click()
    expect(events).to_contain_text("调整网格")
    expect(events).to_contain_text("无法确认居民总结技能时是否参考了它们")
    page.locator('[data-show="all"]').click()
    expect(events.locator("li").first).to_contain_text("未交付")
    page.locator('[data-skill="1"]').click()
    expect(detail).to_contain_text("选主色")
    expect(events.locator("li")).to_have_count(1)
    expect(events).to_contain_text("排公告")
    data["skills"][0]["body"] = "更新后的配色步骤"
    page.locator("#skillRefresh").click()
    expect(detail).to_contain_text("更新后的配色步骤")
    expect(page.locator('[data-show="one"]')).to_have_attribute("aria-pressed", "true")
    page.set_viewport_size({"width": 320, "height": 700})
    page.locator('[data-skill="0"]').click()
    page.locator(".sk-diff summary").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not writes


def test_skill_reader_discards_stale_responses_and_can_retry(editor):
    page, expect, writes = editor
    waiting = []
    page.route("**/api/skills/residents/1", lambda r: waiting.append(r))
    empty = {"private_skills": [], "skills": [], "work": [], "scope": {"world": "", "city": "town"}}
    page.route("**/api/skills/residents/2", lambda r: r.fulfill(json={**empty, "agent_id": 2}))
    page.route(
        "**/api/skills/residents/2",
        lambda r: r.fulfill(json={**empty, "agent_id": 2, "scope": {"world": "", "city": "elsewhere"}}),
        times=1,
    )
    page.locator('[data-step="3"]').click()
    expect(page.locator("#skillInspector [role=status]")).to_be_visible()
    page.locator("#agentNext").click()
    expect(page.locator("#skillInspector")).to_contain_text("城市或世界已切换")
    page.locator("#skillInspector button").click()
    expect(page.locator("#skillDetail")).to_contain_text("居民积累技能后")
    waiting[0].fulfill(status=500, json={"error": "来自上一个居民"})
    expect(page.locator("#skillInspector [role=alert]")).to_have_count(0)
    expect(page.locator(".sk-list")).to_contain_text("还没有保存私有技能")
    expect(page.locator(".sk-events")).to_contain_text("暂无相关")
    assert not writes
