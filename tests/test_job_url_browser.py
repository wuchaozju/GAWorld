"""Exercise URL preview and publication through the job board, entirely offline."""

import json
from unittest.mock import Mock

from gaworld.apps import job_board_api as api
from gaworld.knowledge import sources
from gaworld.work.job_payouts import ledger_path
from tests.test_job_board_browser import board as board

URL = "https://example.org/jobs"
FINAL_URL = "https://work.example.org/board/list"
SOURCE = "https://work.example.org/board/market"
LISTINGS = [
    {
        "@type": "JobPosting",
        "title": "整理报名表",
        "description": "把报名名单按场次分组并导出 CSV。",
        "url": "roster",
        "format": "csv",
    },
    {
        "@type": "JobPosting",
        "title": "市集招募文案",
        "description": "<p>请为社区公众号写一则周六桂花广场市集招募启事。</p>",
        "skills": ["文案写作", "社区活动"],
        "criteria": "写明时间和地点",
        "format": "txt",
        "reward": "USD 500",
        "url": "market",
    },
]


def _fetch(url):
    if url != URL:
        raise ValueError("网页返回 HTTP 403")
    data = json.dumps(LISTINGS, ensure_ascii=False)
    html = (
        f'<html><head><title>任务区</title><script type="application/ld+json">{data}</script></head></html>'
    )
    return FINAL_URL, html, "text/html"


def test_preview_select_and_publish_only_one_edited_task(board, monkeypatch):
    page, prompts, root = board
    monkeypatch.setattr(sources, "fetch_public_text", _fetch)
    page.fill("#title", "手写草稿")
    page.fill("#brief", "原始材料")
    page.fill("#reward", "177")
    page.fill("#sourceUrl", URL)
    page.click("#fetchTasks")
    choices = page.locator("#urlResults button[data-import]")
    choices.nth(1).wait_for()
    assert choices.count() == 2
    assert all(item["title"] in page.inner_text("#urlResults") for item in LISTINGS)
    assert not prompts and not ledger_path(root).exists()

    page.once("dialog", lambda dialog: dialog.dismiss())
    choices.nth(1).click()
    assert page.input_value("#title") == "手写草稿"
    assert page.input_value("#brief") == "原始材料"
    assert not page.is_visible("#sourceLink")
    page.once("dialog", lambda dialog: dialog.accept())
    choices.nth(1).click()
    assert page.input_value("#title") == LISTINGS[1]["title"]
    assert "周六桂花广场" in page.input_value("#brief")
    assert all(skill in page.input_value("#skills") for skill in LISTINGS[1]["skills"])
    assert page.input_value("#criteria") == LISTINGS[1]["criteria"]
    assert page.input_value("#format") == "txt"
    assert page.input_value("#reward") == "177"
    assert page.locator("#sourceLink").get_attribute("href") == SOURCE
    assert not prompts and not ledger_path(root).exists()

    page.fill("#brief", page.input_value("#brief") + "请提醒居民携带书籍。")
    page.click("#publish")
    page.wait_for_selector("#accept")
    assert len(prompts) == 2 and all("携带书籍" in prompt for prompt in prompts)
    page.reload()
    page.wait_for_selector("#detail .delivered")
    assert page.locator("#jobs .ticket").count() == 1
    assert page.locator("#detail a.source-link").get_attribute("href") == SOURCE
    page.click("#new")
    assert page.input_value("#title") == ""
    assert not page.is_visible("#sourceLink")


def test_fetch_error_preserves_draft_and_allows_mobile_retry(board, monkeypatch):
    page, prompts, root = board
    monkeypatch.setattr(sources, "fetch_public_text", _fetch)
    page.set_viewport_size({"width": 375, "height": 820})
    page.emulate_media(color_scheme="dark")
    page.fill("#brief", "需要保留的说明")
    page.fill("#sourceUrl", "https://example.org/blocked")
    with page.expect_response("**/api/job-board/import") as reply:
        page.click("#fetchTasks")
    assert not reply.value.ok
    page.wait_for_selector("#fetchTasks:enabled")
    assert page.inner_text("#urlStatus").strip()
    assert page.input_value("#brief") == "需要保留的说明"
    assert not page.locator("#urlResults button[data-import]").count()
    page.fill("#sourceUrl", URL)
    page.click("#fetchTasks")
    page.wait_for_selector("#urlResults button[data-import]")
    assert page.input_value("#brief") == "需要保留的说明"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not prompts and not ledger_path(root).exists()


def test_listing_with_only_a_title_waits_for_user_to_request_its_detail(board, monkeypatch):
    page, prompts, root = board
    summary = {"@type": "JobPosting", "title": "市集招募文案", "url": "market"}
    fetch = Mock(
        side_effect=[
            (FINAL_URL, json.dumps(summary), "application/json"),
            (SOURCE, json.dumps(LISTINGS[1]), "application/json"),
        ]
    )
    monkeypatch.setattr(sources, "fetch_public_text", fetch)
    page.fill("#sourceUrl", URL)
    page.click("#fetchTasks")
    read_more = page.locator("#urlResults button.link")
    read_more.wait_for()
    fetch.assert_called_once_with(URL)
    read_more.click()
    page.locator("#urlResults").get_by_text("周六桂花广场", exact=False).wait_for()
    assert fetch.call_count == 2 and fetch.call_args.args == (SOURCE,)
    page.click("#urlResults button[data-import]")
    assert "周六桂花广场" in page.input_value("#brief")
    page.click("#backToList")
    assert page.input_value("#sourceUrl") == URL
    assert page.locator("#sourceLink").get_attribute("href") == SOURCE
    assert page.locator("#urlResults button.link").is_visible()
    assert fetch.call_count == 2
    assert not prompts and not ledger_path(root).exists()


def test_model_assistance_is_opt_in_and_uses_the_same_preview(board, monkeypatch):
    page, _, root = board
    brief = "我们需要一份简短的读书会邀请函，请说明周三上午九点见。"
    fetch = Mock(return_value=(FINAL_URL, brief, "text/plain"))
    model = Mock(
        return_value=json.dumps(
            {
                "tasks": [
                    {"title": "读书会邀请函", "brief": brief},
                    {"title": "无依据", "brief": "新增摄影需求"},
                ]
            }
        )
    )
    monkeypatch.setattr(sources, "fetch_public_text", fetch)
    monkeypatch.setattr(api, "call_llm", model)
    page.fill("#sourceUrl", URL)
    page.press("#sourceUrl", "Enter")
    page.wait_for_selector("#extractTasks")
    assert brief in page.text_content("#pageText")
    assert not model.called
    page.click("#extractTasks")
    page.wait_for_selector("#urlResults button[data-import]")
    assert page.locator("#urlResults button[data-import]").count() == 1
    fetch.assert_called_once_with(URL)
    assert model.call_count == 1 and brief in model.call_args.args[0]
    page.click("#urlResults button[data-import]")
    assert page.input_value("#brief") == brief
    assert page.locator("#sourceLink").get_attribute("href") == FINAL_URL
    page.click("#detach")
    assert not page.is_visible("#sourceLink")
    assert page.input_value("#brief") == brief
    assert not ledger_path(root).exists()
