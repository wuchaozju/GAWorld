"""The Organizations tabs operate the same world as the two simulation plugins."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from gaworld.apps import education_api, kernel_api, media_api, world_paths
from gaworld.education.plugin import EducationPlugin
from gaworld.kernel import build_kernel, remote
from gaworld.media.plugin import MediaPlugin
from gaworld.settings.education import education_settings
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://org-desk.test"
PAGE = BASE + "/site/dashboard/organizations.html"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    config = {
        **education_settings(),
        "output_root": str(tmp_path),
        "records": {"output_dir": str(tmp_path / "records")},
        "calendar": {"start_date": "2025-09-01"},
        "kernel": {"interventions_path": str(tmp_path / "interventions.json")},
        "media": {"outlets": [{"id": "campus_tv", "name": "大学电视台", "kind": "tv"}]},
    }
    monkeypatch.setattr(world_paths, "effective_config", lambda: config)
    monkeypatch.setattr("gaworld.memory.store.append_memory_record", lambda *a, **kw: True)
    requests, errors = [], []
    residents = [{"id": 1, "name": "小林", "education": "高中/中专", "student_status": "非在读"}]

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "org-desk.test":
            return route.abort()
        path = url.path
        body = None
        if req.method == "POST":
            body = req.post_data_json
            requests.append((path, body))
            if path == "/api/config":
                for section, patch in body.items():
                    config[section].update(patch)
                return route.fulfill(json=config)
        for prefix, module in (
            ("/api/education/", education_api),
            ("/api/media/", media_api),
            ("/api/interventions", kernel_api),
        ):
            if path.startswith(prefix):
                if body is not None:
                    data, status = module.handle_post(path, body)
                else:
                    data, status = module.handle_get(path, parse_qs(url.query))
                if path == "/api/interventions" and config.get("reader"):
                    data["can_write"] = False
                return route.fulfill(json=data, status=status)
        if path.startswith("/api/"):
            return route.fulfill(
                json={
                    "/api/worlds": {"mode": "single"},
                    "/api/agents": {"agents": residents},
                    "/api/organizations": {"organizations": [], "can_write": True, "enabled": False},
                    "/api/organizations/commands": {"commands": []},
                }.get(path, {})
            )
        file = ROOT / ("site/console/index.html" if path == "/console" else path.lstrip("/"))
        return route.fulfill(path=file) if file.is_file() else route.abort()

    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", serve)
        yield page, config, residents, requests, pw.expect
        browser.close()
        assert not errors


def test_preview_enable_and_navigate_without_losing_news_draft(desk):
    page, _, _, posts, expect = desk
    page.goto(BASE + "/console#organizations")
    org = page.frame_locator('iframe[title="organizations"]').locator
    expect(org("#orgNew")).to_be_enabled()
    org("#orgUniversityTab").click()
    expect(org("#orgNew")).to_be_hidden()
    expect(org("#uniMain")).to_contain_text("教学医院")
    expect(org("#uniManage")).to_be_disabled()
    expect(org("#uniList [data-program]")).to_have_count(5)
    org("#uniSearch").fill("商学院")
    expect(org("#uniList [data-program]")).to_have_count(1)
    org("#uniList button").click()
    expect(org("#uniMain h2").first).to_have_text("会计")
    org("#instEnable").click()
    expect(org("#instRun")).to_be_visible()
    assert posts == [("/api/config", {"education": {"enabled": True}})]
    org("#orgUniversityTab").press("ArrowRight")
    expect(org("#tvList [data-station]")).to_have_count(2)
    assert page.url.endswith("#organizations?tab=tv")
    org("#tvCompose").click()
    org("#tvForm [name=title]").fill("晚间新闻")
    expect(org("#tvForm button")).to_be_disabled()
    org("#tvDialog [data-close]").click()
    org('[data-station="campus_tv"]').click()
    org("#tvCompose").click()
    expect(org("#tvForm [name=title]")).to_have_value("")
    org("#tvDialog [data-close]").click()
    org('[data-station="city_tv"]').click()
    page.go_back()
    expect(org("#uniSearch")).to_have_value("商学院")
    page.go_forward()
    org("#tvCompose").click()
    expect(org("#tvForm [name=title]")).to_have_value("晚间新闻")
    org("#tvDialog [data-close]").click()
    org("#orgCommunityTab").click()
    expect(org("#orgNew")).to_be_visible()
    page.locator("#quickSwitchBtn").click()
    page.locator("#quickSearch").fill("大学")
    page.locator("#quick-tab-university").click()
    expect(org("#uniMain")).to_be_visible()
    assert len(posts) == 1


def test_tv_recovery_and_enable_before_simulation(desk):
    page, config, _, posts, expect = desk
    config["media"]["enabled"] = False
    page.route("**/api/media/outlets", lambda r: r.fulfill(status=500, json={"error": "暂不可用"}), times=1)
    page.goto(PAGE + "?tab=tv")
    expect(page.locator("#instStatus")).to_contain_text("暂不可用")
    expect(page.locator("#orgTv")).to_be_hidden()
    page.locator("#instRefresh").click()
    expect(page.locator("#tvList [data-station]")).to_have_count(2)
    expect(page.locator("#orgTv")).to_be_visible()
    expect(page.locator("#tvCompose")).to_be_disabled()
    page.locator("#instEnable").click()
    page.locator("#tvCompose").click()
    expect(page.locator("#tvForm button")).to_be_disabled()
    assert posts == [("/api/config", {"media": {"enabled": True}})]


def test_live_check_in_publish_settle_and_read_only_mobile(desk):
    page, config, residents, posts, expect = desk
    config["education"].update(enabled=True, students={"1": {"choices": ["nursing"], "manual_report": True}})
    ctx = build_kernel(config, load_entry_points=False)
    ctx.set_agents(residents)
    EducationPlugin().setup(ctx)
    MediaPlugin().setup(ctx)
    ctx.bus.emit("on_simulation_start", agents=ctx.agents, day=1)
    ctx.clock.start_day(1)
    boundary = DayBoundary.intra_day(1)
    emit_day_start(ctx.bus, boundary, agents=ctx.agents)
    remote.publish(ctx)
    find = page.locator
    page.set_viewport_size({"width": 360, "height": 760})
    page.emulate_media(color_scheme="dark")
    try:
        page.goto(PAGE + "?tab=university")
        find("#uniRoster [data-student]").click()
        expect(find("#uniStudent")).to_contain_text("护理")
        find("#uniAction").select_option("report")
        find("#uniChange button").click()
        expect(find("#instReceipts")).to_contain_text("报到")
        assert posts[-1] == ("/api/interventions/education.change", {"resident_id": 1, "action": "report"})
        assert remote.drain(ctx) == 1
        find("#instRefresh").click()
        expect(find("#uniRoster")).to_contain_text("在读")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        find("#orgTvTab").click()
        find('[data-station="campus_tv"]').click()
        find("#tvCompose").click()
        title = "新生入学 <img src=x>"
        find("#tvForm [name=title]").fill(title)
        find("#tvForm [name=body]").fill("欢迎来到大学")
        find("#tvForm [name=broadcast]").check()
        find("#tvForm [name=tone]").fill("0.4")
        find("#tvForm button").click()
        expect(find("#instReceipts")).to_contain_text(title)
        assert posts[-1][1]["outlet"] == "campus_tv"
        assert posts[-1][1]["tone"] == 0.4
        assert remote.drain(ctx) == 1
        find("#instRefresh").click()
        expect(find("#tvArchive")).to_contain_text(title)
        expect(find("#tvArchive img")).to_have_count(0)
        expect(find(".tv-rate strong")).to_have_text("—")
        ctx.bus.collect("perception.compose", agent=residents[0], day=1, time_str="12:00")
        emit_day_end(ctx.bus, boundary, agents=residents)
        find("#instRefresh").click()
        expect(find(".tv-rate strong")).to_have_text("100%")
        find(".tv-item summary").click()
        expect(find(".tv-readers")).to_contain_text("小林")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        find("#tvDay").fill("2")
        find("#tvFilter [type=submit]").click()
        expect(find(".tv-item")).to_have_count(0)
        find("#tvFilter [type=reset]").click()
        expect(find(".tv-item")).to_have_count(1)
        config["reader"] = True
        find("#instRefresh").click()
        expect(find("#tvCompose")).to_be_disabled()
        find("#orgUniversityTab").click()
        find("#uniRoster button").click()
        expect(find("#uniStudent")).to_contain_text("小林")
        expect(find("#uniChange")).to_be_hidden()
        assert len(posts) == 2
    finally:
        remote.close(ctx)
        ctx.recorder.close()
