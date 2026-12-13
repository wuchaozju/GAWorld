"""Exercise the crowd tab against local assets and in-memory session responses."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

SITE = Path(__file__).resolve().parents[1] / "site"
SESSIONS = "/api/crowdsourcing/sessions"
RESIDENTS = [
    {"id": 1, "name": "林夕", "job": "教师"},
    {"id": 11, "name": "吴晴", "job": "平面设计师"},
    {"id": 12, "name": "何雨", "job": "室内设计师"},
    {"id": 13, "name": "方平", "job": "会计"},
]


def _round(index, winner, answer):
    other = 11 if winner == 1 else 1
    return {
        "index": index,
        "selected": [1, 11],
        "attempts": [
            {"agent_id": winner, "text": answer},
            {"agent_id": other, "text": "设置反光标志" if index == 1 else "改造路灯并节能"},
        ],
        "scores": [
            {"agent_id": winner, "score": 0.9, "rationale": f"依据 {index}"},
            {"agent_id": other, "score": 0.6},
        ],
        "aggregate": {"method": "vote", "agent_id": winner, "agreement": index / 2, "votes": index},
        "judged": True,
    }


@pytest.fixture
def crowd():
    playwright = pytest.importorskip("playwright.sync_api")
    rounds = [_round(1, 1, "在校门口增设照明"), _round(2, 11, "改造路灯")]
    archive = {
        "id": "cw_saved",
        "task": "校门口的照明",
        "strategy": "vote",
        "status": "completed",
        "agent_ids": [1, 11],
        "rounds": 2,
        "current_round": 2,
        "round_summaries": [
            {"index": r["index"], "method": "vote", "aggregated_agent_id": r["aggregate"]["agent_id"]}
            for r in rounds
        ],
        "final_answer": "改造路灯",
        "final_agent_id": 11,
        "artifacts": [
            {"filename": "final.md", "url": "/output/crowdsourcing/sessions/cw_saved/artifacts/final.md"}
        ],
    }
    created = {}
    posts = []
    errors = []

    def serve(route):
        request = route.request
        path = urlsplit(request.url).path
        if path.startswith("/site/"):
            asset = (SITE / path.removeprefix("/site/")).resolve()
            if asset.is_relative_to(SITE) and asset.is_file():
                return route.fulfill(path=asset)
            return route.abort()
        if request.method == "POST":
            posts.append((path, request.post_data_json))
            if path == SESSIONS:
                created.update(request.post_data_json, id="cw_new", status="queued")
                return route.fulfill(json=created)
            if path == SESSIONS + "/cw_new/resume":
                created.update(status="running", error="")
                return route.fulfill(json=created)
            return route.abort()
        if path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if path == "/api/agents":
            return route.fulfill(json={"agents": RESIDENTS})
        if path == "/api/crowdsourcing/strategies":
            return route.fulfill(
                json={
                    "strategies": [{"id": key} for key in ("market", "vote", "elite", "debate")],
                    "defaults": {"strategy": "market", "rounds": 2, "participants_per_round": 4, "keep": 2},
                    "limits": {
                        "max_rounds": 3,
                        "max_pool_size": 5,
                        "max_participants_per_round": 5,
                        "max_keep": 5,
                    },
                }
            )
        if path == SESSIONS:
            return route.fulfill(json={"sessions": [archive]})
        if path == SESSIONS + "/cw_saved":
            return route.fulfill(json=archive)
        if path == SESSIONS + "/cw_saved/rounds":
            return route.fulfill(json={"rounds": rounds})
        if path == SESSIONS + "/cw_new":
            if created["status"] == "queued":
                created.update(status="failed", current_round=1, round_summaries=[], error="评审连接中断")
            return route.fulfill(json=created)
        if path.endswith("/events"):
            return route.fulfill(json={"events": []})
        if path.startswith("/api/"):
            return route.fulfill(json={})
        return route.abort()

    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            page = browser.new_page()
            page.set_default_timeout(5000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", serve)
            page.goto("http://gaworld.test/site/dashboard/collaboration.html")
            page.click("#crowdTabBtn")
            assert not errors
            page.wait_for_selector("#crowdPoolGrid .crowd-pool-chip")
            page.wait_for_function("getLocale() && document.getElementById('crowdRounds').value === '2'")
            yield page, posts
            assert not errors
        finally:
            browser.close()


def test_search_validate_launch_and_resume(crowd):
    page, posts = crowd
    page.fill("#crowdTaskInput", " 设计公交站台 ")
    page.fill("#crowdCriteriaInput", " 遮雨效果 ")
    page.fill("#crowdPoolSearch", "#1")
    page.locator("#crowdPoolGrid .crowd-pool-chip").click()
    assert page.is_disabled("#crowdStartBtn")
    page.fill("#crowdPoolSearch", "设计")
    assert page.locator("#crowdPoolGrid .crowd-pool-chip").count() == 2
    page.click("#crowdPoolAll")
    page.fill("#crowdPoolSearch", "")
    assert page.locator("#crowdPoolGrid [aria-pressed=true]").count() == 3
    page.click('#crowdStrategyGrid [data-strategy="debate"]')
    # Two rounds with three then two participants, each plus a judge, two critiques and a final decision.
    assert "13" in page.inner_text("#crowdCostEstimate")
    for field, invalid, valid in [("Rounds", "4", "2"), ("Participants", "1.5", "4"), ("Keep", "", "2")]:
        page.fill("#crowd" + field, invalid)
        assert page.get_attribute("#crowd" + field, "aria-invalid") == "true"
        assert page.is_disabled("#crowdStartBtn")
        if field == "Keep":
            page.uncheck("#crowdPruneEnabled")
            assert page.is_disabled("#crowdKeep") and page.is_enabled("#crowdStartBtn")
            page.check("#crowdPruneEnabled")
        page.fill("#crowd" + field, valid)
        assert page.is_enabled("#crowdStartBtn")
    assert posts == []
    page.click("#crowdStartBtn")
    page.wait_for_selector("#crowdResumeBtn:enabled")
    assert posts == [
        (
            SESSIONS,
            {
                "strategy": "debate",
                "task": "设计公交站台",
                "criteria": "遮雨效果",
                "agent_ids": [1, 11, 12],
                "rounds": 2,
                "participants_per_round": 3,
                "prune": {"enabled": True, "keep": 2, "explore_ratio": 0.25},
            },
        )
    ]
    assert "评审连接中断" in page.inner_text("#crowdSessionNotice")
    assert page.get_attribute("#crowdProgress", "aria-valuenow") == "0"
    page.click("#crowdResumeBtn")
    page.wait_for_selector("#crowdPauseBtn:enabled")
    assert page.is_hidden("#crowdSessionNotice")
    page.once("dialog", lambda dialog: dialog.dismiss())
    with page.expect_event("dialog") as confirmation:
        page.click("#crowdCancelBtn")
    assert confirmation.value.type == "confirm"
    assert [path for path, _ in posts] == [SESSIONS, SESSIONS + "/cw_new/resume"]


@pytest.mark.parametrize(("width", "theme"), [(390, "dark"), (1200, "light")])
def test_history_rounds_download_and_return_to_draft(crowd, width, theme):
    page, posts = crowd
    page.set_viewport_size({"width": width, "height": 850})
    page.emulate_media(color_scheme=theme)
    page.fill("#crowdTaskInput", "保留这份草稿")
    page.click("#crowdHistoryBtn")
    entry = page.locator("#crowdHistory .session-entry", has_text="校门口的照明")
    entry.wait_for()
    page.fill("#crowdHistory input[type=search]", "停车位")
    page.wait_for_selector("#crowdHistory .history-missing")
    assert entry.is_hidden()
    page.fill("#crowdHistory input[type=search]", "照明")
    entry.click()
    page.wait_for_selector("#crowdAttemptList .crowd-attempt-answer")
    assert page.is_hidden("#crowdHistory")
    assert page.is_hidden("#crowdBidTable")
    assert page.get_attribute("#crowdProgress", "aria-valuenow") == "100"
    assert "改造路灯" in page.inner_text("#crowdAttemptList")
    assert "100%" in page.inner_text("#crowdAgreement")
    assert "2" in page.inner_text("#crowdAttemptList .crowd-attempt-votes")
    first = page.locator("#crowdRoundStrip .crowd-round-chip").first
    first.click()
    assert first.get_attribute("aria-pressed") == "true"
    assert "50%" in page.inner_text("#crowdAgreement")
    assert "在校门口增设照明" in page.inner_text("#crowdAttemptList")
    assert "依据 1" in page.inner_text("#crowdAttemptList")
    assert "改造路灯" not in page.inner_text("#crowdAttemptList")
    assert "改造路灯" in page.inner_text("#crowdFinalAnswer")
    page.evaluate("setLocale('en')")
    assert page.inner_text("#crowdStatus") == "Completed"
    assert first.get_attribute("aria-pressed") == "true"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    with page.expect_download() as download:
        page.click("#crowdArtifactList .artifact-download")
    assert download.value.suggested_filename == "final.md"
    assert "改造路灯" in download.value.path().read_text(encoding="utf-8")
    page.click("#crowdNewTaskBtn")
    assert page.is_visible("#crowdTaskInput")
    assert page.input_value("#crowdTaskInput") == "保留这份草稿"
    assert not posts
