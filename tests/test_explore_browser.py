"""Exercise discovery with local resources and synthetic public records only."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.test_landing_browser import landing_browser as landing_browser

INDEX = Path(__file__).resolve().parents[1] / "site/community/index.html"
TITLE_LINK = ".explore-card h3 a"
PUBLICATION = {
    "id": "sample",
    "title": "公共交通 <试点> & 调查",
    "kind": "study",
    "summary": "A" * 200,
    "body": "模拟研究报告",
    "result_status": "completed",
    "author": {"public_id": "author", "display_name": "研究者"},
    "version": 2,
    "published_at": 1721234567,
    "tags": ["出行", "A&B"],
}


@pytest.fixture
def explore(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(4000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def serve(route):
        url = urlsplit(route.request.url)
        if url.path == "/explore":
            return route.fulfill(path=INDEX)
        if url.path == "/api/auth/me":
            return route.fulfill(json={"mode": "single"})
        if url.path == "/api/community/publications":
            return route.fulfill(json={"publications": [], "message": "社区账号服务尚未启用"})
        if route.request.url.startswith(base + "/site/"):
            return route.continue_()
        errors.append(route.request.url)
        return route.abort()

    try:
        page.route("**/*", serve)
        yield page, base + "/explore"
        assert not errors
    finally:
        page.close()


@pytest.mark.parametrize(("width", "theme"), [(320, "dark"), (768, "light"), (1440, "light")])
def test_local_discovery_and_search(explore, width, theme):
    page, url = explore
    page.set_viewport_size({"width": width, "height": 840})
    page.emulate_media(color_scheme=theme)
    page.goto(url)
    titles = page.locator(TITLE_LINK)
    titles.first.wait_for()
    assert not page.locator('a[href="/login"]:visible, a[href="/register"]:visible').count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("select[name=tag] option").count() > 1
    for query, destination in (
        ("公交", "/#bus-demo"),
        ("阅览室", "/site/home/teaching/index.html?lesson=interview"),
    ):
        page.locator("[name=q]").fill(query)
        page.locator("#searchForm button[type=submit]").click()
        page.locator(f'{TITLE_LINK}[href="{destination}"]').wait_for()
        assert parse_qs(urlsplit(page.url).query)["q"] == [query]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_text("清除筛选", exact=True).first.click()
    assert page.locator("[name=q]").input_value() == ""
    assert "q" not in parse_qs(urlsplit(page.url).query)
    assert page.locator(f'{TITLE_LINK}[href="/#bus-demo"]').is_visible()


def test_local_filters_survive_history_and_empty_results(explore):
    page, url = explore
    page.goto(url)
    tag = page.locator("select[name=tag]")
    tag.select_option("平行世界")
    page.locator('button[data-kind="plan"]').click()
    filtered = page.url
    assert parse_qs(urlsplit(filtered).query) == {"kind": ["plan"], "tag": ["平行世界"]}
    page.reload()
    page.get_by_role("link", name="租金补贴通告能缓解居民压力吗？").wait_for()
    assert tag.input_value() == "平行世界"
    page.locator("[name=q]").fill("不存在的研究案例")
    page.locator("[name=q]").press("Enter")
    page.get_by_text("没有找到符合条件的研究").wait_for()
    assert not page.locator(TITLE_LINK).count()
    page.go_back()
    page.wait_for_url(filtered)
    page.locator(TITLE_LINK).first.wait_for()
    assert page.locator("[name=q]").input_value() == ""
    assert tag.input_value() == "平行世界"
    assert page.locator('button[data-kind="plan"]').get_attribute("aria-pressed") == "true"


def test_all_local_resources_have_a_destination_and_cover(explore):
    page, url = explore
    page.goto(url)
    page.locator(TITLE_LINK).first.wait_for()
    links = page.locator(TITLE_LINK).evaluate_all("links => links.map(a => a.getAttribute('href'))")
    assert len(links) == len(set(links))
    for link in links:
        target = urlsplit(link)
        assert not target.netloc and (target.path == "/" or target.path.startswith("/site/home/"))
        path = INDEX.parents[2] / (target.path.lstrip("/") or "site/index.html")
        assert path.is_file()
        if target.fragment:
            assert f'id="{target.fragment}"' in path.read_text(encoding="utf-8")
    covers = page.locator(".explore-card img")
    assert covers.count() == len(links)
    covers.evaluate_all(
        "items => Promise.all(items.map(img => {img.loading = 'eager'; return img.decode()}))"
    )


def test_console_search_updates_parent_and_teaching_links_leave_frame(explore):
    page, url = explore
    shell = """<script>window.GAWorldConsole = {}</script><iframe src="/explore"></iframe>"""
    page.route("**/console", lambda r: r.fulfill(content_type="text/html", body=shell))
    page.goto(url.replace("/explore", "/console#explore"))
    frame = page.frame_locator("iframe")
    frame.locator(TITLE_LINK).first.wait_for()
    assert not frame.locator(".topbar").is_visible()
    assert frame.locator(TITLE_LINK).first.get_attribute("target") == "_top"
    frame.locator("[name=q]").fill("公交")
    frame.locator("[name=q]").press("Enter")
    page.wait_for_url("**/console#explore?q=*")
    assert parse_qs(urlsplit(page.url).fragment.split("?")[1]) == {"q": ["公交"]}


def test_public_search_and_view_controls(explore):
    page, url = explore
    page.route("**/api/auth/me", lambda r: r.fulfill(json={"mode": "accounts", "user": None}))
    requests = []

    def publications(route):
        params = parse_qs(urlsplit(route.request.url).query)
        requests.append(params)
        records = [PUBLICATION] if params.get("kind") == ["study"] else []
        route.fulfill(json={"publications": records})

    page.route("**/api/community/publications*", publications)
    page.goto(url + "?kind=study&offset=24")
    title = page.locator(TITLE_LINK)
    assert title.inner_text() == PUBLICATION["title"]
    assert title.get_attribute("href") == "/publications/sample"
    assert requests[-1]["offset"] == ["24"]
    for label in ("列表视图", "网格视图"):
        control = page.locator(f'button[aria-label="{label}"]')
        control.click()
        assert control.get_attribute("aria-pressed") == "true"
    page.locator("[name=q]").fill("公共交通")
    page.locator("input[name=tag]").fill("出行")
    with page.expect_response("**/api/community/publications*"):
        page.get_by_role("button", name="应用标签").click()
    title.wait_for()
    for params in (requests[-1], parse_qs(urlsplit(page.url).query)):
        assert params["q"] == ["公共交通"]
        assert params["kind"] == ["study"]
        assert params["tag"] == ["出行"]
        assert "offset" not in params
    page.set_viewport_size({"width": 320, "height": 840})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator(".explore-card").get_by_text("A&B").click()
    page.wait_for_url(lambda target: parse_qs(urlsplit(target).query).get("tag") == ["A&B"])
    for kind in ("plan", "simulation"):
        with page.expect_response("**/api/community/publications*"):
            page.locator(f'button[data-kind="{kind}"]').click()
        title.wait_for(state="hidden")
        assert requests[-1]["kind"] == [kind]
        assert parse_qs(urlsplit(page.url).query)["kind"] == [kind]


def test_retry_keeps_public_filters(explore):
    page, url = explore
    page.route("**/api/auth/me", lambda r: r.fulfill(json={"mode": "accounts", "user": None}))
    api = "**/api/community/publications*"
    page.route(api, lambda r: r.fulfill(json={"publications": [PUBLICATION]}))
    page.route(api, lambda r: r.fulfill(status=503, json={"error": "暂不可用"}), times=1)
    page.goto(url + "?kind=study")
    with page.expect_response(api) as response:
        page.get_by_text("重试").click()
    assert parse_qs(urlsplit(response.value.url).query)["kind"] == ["study"]
    page.locator(TITLE_LINK).wait_for()
