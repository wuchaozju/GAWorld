"""Drive the actual forms, world API, queue and daily settlement with no live dashboard."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from gaworld.apps import organizations_api as api
from tests.test_organization_governance import boot, queue

ROOT = Path(__file__).resolve().parents[1]


def test_found_and_leave_from_dashboard(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    svc = boot(
        tmp_path,
        founding={"enabled": True, "minimum_members": 2},
        participation={"enabled": True},
        agreements={"enabled": True},
        business={"enabled": True},
        elections={"enabled": True},
        norms={"enabled": True},
        agenda={"enabled": True, "slots": 1},
        migration={"enabled": True},
    )
    monkeypatch.setattr(api.world_paths, "memory_base_dir", lambda: str(tmp_path / "memory"))
    monkeypatch.setattr(api.world_paths, "effective_config", lambda: svc.config)
    queue(svc, "create", "shop", name="商店", kind="company", leader_id=1, initial_balance_cents=5000)
    svc.process_day(1)
    errors = []

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "society.test":
            return route.abort()
        if url.path.startswith("/api/organizations"):
            if req.method == "POST":
                payload, status = api.handle_post(url.path, req.post_data_json)
            else:
                payload, status = api.handle_get(url.path, parse_qs(url.query))
            return route.fulfill(json=payload, status=status)
        if url.path == "/api/worlds":
            return route.fulfill(json={"mode": "single"})
        if url.path.startswith("/api/"):
            return route.fulfill(json={})
        path = ROOT / url.path.lstrip("/")
        return route.fulfill(path=path) if path.is_file() else route.fulfill(status=404)

    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except pw.Error as exc:
            svc.close()
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
            page.set_default_timeout(5000)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.route("**/*", serve)
            page.goto("http://society.test/site/dashboard/organizations.html")
            find = page.locator

            def submit(selector, day):
                with page.expect_response(
                    lambda r: r.request.method == "POST" and r.url.endswith("/commands")
                ) as reply:
                    find(selector + ' button[type="submit"]').click()
                assert reply.value.status == 202
                pw.expect(find(selector + ' button[type="submit"]')).to_be_enabled()
                if svc.store.get_meta("last_processed_day") != day:
                    svc.finish_day(day)
                svc.process_day(day + 1)
                find("#orgRefresh").click()
                pw.expect(find("#orgRefresh")).to_be_enabled()

            find("#orgFoundPanel summary").click()
            for key, value in {
                "agent_id": "1",
                "name": "河畔互助会",
                "goal": "照护",
                "organization_id": "riverside",
            }.items():
                find(f"#orgFoundForm [name={key}]").fill(value)
            submit("#orgFoundForm", 1)
            pw.expect(find("#orgCharters")).to_contain_text("1 / 2")
            find("#orgCharterId").select_option("riverside")
            find("#orgCharterForm [name=agent_id]").fill("2")
            find("#orgCharterForm [name=choice]").select_option("join")
            submit("#orgCharterForm", 2)
            pw.expect(find("#orgCharters")).to_contain_text("已成立")
            find("[data-org-id=riverside]").click()
            find("#orgCommandType").select_option("respond")
            find("#orgCommandInputs [name=agent_id]").fill("2")
            find("#orgCommandInputs [name=choice]").select_option("leave")
            submit("#orgCommandForm", 3)
            pw.expect(find("#orgDetail")).to_contain_text("主动退出 1")
            assert svc.store.get("members", "riverside:2")["left_day"] == 4
            find("#orgCommandType").select_option("offer")
            find("#orgOperation").select_option("recruit")
            find("#orgCommandInputs [name=agent_id]").fill("1")
            find("#orgCommandInputs [name=invitee_id]").fill("3")
            submit("#orgCommandForm", 4)
            pw.expect(find("#orgDetail")).to_contain_text("待签署")
            find("#orgCommandType").select_option("sign")
            find("#orgCommandInputs [name=agent_id]").fill("3")
            find("#orgCommandInputs [name=agreement]").select_option(index=1)
            find("#orgCommandInputs [name=choice]").select_option("accept")
            submit("#orgCommandForm", 5)
            pw.expect(find("#orgDetail")).to_contain_text("邀请加入 · 已执行")
            assert svc.store.get("members", "riverside:3")["joined_day"] == 6
            find("[data-org-id=shop]").click()
            find("#orgCommandType").select_option("produce")
            find("#orgCommandInputs [name=agent_id]").fill("1")
            submit("#orgCommandForm", 6)
            pw.expect(find("#orgDetail")).to_contain_text("库存 1 件")
            find("#orgCommandType").select_option("buy")
            find("#orgCommandInputs [name=agent_id]").fill("3")
            submit("#orgCommandForm", 7)
            pw.expect(find("#orgDetail")).to_contain_text("库存 0 件")
            svc.finish_day(8)
            find("#orgRefresh").click()
            pw.expect(find("#orgDetail")).to_contain_text("¥0.50")
            assert svc.store.detail("shop")["business_daily"][-1]["profit_cents"] == 50
            find("#orgCommandType").select_option("stand")
            find("#orgCommandInputs [name=agent_id]").fill("1")
            find("#orgCommandInputs [name=rule]").select_option("skill_first")
            submit("#orgCommandForm", 8)
            pw.expect(find("#orgDetail")).to_contain_text("竞选人 #1")
            assert svc.store.detail("shop")["terms"][0]["candidates"][0]["rule"] == "skill_first"
            find("#orgCommandType").select_option("practice")
            find("#orgCommandInputs [name=agent_id]").fill("1")
            find("#orgCommandInputs [name=choice]").select_option("tidy")
            submit("#orgCommandForm", 9)
            assert svc.store.detail("shop")["norms_daily"][-1]["tidy"] == 1
            # Bring a community issue through signatures, votes and execution.
            find("[data-org-id=riverside]").click()
            pw.expect(find("#orgDetail")).to_contain_text("河畔互助会")
            old_rule = svc.store.detail("riverside")["rule"]

            def act(verb, day, who=None, **fields):
                find("#orgCommandType").select_option(verb)
                if who is not None:
                    fields["agent_id"] = str(who)
                for key, value in fields.items():
                    control = find(f"#orgCommandInputs [name={key}]")
                    if control.evaluate("node => node.tagName") == "SELECT":
                        control.select_option(value)
                    else:
                        control.fill(value)
                submit("#orgCommandForm", day)

            act("raise_issue", 10, 3, reason="调整分配顺序")
            pw.expect(find("#orgDetail")).to_contain_text("调整分配顺序")
            act("endorse", 11, 1)
            issue = svc.store.detail("riverside")["issues"][0]
            assert issue["signers"] == [3, 1]
            assert issue["status"] == "submitted"
            pid = issue["proposal_id"]
            act("cast_vote", 12, 1, proposal_id=pid, choice="yes")
            assert svc.store.detail("riverside")["rule"] == old_rule
            assert svc.store.get("proposals", f"riverside:{pid}")["status"] == "approved"
            act("city_policy", 13, origin="west", capacity="5", company_cents="0", resident_cents="100")
            assert svc.store.get("proposals", f"riverside:{pid}")["status"] == "executed"
            assert svc.store.detail("riverside")["rule"] == issue["rule"] != old_rule
            assert svc.store.get("cities", "west")["resident_cents"] == 100
            act("relocate", 14, 3, origin="east", destination="west")
            assert svc.store.get("residences", 3)["city"] == "west"
            assert svc.store.rows("moves")[0]["receipt"]["paid_cents"] == 100
            svc.finish_day(15)
            assert not errors
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally:
            browser.close()
            svc.close()


def test_settings_switches_reach_run_and_dashboard(tmp_path, monkeypatch):
    """Save through the real settings API without writing machine-local overrides."""
    from gaworld.apps import settings_api
    from gaworld.organizations.validation import validate_config
    from tests.test_dashboard_settings import _TempRepo

    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(api.world_paths, "memory_base_dir", lambda: str(tmp_path / "memory"))
    saved = []

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "society.test":
            return route.abort()
        if url.path == "/api/settings/overview":
            return route.fulfill(json=settings_api.overview())
        if url.path == "/api/settings/save":
            payload, status = settings_api.handle_post(url.path, req.post_data_json)
            saved.append(payload.get("applied"))
            return route.fulfill(json=payload, status=status)
        if url.path.startswith("/api/"):
            return route.fulfill(json={"mode": "single"})
        path = ROOT / url.path.lstrip("/")
        return route.fulfill(path=path) if path.is_file() else route.fulfill(status=404)

    with _TempRepo(), pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except pw.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(6000)
            page.route("**/*", serve)
            page.goto("http://society.test/site/dashboard/settings.html")
            page.locator("#setSectionSelect").select_option("organizations")
            groups = [
                "organizations",
                "organizations.governance",
                "organizations.elections",
                "organizations.spillover",
            ]
            assert api.handle_get("/api/organizations")[0]["institution_commands"] == {}
            for group in groups:
                control = page.locator(f'[data-path="{group}.enabled"]')
                pw.expect(control).not_to_be_checked()
                details = page.locator(f'details[data-group="{group}"]')
                if details.count() and not details.evaluate("node => node.open"):
                    details.locator(":scope > summary").click()
                control.locator("..").click()
                pw.expect(control).to_be_checked()
            with page.expect_response("http://society.test/api/settings/save"):
                page.locator("#setSave").click()
            assert saved == [sorted(f"{key}.enabled" for key in groups)]
            config = api.world_paths.effective_config()
            # The shipped relay is on. Do not silently disable it as a side effect.
            if config["distributed"]["enabled"]:
                with pytest.raises(ValueError, match="distributed"):
                    validate_config(config)
                assert "分布式中继" in api.handle_get("/api/organizations")[0]["launch_issue"]
                relay = page.locator('[data-path="distributed.enabled"]')
                pw.expect(relay).to_be_checked()
                relay.locator("..").click()
                with page.expect_response("http://society.test/api/settings/save"):
                    page.locator("#setSave").click()
                assert saved[-1] == ["distributed.enabled"]
                config = api.world_paths.effective_config()
            assert not config["distributed"]["enabled"]
            assert not api.handle_get("/api/organizations")[0]["launch_issue"]
            validate_config(config)
            org = config["organizations"]
            assert org["enabled"] and org["spillover"]["enabled"]
            assert org["governance"]["enabled"] and org["elections"]["enabled"]
            assert not org["business"]["enabled"]
            commands = api.handle_get("/api/organizations")[0]["institution_commands"]
            assert set(commands) == {"stand", "elect", "recall", "confidence"}
        finally:
            browser.close()
