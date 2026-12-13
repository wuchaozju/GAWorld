import pytest

from gaworld.accounts import ownership, policy
from gaworld.apps import background_api as api
from gaworld.apps.routes import dispatch_get, dispatch_post
from gaworld.background.population import Scenario
from gaworld.background.store import World

BASE = "/api/background/"


def create(**settings):
    result, status = dispatch_post(BASE + "scenarios", {"size": 5000, **settings})
    assert status == 201, result
    return result["id"]


def view(sid, **params):
    body, code = dispatch_get(BASE + "view", {k: [str(v)] for k, v in {"scenario": sid, **params}.items()})
    assert code == 200, body
    return body


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(api.world_paths, "memory_base_dir", lambda: str(tmp_path))


def test_district_to_interview_and_actual_followup(monkeypatch):
    sid = create()
    initial = view(sid)
    assert len(initial["districts"]) == 128 and initial["day"] == 12
    d = initial["districts"][initial["district"] - 1]
    assert d["people"] > 0 and d["exposures"] == d["diverted"] + d["missed"]
    assert sum(x["population"] for x in initial["districts"]) == 5000
    number = initial["residents"][0]["number"]
    selected = view(sid, resident=number)
    assert selected["resident"]["home_district"] == d["id"]
    monkeypatch.setattr(
        api.providers,
        "call_llm",
        lambda prompt, **kw: (
            '{"choice":["骑车"]}' if "【问题】\n从明天" in prompt else '{"answer":"线路停运了。"}'
        ),
    )
    payload = {
        "scenario": sid,
        "resident": number,
        "day": 12,
        "request_id": "a" * 32,
        "provider": "ollama_gemma4",
    }
    assert dispatch_post(BASE + "interview", payload)[1] == 200
    assert dispatch_post(BASE + "interview", payload)[1] == 200
    assert dispatch_post(BASE + "advance", {"scenario": sid, "day": 30})[1] == 200
    after = view(sid, resident=number)
    assert len(after["history"]) == 1
    assert after["resident"]["commute"] == "骑车"
    assert [r["day"] for r in after["followup"]] == list(range(13, 31))
    assert sum(r["status"] == "attended" for r in after["followup"]) == after["resident"]["cycling_days"] > 0
    assert dispatch_post(BASE + "interview", dict(payload, request_id="b" * 32))[1] == 409


def test_pagination_ownership_and_open_service(tmp_path):
    sid = create(size=50_000)
    page = view(sid)
    other = view(sid, district=page["district"], offset=len(page["residents"]))
    assert other["residents"] and other["residents"][0] != page["residents"][0]
    assert not view(create(closure_line=0))["residents"]
    assert dispatch_post(BASE + "scenarios", {"size": -2})[1] == 400
    token = ownership.USER.set({"id": 42, "role": "member"})
    try:
        assert dispatch_get(BASE + "scenarios", {})[0]["scenarios"] == []
        assert dispatch_post(BASE + "advance", {"scenario": sid, "day": 13})[1] == 404
        assert dispatch_get(BASE + "view", {"scenario": ["../other"]})[1] == 404
    finally:
        ownership.USER.reset(token)
    assert policy.required("POST", BASE + "advance") == "world"
    assert policy.quota_gated(BASE + "interview")
    World(tmp_path / "background_population").advance(12, Scenario(500))
    assert view("active")["day"] == 12
    assert dispatch_post(BASE + "advance", {"scenario": "active", "day": 16})[1] == 409


def test_console_browser_tracks_single_and_paired_scenarios(monkeypatch):
    import threading
    from http.server import ThreadingHTTPServer

    from gaworld.apps.dashboard_server import DashboardHandler

    playwright = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(
        api.providers, "available_providers", lambda: [{"name": "fixture", "model": "fixture"}]
    )
    monkeypatch.setattr(
        api.providers,
        "call_llm",
        lambda prompt, **kw: (
            '{"choice":["骑车"]}' if "【问题】\n从明天" in prompt else '{"answer":"公交停运。"}'
        ),
    )
    with playwright.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        with ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/console#background"
                page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
                page.goto(url)
                panel = page.frame_locator("iframe[title=background]")
                panel.locator("#size").fill("5000")
                panel.locator("#create button[type=submit]").click()
                panel.locator("#people button").first.click()
                panel.locator("#interview button").click()
                panel.locator("#advance-seven").click()
                playwright.expect(panel.locator("#observations tbody tr")).to_have_count(7)
                assert "骑车" in panel.locator("#decision").inner_text()
                sid = panel.locator("#scenarios").input_value()
                person = panel.locator("#person-id").inner_text().split(":")[1]
                page.goto(url + f"?scenario={sid}&resident={person}")
                playwright.expect(panel.locator("#person-id")).to_have_text("bg:" + person)
                assert panel.locator("body").evaluate("b=>b.scrollWidth<=window.innerWidth")

                panel.locator("#run-mode").select_option("paired")
                panel.locator("#create button[type=submit]").click()
                panel.locator("#pair-clock").wait_for()
                panel.locator("#district-ranking summary").click()
                playwright.expect(panel.locator("#all-deltas tbody tr")).to_have_count(128)
                panel.locator("#lookup-number").fill("5000")
                panel.locator("#find-person button").click()
                playwright.expect(panel.locator("#journeys tbody tr")).to_have_count(12)
                panel.locator("#pair-seven").click()
                playwright.expect(panel.locator("#journeys tbody tr")).to_have_count(19)
                pair_id = panel.locator("#scenarios").input_value()
                page.goto(url + f"?scenario={pair_id}&resident=5000")
                playwright.expect(panel.locator("#person-id")).to_have_text("bg:5000")
                playwright.expect(panel.locator("#journeys tbody tr")).to_have_count(19)
                question = "第12天有没有到岗？"
                panel.locator("#question").fill(question)
                panel.locator("#ask").click()
                answers = panel.locator(".pair-answers section")
                playwright.expect(answers).to_have_count(2)
                playwright.expect(answers.nth(0).locator("h3")).to_have_text("正常开行")
                playwright.expect(answers.nth(1).locator("h3")).to_have_text("停运场景")
                playwright.expect(panel.locator("#transcripts > p")).to_have_text(question)
                panel.locator("#pair-one").click()
                panel.locator("#include-later").check()
                playwright.expect(panel.locator("#journeys tbody tr")).to_have_count(20)
                panel.locator("#question").fill("第20天也排班了吗？")
                panel.locator("#ask").click()
                playwright.expect(panel.locator("#pair-history option")).to_have_count(2)
                page.reload()
                playwright.expect(answers).to_have_count(2)
                panel.locator("#pair-history").select_option(index=1)
                playwright.expect(panel.locator("#transcripts > p")).to_have_text(question)
                playwright.expect(panel.locator("#journeys tbody tr")).to_have_count(19)
                assert panel.locator("body").evaluate("b=>b.scrollWidth<=window.innerWidth")
                panel.locator("#scenarios").select_option(sid)
                panel.locator("#people button").first.click()
                playwright.expect(panel.locator("#interview")).to_be_visible()
                playwright.expect(panel.locator("#journey-panel")).to_be_hidden()

                panel.locator("#template").select_option("learning")
                panel.locator("#event-title").fill("开放自习室")
                panel.locator("#add-rule").click()
                panel.locator("#rules .change").last.fill("-5")
                panel.locator("#create button[type=submit]").click()
                playwright.expect(panel.locator("#scenario-title")).to_contain_text("开放自习室")
                event_id = panel.locator("#scenarios").input_value()
                page.reload()
                playwright.expect(panel.locator("#scenario-title")).to_contain_text("开放自习室")
                page.goto(url + f"?scenario={event_id}&resident=1")
                playwright.expect(panel.locator("#journeys tbody tr")).to_have_count(12)
                playwright.expect(panel.locator("#journeys tbody tr").nth(2)).to_contain_text("30")
                panel.locator("#different-only").check()
                playwright.expect(panel.locator("#journeys tbody tr")).to_have_count(3)
                panel.locator("#ask").click()
                playwright.expect(panel.locator(".pair-answers section h3").first).to_have_text("无事件基线")
                page.reload()
                playwright.expect(panel.locator(".pair-answers section")).to_have_count(2)
                panel.locator("#event-rules-view summary").click()
                panel.locator("#copy-event").click()
                playwright.expect(panel.locator("#event-title")).to_have_value("开放自习室")
                playwright.expect(panel.locator("#rules .change").last).to_have_value("-5")
                assert panel.locator("body").evaluate("b=>b.scrollWidth<=window.innerWidth")

                import json

                rule = {"start": 1, "end": 3, "change": 5, "district": 0, "group": "all"}
                measures = [
                    {"metric": name, "unit": unit, "baseline": 10, "rules": [rule]}
                    for name, unit in [("票价", "元"), ("等待时间", "分钟")]
                ]
                monkeypatch.setattr(
                    api.providers,
                    "call_llm",
                    lambda *args, **kw: json.dumps(
                        {"event": {"title": "社区活动", "indicators": measures}, "day": 5, "size": 100}
                    ),
                )
                original_count = panel.locator("#scenarios option").count()
                playwright.expect(panel.locator("#draft-description")).to_be_hidden()
                panel.locator(".draft-option summary").click()
                panel.locator("#draft-description").fill("模拟社区活动的票价和等待时间。")
                panel.locator("#draft-form button").click()
                playwright.expect(panel.locator(".indicator-editor")).to_have_count(2)
                assert panel.locator("#scenarios option").count() == original_count
                panel.locator(".indicator-editor .change").last.fill("-3")
                panel.locator("#run-scenario").click()
                playwright.expect(panel.locator("#indicator-totals tbody tr")).to_have_count(2)
                panel.locator("#inspect-indicator").select_option("1")
                playwright.expect(panel.locator("#log-title")).to_contain_text("等待时间")
                playwright.expect(
                    panel.locator("#journeys tbody tr").first.locator("td").nth(2)
                ).to_have_text("7")
                assert panel.locator("body").evaluate("b=>b.scrollWidth<=window.innerWidth")
            finally:
                browser.close()
                server.shutdown()


def test_paired_districts_and_daily_outcomes():
    from dataclasses import replace

    from gaworld.background.population import Population

    sid = create(paired=True, size=300, closure_line=4, closure_start=3, closure_end=9)
    assert dispatch_post(BASE + "advance", {"scenario": sid, "day": 14})[1] == 200
    page = view(sid)
    assert page["paired"] and page["day"] == 14
    cfg = Scenario(**page["config"])
    arms = [Population.create(replace(cfg, closure_line=0)), Population.create(cfg)]
    # The ordinary engine records per-person observations through its existing follow-up path.
    for pop in arms:
        pop.followups = {str(n): [] for n in range(1, cfg.size + 1)}
        for _ in range(14):
            pop.step()
    for d in page["districts"]:
        for label, pop in zip(("normal", "suspended"), arms, strict=True):
            relevant = [
                r
                for n, hist in pop.followups.items()
                if pop.resident(int(n))["home_district"] == d["id"]
                for r in hist
            ]
            assert d[label] == {
                key: sum(r["status"] == key for r in relevant) for key in ("missed", "diverted")
            }
        assert d["delta"] == {key: d["suspended"][key] - d["normal"][key] for key in d["normal"]}
    for n in (1, page["residents"][0]["number"], cfg.size):
        selected = view(sid, resident=n)
        assert selected["resident"]["id"] == f"bg:{n}"
        for i, row in enumerate(selected["journeys"]):
            for label, pop in zip(("normal", "suspended"), arms, strict=True):
                assert row[label] == pop.followups[str(n)][i]
        assert len(selected["journeys"]) == 14
    assert dispatch_post(BASE + "advance", {"scenario": sid, "day": 12})[1] == 200
    assert view(sid)["day"] == 14
    assert dispatch_post(BASE + "interview", {"scenario": sid})[1] == 400
    assert dispatch_post(BASE + "scenarios", {"paired": True, "closure_line": 0})[1] == 400


def test_pair_rollback_and_block_boundaries(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    import gaworld.background.paired as paired

    sid = create(paired=True, size=paired.BLOCK_SIZE + 1)
    before = view(sid, resident=paired.BLOCK_SIZE + 1)
    original = paired._save

    def fail_second(db, arm, pop):
        if arm == "suspended":
            raise OSError("checkpoint failure")
        original(db, arm, pop)

    with monkeypatch.context() as m:
        m.setattr(paired, "_save", fail_second)
        with pytest.raises(OSError, match="checkpoint failure"):
            dispatch_post(BASE + "advance", {"scenario": sid, "day": 13})
    assert view(sid, resident=paired.BLOCK_SIZE + 1) == before
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: dispatch_post(BASE + "advance", {"scenario": sid, "day": 13})[1], range(2))
        )
    assert results == [200, 200]
    for n in (1, paired.BLOCK_SIZE, paired.BLOCK_SIZE + 1):
        data = view(sid, resident=n)
        assert [r["day"] for r in data["journeys"]] == list(range(1, 14))
    token = ownership.USER.set({"id": 456, "role": "member"})
    try:
        assert dispatch_get(BASE + "view", {"scenario": [sid]})[1] == 404
    finally:
        ownership.USER.reset(token)


def test_same_question_is_grounded_in_each_arm_and_saved_together(monkeypatch):
    sid = create(paired=True, size=50_000)
    payload = {
        "scenario": sid,
        "resident": 221,
        "day": 12,
        "question": "第12天你是怎么上班的？",
        "request_id": "e" * 32,
        "provider": "ollama_gemma4",
    }
    before = view(sid, resident=221)
    prompts = []

    def ask(prompt, **options):
        assert options["provider"] == payload["provider"] and not options["allow_fallback"]
        assert payload["question"] in prompt and "bg:221" in prompt
        prompts.append(prompt)
        return '{"answer":"未能到岗。"}' if "停运缺勤" in prompt else '{"answer":"乘公交到岗。"}'

    monkeypatch.setattr(api.providers, "call_llm", ask)
    body, status = dispatch_post(BASE + "interview", payload)
    assert status == 200, body
    record = body["record"]
    interviewed = view(sid, resident=221)
    for key in ("day", "resident", "districts", "journeys"):
        assert interviewed[key] == before[key]
    assert record["answers"] == {"normal": "乘公交到岗。", "suspended": "未能到岗。"}
    assert all("未能到岗。" not in p and "乘公交到岗。" not in p for p in prompts)
    assert dispatch_post(BASE + "interview", payload) == (body, 200)
    assert len(prompts) == 2
    assert dispatch_post(BASE + "interview", dict(payload, question="换一个问题"))[1] == 409
    assert dispatch_post(BASE + "advance", {"scenario": sid, "day": 19})[1] == 200
    after = view(sid, resident=221)
    assert after["history"] == [record] and after["journeys"][:12] == before["journeys"]
    assert after["interviewed"] == ["bg:221"] and not view(sid, resident=1)["history"]
    assert dispatch_post(BASE + "interview", dict(payload, request_id="a" * 32))[1] == 409

    def fail_one(prompt, **options):
        if "停运缺勤" in prompt:
            raise RuntimeError("provider unavailable")
        return '{"answer":"正常到岗。"}'

    monkeypatch.setattr(api.providers, "call_llm", fail_one)
    assert dispatch_post(BASE + "interview", dict(payload, day=19, request_id="a" * 32))[1] == 502
    assert view(sid, resident=221)["history"] == [record]


def test_custom_indicator_targets_overlap_and_observational_interview(monkeypatch):
    spec = {
        "title": "学习资源",
        "metric": "学习时长",
        "unit": "分钟",
        "baseline": 20,
        "rules": [
            {"start": 2, "end": 4, "group": "all", "district": 0, "change": 15},
            {"start": 3, "end": 5, "group": "employed", "district": 1, "change": -5},
        ],
    }
    sid = create(kind="event", event=spec, day=1)
    first = view(sid)
    assert first["kind"] == "event" and first["day"] == 1
    assert sum(r["event"] for r in first["districts"]) == 5000 * 20
    assert all(row["delta"] == row["people"] == 0 for row in first["districts"])
    assert dispatch_post(BASE + "advance", {"scenario": sid, "day": 6}) == ({"day": 6}, 200)
    # Independently obtain the matched roster (including its original employment assignments).
    from gaworld.background.population import Population

    roster = Population.create(Scenario(size=5000, seed=42))
    employed = roster.columns["employed"] & (roster.columns["home"] == 0)
    number = next(i + 1 for i, yes in enumerate(employed) if yes)
    person = view(sid, resident=number)
    assert [row["event"] for row in person["journeys"]] == [20, 35, 30, 30, 15, 20]
    assert {row["baseline"] for row in person["journeys"]} == {20}
    district = person["districts"][0]
    assert district["delta"] == district["population"] * 45 - int(employed.sum()) * 15
    assert district["event"] == district["baseline"] + district["delta"]
    assert sum(row["people"] for row in person["districts"]) == 5000
    calls = []

    def ask(prompt, **kw):
        assert spec["metric"] in prompt and f"bg:{number}" in prompt and "第3天呢？" in prompt
        calls.append(prompt)
        return '{"answer":"有30分钟。"}' if spec["title"] in prompt else '{"answer":"有20分钟。"}'

    monkeypatch.setattr(api.providers, "call_llm", ask)
    payload = {
        "scenario": sid,
        "resident": number,
        "request_id": "8" * 32,
        "day": 6,
        "question": "第3天呢？",
        "provider": "ollama_gemma4",
    }
    response, code = dispatch_post(BASE + "interview", payload)
    assert code == 200 and response["record"]["answers"] == {"baseline": "有20分钟。", "event": "有30分钟。"}
    assert dispatch_post(BASE + "interview", payload)[0] == response and len(calls) == 2
    baseline_prompt = next(p for p in calls if spec["title"] not in p)
    assert "[3, 30]" not in baseline_prompt
    assert view(sid, resident=number)["history"] == [response["record"]]
    assert dispatch_post(BASE + "advance", {"scenario": sid, "day": 2}) == ({"day": 6}, 200)
    token = ownership.USER.set({"id": 42, "role": "member"})
    try:
        assert dispatch_get(BASE + "view", {"scenario": [sid]})[1] == 404
    finally:
        ownership.USER.reset(token)
    for broken in ([], [dict(spec["rules"][0], end=1)], [dict(spec["rules"][0], group="missing")]):
        assert (
            dispatch_post(BASE + "scenarios", {"kind": "event", "event": dict(spec, rules=broken)})[1] == 400
        )


def test_natural_language_draft_is_read_only_and_edits_drive_all_results(monkeypatch):
    import json

    rule = {"start": 3, "end": 5, "district": 0, "group": "all", "change": 15}
    event = {
        "title": "阅读周",
        "indicators": [
            {"metric": "学习时长", "unit": "分钟", "baseline": 20, "rules": [rule]},
            {"metric": "图书支出", "unit": "元", "baseline": 10, "rules": [dict(rule, change=8)]},
        ],
    }
    proposal = {"size": 500, "day": 7, "event": event}

    def generate(prompt, **kwargs):
        assert (
            "描述阅读周" in prompt and kwargs["provider"] == "ollama_gemma4" and not kwargs["allow_fallback"]
        )
        return json.dumps(proposal, ensure_ascii=False)

    monkeypatch.setattr(api.providers, "call_llm", generate)
    request = {"description": "描述阅读周", "provider": "ollama_gemma4"}
    preview, status = dispatch_post(BASE + "draft", request)
    assert status == 200 and preview["event"] == event and preview["size"] == 500
    assert not dispatch_get(BASE + "scenarios", {})[0]["scenarios"]
    assert policy.quota_gated(BASE + "draft") and policy.required("POST", BASE + "draft") == "world"
    assert dispatch_post(BASE + "draft", dict(request, description=" "))[1] == 400
    monkeypatch.setattr(api.providers, "call_llm", lambda *args, **kw: "{}")
    assert dispatch_post(BASE + "draft", request)[1] == 502
    assert not dispatch_get(BASE + "scenarios", {})[0]["scenarios"]
    preview["event"]["indicators"][1]["rules"][0]["change"] = 6
    sid = create(kind="event", **preview)
    got = view(sid, resident=1, indicator=1)
    assert [v["delta"] for v in got["summary"]] == [500 * 3 * 15, 500 * 3 * 6]
    assert [v["event"] for v in got["journeys"]] == [10, 10, 16, 16, 16, 10, 10]
    assert view(sid, resident=1)["journeys"][2]["event"] == 35
    assert dispatch_get(BASE + "view", {"scenario": [sid], "indicator": ["2"]})[1] == 400
    assert (
        dispatch_post(
            BASE + "scenarios",
            {"kind": "event", "event": dict(event, indicators=[event["indicators"][0]] * 2)},
        )[1]
        == 400
    )

    def ask(prompt, **kw):
        assert "学习时长" in prompt and "图书支出" in prompt
        if "场景：阅读周" in prompt:
            assert "[3, 5, 35]" in prompt and "[3, 5, 16]" in prompt
            return '{"answer":"35分钟，16元"}'
        assert "[1, 7, 20]" in prompt and "[1, 7, 10]" in prompt and "[3, 5, 35]" not in prompt
        return '{"answer":"20分钟，10元"}'

    monkeypatch.setattr(api.providers, "call_llm", ask)
    result, status = dispatch_post(
        BASE + "interview",
        {"scenario": sid, "resident": 1, "day": 7, "request_id": "1" * 32, "provider": "ollama_gemma4"},
    )
    assert status == 200 and result["record"]["answers"] == {
        "baseline": "20分钟，10元",
        "event": "35分钟，16元",
    }
