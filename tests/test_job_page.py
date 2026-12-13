"""Extraction is offline. All examples are fictitious page fixtures."""

import json

import pytest

from gaworld.work.job_page import parse_page


def test_jobposting_graph_and_item_list_ignore_other_metadata_and_duplicate_posts():
    job = {
        "@type": "JobPosting",
        "title": "翻译讲义",
        "description": "<p>英译中</p><ul><li>保留图片</li><li>保留图注</li></ul>",
        "skills": ["英语", "编辑"],
        "url": "/translation",
        "acceptanceCriteria": "提交终稿",
        "fileFormat": "Markdown",
        "baseSalary": {"currency": "USD", "value": {"minValue": 90, "maxValue": 120}},
    }
    data = {
        "@graph": [
            {"@type": "Article", "name": "Can I work here?"},
            job,
            {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "item": job}]},
        ]
    }
    raw = f'<title>任务 &amp; 委托</title><script type="application/ld+json">{json.dumps(data)}</script><article class="job">重复的界面</article>'
    page = parse_page(raw, "text/html; charset=utf-8")
    assert page["title"] == "任务 & 委托"
    assert page["text"] == "重复的界面"
    assert page["tasks"] == [
        {
            "title": "翻译讲义",
            "brief": "英译中\n保留图片\n保留图注",
            "criteria": "提交终稿",
            "format": "md",
            "skills": ["英语", "编辑"],
            "url": "/translation",
            "reward_text": "90–120 USD",
        }
    ]


def test_job_cards_and_hidden_material():
    raw = """
    <head><script type="application/ld+json">broken</script></head>
    <nav>错误1</nav><aside>错误2</aside><div hidden>错误3</div>
    <script>alert('错误4')</script><style>.错误5 {}</style>
    <div class="ad-banner">错误6</div><button>错误7</button>
    <section class="jobs">
      <article class="task-card">
        <h2><a href="/post/1">销售报表</a></h2>
        <p>合并一、二季度数据。</p><div class="skills">Excel、数据整理</div>
        <div class="price">¥300</div><p>验收标准：总额吻合</p><p>交付格式：CSV</p>
      </article>
      <div class="job-item">
        <h2>活动文案</h2><p>写给中学生的招募启事</p>
      </div>
    </section>
    """
    page = parse_page(raw, "application/xhtml+xml")
    assert "错误" not in str(page)
    table, copy = page["tasks"]
    assert table["title"] == "销售报表" and table["url"] == "/post/1"
    assert table["skills"] == ["Excel", "数据整理"]
    assert table["criteria"] == "总额吻合"
    assert table["reward_text"] == "¥300" and table["format"] == "csv"
    assert copy["brief"] == "写给中学生的招募启事" and not copy["reward_text"]


def test_unmarked_article_has_text_for_manual_preview_and_no_task():
    page = parse_page(
        "<h1>一篇文章</h1><article><h2>标题</h2><p>导语</p><ul><li>新闻</li></ul></article>", "text/html"
    )
    assert not page["tasks"]
    assert page["text"] == "一篇文章\n标题\n导语\n新闻"


def test_task_list_with_links():
    page = parse_page(
        "<h1>任务列表</h1><ul><li><a href='a'>校对</a></li><li><a href='b'>翻译</a></li></ul>", "text/html"
    )
    assert [(t["title"], t["url"]) for t in page["tasks"]] == [("校对", "a"), ("翻译", "b")]


@pytest.mark.parametrize(
    "raw,kind",
    [
        ("# 任务清单\n- 校对\n预算：协商\n- 翻译", "text/markdown"),
        ("任务一：校对\n预算：协商\n任务二：翻译", "text/plain"),
        ("- [ ] 校对\n预算：协商\n- [ ] 翻译", "text/markdown"),
        ("<h2>任务一：校对</h2><p>预算：协商</p><h2>任务二：翻译</h2>", "text/html"),
    ],
)
def test_explicit_task_sections(raw, kind):
    page = parse_page(raw, kind)
    assert [t["title"] for t in page["tasks"]] == ["校对", "翻译"]
    assert page["tasks"][0]["reward_text"] == "协商"


def test_json_envelope_limits_dedup_and_unknown_format():
    a = {"title": "修订", "brief": "保留脚注", "format": "exe", "reward": 0}
    data = {
        "title": "Index",
        "data": {"tasks": [a, a] + [{"title": f"t{i}", "description": "x" * 1800} for i in range(25)]},
    }
    page = parse_page(json.dumps(data), "application/json")
    assert page["truncated"] and len(page["text"]) == 30000
    assert len(page["tasks"]) == 20
    assert page["tasks"][0]["reward_text"] == "0" and not page["tasks"][0]["format"]
    assert page["tasks"][1]["title"] == "t0"
    assert not parse_page('{"title":"Site title"}', "application/json")["tasks"]


def test_plain_html_detail_without_styling():
    page = parse_page(
        "<main><h1>整理志愿者签到单</h1><p>按日期合并</p><p>验收标准：去重</p><p>交付格式：CSV</p></main>",
        "text/html",
    )
    (task,) = page["tasks"]
    assert task["title"] == page["title"] == "整理志愿者签到单"
    assert task["criteria"] == "去重" and task["format"] == "csv"


def test_table_headers_and_extra_items_are_not_task_rows():
    header = "<tr><th>任务</th><th>说明</th></tr>"
    rows = "".join(f"<tr><td>任务{i}</td><td>整理说明</td></tr>" for i in range(21))
    page = parse_page(f'<table class="task-list">{header}{rows}</table>', "text/html")
    assert len(page["tasks"]) == 20 and page["truncated"]
    assert page["tasks"][0]["title"] == "任务0"
    assert page["tasks"][-1]["brief"] == "整理说明"


def test_list_items_without_closing_tags():
    page = parse_page("<h2>Tasks</h2><ul><li>Translate<li>Proofread</li></ul>", "text/html")
    assert [t["title"] for t in page["tasks"]] == ["Translate", "Proofread"]


@pytest.mark.parametrize(
    "data",
    [
        [
            {"id": 1, "userId": 2, "title": "buy tea", "completed": False},
            {"id": 2, "title": "done", "completed": True},
        ],
        {"todos": [{"todo": "buy tea", "completed": False}, {"todo": "done", "completed": True}]},
    ],
)
def test_only_open_todos_are_listed(data):
    page = parse_page(json.dumps(data), "application/json")
    (task,) = page["tasks"]
    assert task["title"] == task["brief"] == "buy tea"
    assert not task["reward_text"]


def test_job_list_filters_do_not_become_tasks_and_first_heading_link_wins():
    page = parse_page(
        '<div class="jobs"><div class="jobs-filter"><ul><li>Type</li><li>Category</li></ul></div>'
        '<ol class="list-recent-jobs"><li><h2><span>New</span> <a href="/jobs/123/">Writer</a>'
        '<br>Acme <a href="/jobs/location/mars/">Mars</a></h2>中文文案</li></ol>'
        '<li><a href="/jobs/type/illustration/">Art</a></li></div>'
        "<ul><li>Other heading<p>Unrelated content</p></li></ul>",
        "text/html",
    )
    (task,) = page["tasks"]
    assert task["title"] == "Writer" and task["url"] == "/jobs/123/"
    assert "Acme" in task["brief"] and "中文文案" in task["brief"]


def test_issues_keep_the_public_page_link_and_skip_closed_entries():
    issue = {"title": "修订附录", "url": "/api/1", "html_url": "/issues/1", "state": "open"}
    raw = json.dumps([issue, {**issue, "title": "已关闭", "state": "closed"}])
    (task,) = parse_page(raw, "application/json")["tasks"]
    assert task["url"] == "/issues/1" and task["title"] == "修订附录"


def test_completed_checklist_entries_are_not_tasks_or_instructions():
    text = "# Tasks\n- [ ] 校对\n保留目录\n- [x] 翻译\n稿件已交\n- [ ] 排版"
    first, second = parse_page(text, "text/markdown")["tasks"]
    assert first["brief"] == "保留目录" and second["title"] == "排版"


def test_detail_uses_article_not_page_banner_or_location_link():
    raw = """
    <body class="jobs single-job">
      <header><a href="/">主页</a><h2>欢迎！</h2><h1>今日推荐</h1></header>
      <article class="text">
        <h1>翻译手册 <span class="listing-new">New</span><br>资料社
          <a href="/jobs/location/paris/">巴黎</a></h1>
        <div class="job-description"><h2>工作要求</h2><p>把使用手册翻译成法文</p></div>
      </article>
    </body>"""
    (task,) = parse_page(raw, "text/html")["tasks"]
    assert task["title"] == "翻译手册" and not task["url"]
    assert "翻译成法文" in task["brief"] and "欢迎" not in task["brief"]


def test_task_list_with_title_links_and_nested_descriptions():
    raw = """
    <ul class="task-list">
      <li><a href="a">校对</a></li>
      <li><h2><a href="b">翻译</a></h2><p class="task-description">英译中。</p></li>
    </ul>"""
    first, second = parse_page(raw, "text/html")["tasks"]
    assert first["title"] == "校对" and first["url"] == "a"
    assert second["brief"] == "英译中。" and second["url"] == "b"
