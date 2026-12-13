"""Exercise the real dashboard with a local, per-test life-event queue."""

from urllib.parse import parse_qs, urlsplit

import pytest

from gaworld.events.candidates import candidate_by_key
from gaworld.events.life import list_life_event_templates
from tests.test_run_setup_browser import browser as browser
from tests.test_run_setup_browser import dashboard as dashboard

QUEUE = "/api/life-events"
CANDIDATE = "old_friend_reunion"


@pytest.fixture
def life_panel(dashboard):
    page, _, writes = dashboard
    template = list_life_event_templates()[0]
    candidate = candidate_by_key(CANDIDATE)

    def record(key, title, ids, status):
        return {
            **template,
            "template_key": template["key"],
            "id": key,
            "title": title,
            "agent_ids": ids,
            "status": status,
            "schedule_mode": "immediate",
            "created_by": "dashboard",
        }

    events = [
        record("city", "全体活动", [], "consumed"),
        record("other", "邻居搬家", [31], "consumed"),
        record("mine", "本周庆生", [7], "pending"),
    ]

    def serve(route):
        url = urlsplit(route.request.url)
        if url.path == QUEUE + "/candidates":
            agent = int(parse_qs(url.query)["agent_id"][0])
            return route.fulfill(
                json={
                    "agent_id": agent,
                    "agent_name": f"居民{agent}",
                    "signature": str(agent),
                    "candidates": [candidate],
                }
            )
        if route.request.method == "GET":
            return route.fulfill(json={"templates": [template], "events": events})
        body = route.request.post_data_json
        writes.append((url.path, body))
        if url.path == QUEUE + "/cancel":
            event = next(item for item in events if item["id"] == body["id"])
            event["status"] = "cancelled"
        else:
            entry = candidate if body.get("candidate_key") else template
            event = {**entry, "template_key": entry["key"], **body, "id": "new", "status": "pending"}
            events.append(event)
        return route.fulfill(json={"event": event, "events": events})

    page.route("**/api/life-events", serve)
    page.route("**/api/life-events/**", serve)
    page.reload()
    page.wait_for_function("state.pollTimer !== null")
    page.evaluate("clearInterval(state.pollTimer)")
    page.locator("#lifeEventPanel h2").click()
    page.locator("#lifeEventCandidates .candidate-tag").wait_for()
    return page, writes


def test_preview_then_schedule_for_the_selected_resident(life_panel):
    page, writes = life_panel
    assert page.locator("#lifeEventScopeSelect").input_value() == "current"
    effects = page.locator("#lifeEventEffects")
    previous = effects.inner_text()
    page.locator("#lifeEventCandidates .candidate-tag").click()
    assert page.locator("#lifeEventTitleInput").input_value() == "老友重逢"
    assert effects.inner_text() and effects.inner_text() != previous
    assert not writes

    day = page.locator("#lifeEventDayInput")
    assert not day.is_visible()
    page.locator("#lifeEventModeSelect").select_option("scheduled")
    day.fill("")
    submit = page.locator("#addLifeEventBtn")
    if submit.is_enabled():
        submit.click()
    assert not writes
    day.fill("2")
    page.locator("#lifeEventTimeInput").fill("10:30")
    page.locator("#lifeEventSeverityInput").fill("0.65")
    # An ordinary refresh must leave the candidate draft intact.
    page.evaluate("Promise.all([loadLifeEvents(), loadLifeEventCandidates()])")
    submit.click()
    page.locator("#lifeEventListBox", has_text="老友重逢").wait_for()
    [(path, body)] = writes
    assert path == QUEUE
    assert body["agent_ids"] == [7]
    assert body["candidate_key"] == CANDIDATE
    assert body["schedule_mode"] == "scheduled"
    assert int(body["day"]) == 2 and body["time"] == "10:30"
    assert body["severity"] == 0.65


def test_incorrect_ids_never_broadcast_or_partially_submit(life_panel):
    page, writes = life_panel
    page.locator("#lifeEventScopeSelect").select_option("ids")
    ids = page.locator("#lifeEventAgentInput")
    submit = page.locator("#addLifeEventBtn")
    for invalid in ("", "abc", "7,abc", "7,999"):
        ids.fill(invalid)
        if submit.is_enabled():
            submit.click()
        assert not writes
    ids.fill("2，7,2")
    with page.expect_response(lambda res: res.request.method == "POST"):
        submit.click()
    [(path, body)] = writes
    assert path == QUEUE and sorted(body["agent_ids"]) == [2, 7]


def test_broadcast_requires_confirmation_and_renders_title_as_text_on_mobile(life_panel):
    page, writes = life_panel
    page.set_viewport_size({"width": 360, "height": 760})
    page.emulate_media(color_scheme="dark")
    page.locator("#lifeEventScopeSelect").select_option("all")
    title = "<b id='event-markup'>活动</b>" + "abc" * 15
    page.locator("#lifeEventTitleInput").fill(title)
    submit = page.locator("#addLifeEventBtn")
    page.once("dialog", lambda dialog: dialog.dismiss())
    submit.click()
    assert not writes
    page.once("dialog", lambda dialog: dialog.accept())
    submit.click()
    box = page.locator("#lifeEventListBox")
    box.filter(has_text=title).wait_for()
    assert not page.locator("#event-markup").count()
    [(path, body)] = writes
    assert path == QUEUE and body["agent_ids"] == []
    assert page.locator("#lifeEventPanel").evaluate("el => el.scrollWidth <= el.clientWidth")
    assert box.evaluate("el => el.scrollWidth <= el.clientWidth")


def test_filter_by_resident_and_status_then_cancel_only_pending_event(life_panel):
    page, writes = life_panel
    box = page.locator("#lifeEventListBox")
    status = page.locator("#lifeEventStatusFilter")
    current = page.locator("#lifeEventOnlyCurrent")
    status.select_option("all")
    current.uncheck()
    assert "邻居搬家" in box.inner_text()
    current.check()
    assert "邻居搬家" not in box.inner_text()
    assert "全体活动" in box.inner_text() and "本周庆生" in box.inner_text()
    cancel = box.locator("[data-cancel-event]")
    status.select_option("consumed")
    assert "全体活动" in box.inner_text() and "本周庆生" not in box.inner_text()
    assert not cancel.count()
    status.select_option("pending")
    assert "全体活动" not in box.inner_text()
    page.once("dialog", lambda dialog: dialog.dismiss())
    cancel.click()
    assert not writes
    page.once("dialog", lambda dialog: dialog.accept())
    cancel.click()
    cancel.wait_for(state="detached")
    assert writes == [(QUEUE + "/cancel", {"id": "mine", "resident_scope": {"city": "", "world": ""}})]
    status.select_option("cancelled")
    assert "本周庆生" in box.inner_text() and not cancel.count()


def test_schedule_errors_and_hidden_fields_do_not_change_immediate_delivery(life_panel):
    page, writes = life_panel
    submit = page.locator("#addLifeEventBtn")
    mode = page.locator("#lifeEventModeSelect")
    mode.select_option("scheduled")
    page.locator("#lifeEventDayInput").fill("3.5")
    assert submit.is_disabled()
    page.locator("#lifeEventDayInput").fill("3")
    page.locator("#lifeEventTimeInput").fill("24:30")
    assert submit.is_disabled()
    mode.select_option("immediate")
    assert submit.is_enabled()
    with page.expect_response(lambda response: response.request.method == "POST"):
        submit.click()
    [(_, body)] = writes
    assert body["agent_ids"] == [7] and body["resident_scope"] == {"city": "", "world": ""}
    assert body["schedule_mode"] == "immediate" and "time" not in body and "day" not in body


def test_switching_residents_clears_the_other_persons_suggestion(life_panel):
    page, writes = life_panel
    page.locator("#lifeEventCandidates .candidate-tag").click()
    page.locator("#lifeEventResidentSelect").select_option("31")
    assert page.locator("#agentSelect").input_value() == "31"
    assert page.locator("#lifeEventTitleInput").input_value() != "老友重逢"
    assert "居民31" in page.locator("#lifeEventSummary").inner_text()
    page.locator("#lifeEventOnlyCurrent").check()
    history = page.locator("#lifeEventListBox")
    assert "邻居搬家" in history.inner_text() and "本周庆生" not in history.inner_text()
    page.evaluate("state.browsing = true; lifePanel.syncResident()")
    assert page.locator("#lifeEventBrowseNote").is_visible()
    assert not page.locator("#lifeEventWorkspace").is_visible()
    assert not writes


def test_preview_uses_configured_severity_and_custom_event_has_no_template_effects(life_panel):
    page, writes = life_panel
    effects = page.locator("#lifeEventEffects")
    page.locator("#lifeEventSeverityInput").fill("0")
    assert "+0.08" in effects.inner_text()
    page.locator("#lifeEventSeverityInput").fill("1")
    assert "+0.20" in effects.inner_text()
    page.evaluate("lifePanel.setQueue({events: [], severity_state_amplify: 0})")
    assert "+0.14" in effects.inner_text()
    page.locator("#lifeEventTemplateSelect").select_option("custom")
    assert not effects.inner_text()
    assert page.locator("#addLifeEventBtn").is_disabled()
    page.locator("#lifeEventTitleInput").fill("第一次举办读书会")
    page.locator("#lifeEventDescriptionInput").fill("在社区图书馆分享喜欢的书。")
    page.evaluate("setLocale('en')")
    assert page.locator("#lifeEventTemplateSelect").input_value() == "custom"
    assert page.locator("#lifeEventTitleInput").input_value() == "第一次举办读书会"
    with page.expect_response(lambda response: response.request.method == "POST"):
        page.locator("#addLifeEventBtn").click()
    [(_, body)] = writes
    assert body["template_key"] == "custom" and "candidate_key" not in body


def test_pending_shortcut_opens_collapsed_panel_and_polls_preserve_details(life_panel):
    page, writes = life_panel
    panel = page.locator("#lifeEventPanel")
    panel.locator("h2").click()
    assert page.locator("#lifeEventListBox").is_hidden()
    page.locator("#lifeEventPendingCount").click()
    assert page.locator("#lifeEventStatusFilter").input_value() == "pending"
    row = panel.locator(".life-record")
    assert row.count() == 1 and "本周庆生" in row.inner_text()
    row.locator("summary").click()
    page.evaluate("loadLifeEvents()")
    assert row.locator("details").evaluate("el => el.open")
    assert not writes
