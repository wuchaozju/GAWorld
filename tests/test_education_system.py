from __future__ import annotations

import copy
from pathlib import Path

import pytest

from gaworld.education.engine import Education
from gaworld.education.reporting import report


def scenario():
    return {
        "enabled": True,
        "terms": [["09-01", "09-03"], ["09-04", "09-06"]],
        "programs": {
            "nursing": {
                "school": "大学",
                "stage": "本科",
                "terms": 1,
                "capacity": 2,
                "courses": [{"id": "theory", "credits": 4, "slot": "am"}],
                "practice": {"provider": "医院", "capacity": 1},
                "tuition_cents": 10000,
            },
            "accounts": {"school": "大学", "stage": "本科", "terms": 1, "capacity": 1},
        },
        "students": {"1": {"choices": ["nursing"]}, "2": {"choices": ["nursing"]}},
    }


def roster():
    return [{"id": i, "education": "高中/中专", "student_status": "非在读"} for i in (1, 2)]


def test_nursing_capacity_resume_and_one_bill(tmp_path):
    cfg = scenario()
    db = tmp_path / "records" / "education.sqlite"
    engine = Education(db, cfg, seed=12, start_date="2025-09-01")
    engine.register(roster())
    engine.advance(1, 3)
    first = report(db)
    assert sorted(r["status"] for r in first["students"]) == ["active", "graduated"]
    waiting = next(r for r in first["students"] if r["status"] == "active")
    assert waiting["missing"] == ["practice"]
    assert len(first["bills"]) == 2
    before = report(db, resident_id=waiting["id"])
    recovered = Education(db, cfg, seed=12, start_date="2025-09-01")
    recovered.advance(1, 3)
    assert report(db, resident_id=waiting["id"]) == before
    recovered.advance(4, 6)
    assert all(r["status"] == "graduated" for r in report(db)["students"])
    wide = copy.deepcopy(cfg)
    wide["programs"]["nursing"]["practice"]["capacity"] = 2
    other = Education(tmp_path / "other.sqlite", wide, seed=12, start_date="2025-09-01")
    other.register(roster())
    for day in range(1, 4):
        other.advance(day, day)
    assert all(r["status"] == "graduated" for r in report(other.path)["students"])


def test_legacy_evidence_and_daily_vs_chunked(tmp_path):
    cfg = scenario()
    results = []
    people = [*roster(), {"id": 3, "student_status": "大学生"}, {"id": 4, "age": 20}]
    for mode in ("daily", "coarse"):
        sim = Education(tmp_path / mode, cfg, seed=8, start_date="2025-09-01")
        sim.register(list(reversed(people)) if mode == "daily" else people)
        if mode == "coarse":
            sim.advance(1, 6)
        else:
            for day in range(1, 7):
                sim.advance(day, day)
        results.append(report(sim.path))
    assert results[0] == results[1]
    rows = {r["id"]: r for r in results[0]["students"]}
    assert (rows[3]["student_status"], rows[3]["program"]) == ("大学生", None)
    assert rows[4]["student_status"] == "未知"


def test_transfer_and_pause_atomic(tmp_path):
    sim = Education(tmp_path / "e", scenario(), seed=1, start_date="2025-09-01")
    sim.register(roster())
    sim.advance(1, 1)
    sim.change(1, "transfer", target="accounts")
    with pytest.raises(ValueError):
        sim.change(2, "transfer", target="accounts")
    sim.change(2, "pause")
    sim.change(2, "resume")
    assert report(sim.path, resident_id=2)["students"][0]["program"] == "nursing"


def test_off_and_empty_read(tmp_path):
    from types import SimpleNamespace

    from gaworld.education.plugin import EducationPlugin

    EducationPlugin().setup(SimpleNamespace(config={"records": {"output_dir": str(tmp_path)}}))
    assert report(Path(tmp_path) / "education.sqlite")["students"] == []
    assert list(tmp_path.iterdir()) == []


def test_fee_grant_and_lost_ack(tmp_path):
    import json

    from gaworld.economy.finance import _get_cfg, _init_agent_economy
    from gaworld.education import store
    from gaworld.education.finance import settle

    cfg = scenario()
    cfg.update(aid_source="firms", aid_budget_cents=4000)
    cfg["programs"]["nursing"].update(aid_cents=4000, overlap_cents=3000)
    people = roster()[:1]
    hook = {
        "config": {"stateful": True, "memory_dir": str(tmp_path / "memory"), "economy": {"enabled": True}},
        "extension_state": {
            "economy_module": {"enabled": True, "sectors": {"government": 1000, "firms": 500}}
        },
        "day": 1,
        "agents": people,
    }
    _init_agent_economy(people[0], _get_cfg(hook), hook)
    people[0]["economy"]["accounts"]["checking"] = 1000
    sim = Education(tmp_path / "e", cfg, seed=1, start_date="2025-09-01")
    sim.register(people)
    sim.advance(1, 1)
    settle(sim.path, cfg, hook, people)
    bill = report(sim.path)["bills"][0]
    assert (bill["paid_cents"], bill["aid_paid_cents"], bill["unpaid_cents"]) == (10000, 4000, 0)
    assert people[0]["economy"]["accounts"]["checking"] == 940
    with store.connection(sim.path) as db:
        bill["status"] = "pending"
        db.execute("UPDATE bills SET data=?", (json.dumps(bill),))
    fresh = roster()[:1]
    _init_agent_economy(fresh[0], _get_cfg(hook), hook)
    settle(sim.path, cfg, hook, fresh)
    assert fresh[0]["economy"]["accounts"]["checking"] == 940
    assert report(sim.path)["bills"][0]["status"] == "settled"


def test_dashboard_world_read_and_filter(tmp_path, monkeypatch):
    from gaworld.apps import education_api, routes

    cfg = scenario()
    sim = Education(tmp_path / "education.sqlite", cfg, seed=8, start_date="2025-09-01")
    sim.register(roster())
    sim.advance(1, 3)
    monkeypatch.setattr(education_api.world_paths, "records_dir", lambda: str(tmp_path))
    body, status = routes.dispatch_get("/api/education/resident", {"id": ["2"]})
    assert status == 200 and body["student"]["id"] == 2
    assert all(e["day"] in (1, 3) for e in body["events"])
    schools, status = routes.dispatch_get("/api/education/schools", {})
    assert status == 200 and len(schools["programs"]) == 2 and "students" not in schools
    monkeypatch.setattr(education_api.world_paths, "records_dir", lambda: str(tmp_path / "other"))
    assert routes.dispatch_get("/api/education/resident", {"id": ["2"]})[1] == 404


def test_real_tick_and_fast_forward(monkeypatch):
    from gaworld.apps import education_api
    from gaworld.apps.routes import dispatch_get
    from gaworld.settings import CONFIG
    from tests.test_period_contract import TestHookParity

    cfg = scenario()
    cfg["students"] = {"4": {"choices": ["accounts"]}}
    cfg["terms"] = [["09-01", "09-01"]]
    monkeypatch.setitem(CONFIG, "education", cfg)
    monkeypatch.setitem(CONFIG, "calendar", {"start_date": "2025-09-01"})
    for fast in (False, True):
        run = TestHookParity()
        try:
            run.setUp()
            run._run(fast_forward=fast)
            monkeypatch.setattr(
                education_api.world_paths, "records_dir", lambda: str(Path.cwd() / "output/records")
            )
            body, status = dispatch_get("/api/education/resident", {"id": ["4"]})
            assert status == 200 and body["student"]["history"][0]["program"] == "accounts"
        finally:
            run.doCleanups()


def test_decline_fills_waitlist_with_original_priority(tmp_path):
    cfg = scenario()
    cfg["programs"]["nursing"]["capacity"] = 1
    cfg["students"]["1"]["priority"] = {"nursing": 10}
    cfg["students"]["1"]["manual_report"] = True
    sim = Education(tmp_path / "e", cfg, seed=1, start_date="2025-09-01")
    sim.register(roster())
    sim.advance(1, 1)
    assert report(sim.path, resident_id=1)["students"][0]["status"] == "offered"
    sim.change(1, "decline")
    assert report(sim.path, resident_id=2)["students"][0]["program"] == "nursing"
    assert len(sim.change(2, "report")["admissions"]) == 1
    assert report(sim.path)["students"][0]["program"] is None


def test_degree_progression_and_live_routine(tmp_path):
    from gaworld.education.routines import apply_school_schedule

    cfg = scenario()
    cfg["programs"]["middle"] = {"school": "中学", "stage": "初中", "terms": 1, "capacity": 1}
    cfg["programs"]["phd"] = {"school": "大学", "stage": "博士", "terms": 1, "capacity": 1}
    cfg["students"]["1"] = {"choices": ["middle"], "next_choices": ["phd"], "continue": True}
    sim = Education(tmp_path / "e", cfg, seed=1, start_date="2025-09-01")
    sim.register(roster())
    sim.advance(1, 4)
    assert report(sim.path, resident_id=1)["students"][0]["program"] is None
    row = {
        "status": "active",
        "term": 1,
        "absences": [],
        "plan": cfg["programs"]["nursing"],
        "schedule": ["theory"],
        "partner": None,
    }
    out = apply_school_schedule([("09:00", "散步"), ("12:00", "吃饭")], row, 1)
    assert "theory" in dict(out)["09:00"] and dict(out)["12:00"] == "吃饭"


def test_mentor_load_review_and_cohort(tmp_path):
    cfg = scenario()
    cfg["programs"]["phd"] = {
        "school": "大学",
        "stage": "博士",
        "capacity": 2,
        "terms": 1,
        "mentors": {"林老师": 1},
        "milestones": ["答辩"],
        "entry_degrees": ["硕士及以上"],
    }
    cfg["students"] = {str(i): {"choices": ["phd"], "continue": False} for i in (1, 2)}
    people = [{"id": i, "education": "硕士及以上"} for i in (1, 2)]
    sim = Education(tmp_path / "e", cfg, seed=1, start_date="2025-09-01")
    sim.register(people)
    sim.advance(1, 3)
    rows = report(sim.path)["students"]
    student = next(r for r in rows if r["program"] == "phd")
    assert student["missing"] == ["答辩"]
    sim.change(student["id"], "mentor", target="")
    with pytest.raises(ValueError):
        sim.change(student["id"], "review", target="答辩")
    sim.change(student["id"], "mentor", target="林老师")
    sim.change(student["id"], "review", target="答辩")
    sim.advance(4, 6)
    assert report(sim.path, resident_id=student["id"])["students"][0]["history"][0]["stage"] == "博士"
    program = next(p for p in report(sim.path, cohort=999)["programs"] if p["id"] == "phd")
    assert program["applied"] == program["reported"] == 0


def test_world_checkpoint_restore_and_policy_comparison(tmp_path):
    from gaworld.education import store
    from gaworld.education.reporting import compare_worlds

    cfg = scenario()
    a = Education(tmp_path / "a/records/education.sqlite", cfg, seed=1, start_date="2025-09-01")
    a.register(roster())
    a.advance(1, 1)
    snapshot = store.snapshot(a.path)
    a.advance(2, 3)
    b = Education(tmp_path / "b/records/education.sqlite", cfg, seed=1, start_date="2025-09-01")
    store.restore(b.path, snapshot)
    assert not any(r["history"] for r in report(b.path)["students"])
    b.advance(2, 3)
    summary = {
        "baseline_id": "a",
        "worlds": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
        "summary": [],
    }
    compare_worlds(summary, {k: tmp_path / k for k in ("a", "b")})
    assert summary["education_cohorts"][1]["graduated_delta"] == 0


def test_six_month_followup_denominator(tmp_path):
    cfg = scenario()
    cfg["students"] = {str(i): {"choices": ["accounts"], "continue": False} for i in (1, 2, 3)}
    cfg["programs"]["accounts"]["capacity"] = 3
    sim = Education(tmp_path / "e", cfg, seed=1, start_date="2025-09-01")
    people = [{"id": i} for i in (1, 2, 3)]
    sim.register(people)
    sim.advance(1, 3)
    sim.change(3, "outcome", target="employed")
    from datetime import date

    cutoff = (date(2026, 3, 3) - date(2025, 9, 1)).days + 1
    sim.advance(4, cutoff)
    sim.change(1, "outcome", target="employed")
    sim.change(2, "outcome", target="unemployed")
    counts = report(sim.path)["cohorts"][0]
    assert (counts["enrolled"], counts["mature"], counts["employed"], counts["unknown"]) == (3, 3, 1, 1)


def test_cohort_progresses_from_middle_through_vocational_to_degree(tmp_path):
    cfg = scenario()
    cfg["terms"] = [["09-01", "09-02"], ["09-03", "09-04"], ["09-05", "09-08"]]
    cfg["programs"].update(
        middle={"school": "初中", "stage": "初中", "terms": 1, "capacity": 2},
        vocational={"school": "职校", "stage": "中职", "terms": 1, "capacity": 1},
        high={"school": "高中", "stage": "普高", "terms": 1, "capacity": 1},
    )
    cfg["students"] = {
        "1": {"choices": ["middle"], "next_choices": ["high", "nursing"]},
        "2": {"choices": ["middle"], "next_choices": ["vocational", "accounts"]},
    }
    sim = Education(tmp_path / "education.sqlite", cfg, seed=42, start_date="2025-09-01")
    sim.register([{"id": 1}, {"id": 2}])
    sim.advance(1, 8)
    assert [[a["stage"] for a in r["history"]] for r in report(sim.path)["students"]] == [
        ["初中", "普高", "本科"],
        ["初中", "中职", "本科"],
    ]


def test_organization_checkpoint_does_not_repeat_school_cash(tmp_path):
    from gaworld.economy.finance import _get_cfg, _init_agent_economy
    from gaworld.economy.organization_accounts import (
        checkpoint_organization_economy,
        restore_organization_economy,
    )
    from gaworld.education.finance import settle

    cfg = scenario()
    cfg.update(aid_source="government", aid_budget_cents=4000)
    cfg["programs"]["nursing"]["aid_cents"] = 4000
    people = roster()[:1]
    sectors = {"government": 1000, "firms": 1000, "bank": 1000}
    hook = {
        "config": {
            "stateful": True,
            "memory_dir": str(tmp_path / "memory"),
            "economy": {"enabled": True},
            "public_sector": {"enabled": True},
            "organizations": {"enabled": True},
            "education": cfg,
        },
        "extension_state": {"economy_module": {"enabled": True, "sectors": sectors}},
        "agents": people,
        "day": 1,
    }
    _init_agent_economy(people[0], _get_cfg(hook), hook)
    people[0]["economy"]["accounts"]["checking"] = 1000
    sim = Education(tmp_path / "e", cfg, seed=1, start_date="2025-09-01")
    sim.register(people)
    sim.advance(1, 1)
    settle(sim.path, cfg, hook, people)
    checkpoint_organization_economy(hook, 1)
    expected = dict(sectors)
    hook["extension_state"]["economy_module"] = {"enabled": True, "sectors": {}}
    assert restore_organization_economy(hook, 1)
    settle(sim.path, cfg, hook, people)
    assert hook["extension_state"]["economy_module"]["sectors"] == expected


def test_electives_and_support_capacity(tmp_path):
    cfg = scenario()
    p = cfg["programs"]["accounts"]
    p.update(
        capacity=2,
        support_capacity=1,
        min_credits=3,
        courses=[
            {"id": "required", "credits": 2},
            {"id": "art", "slot": "pm", "credits": 1, "elective": True},
            {"id": "sport", "slot": "pm", "credits": 1, "elective": True},
        ],
    )
    cfg["students"] = {
        str(i): {"choices": ["accounts"], "electives": ["sport"], "support": True} for i in (1, 2)
    }
    sim = Education(tmp_path / "e", cfg, seed=1, start_date="2025-09-01")
    sim.register(roster())
    sim.advance(1, 1)
    rows = report(sim.path)["students"]
    assert sum(r["support"] for r in rows) == 1
    assert all(r["schedule"] == ["required", "sport"] for r in rows)
    sim.advance(2, 3)
    assert all(r["status"] == "graduated" for r in report(sim.path)["students"])


def test_childcare_conflict_reduces_course_attendance(tmp_path):
    from datetime import date

    from gaworld.education.routines import put_on_calendar

    cfg = scenario()
    cfg["students"]["1"] = {"choices": ["nursing"]}
    sim = Education(tmp_path / "e", cfg, seed=1, start_date="2025-09-01")
    agents = roster()[:1]
    sim.register(agents)
    sim.advance(1, 1)
    row = report(sim.path, resident_id=1)["students"][0]
    schedule = {1: [("08:00", "兼职值班"), ("12:00", "午饭")]}
    conflicts = put_on_calendar({"schedule_map": schedule, "agents": agents}, {1: row}, date(2025, 9, 1), 1)
    assert conflicts == {1: ["theory"]}
    sim.record_conflicts(1, conflicts)
    sim.advance(2, 3)
    assert "theory" in report(sim.path, resident_id=1)["students"][0]["missing"]


def test_inactive_resident_keeps_place_without_earning_credits(tmp_path):
    cfg = scenario()
    sim = Education(tmp_path / "e", cfg, seed=8, start_date="2025-09-01")
    sim.register(roster())
    sim.advance(1, 1)
    sim.register(roster()[:1])
    sim.advance(2, 3)
    absent = report(sim.path, resident_id=2)["students"][0]
    assert absent["program"] == "nursing" and not absent["credits"] and not absent["history"]


def test_last_transfer_seat_under_concurrency(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    sim = Education(tmp_path / "e", scenario(), seed=9, start_date="2025-09-01")
    sim.register(roster())
    sim.advance(1, 1)

    def move(i):
        try:
            sim.change(i, "transfer", target="accounts")
        except ValueError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sum(workers.map(move, (1, 2))) == 1
    assert sorted(r["program"] for r in report(sim.path)["students"]) == ["accounts", "nursing"]


def test_education_world_read_and_write_permissions():
    from gaworld.accounts import policy

    assert policy.required("GET", "/api/education/resident") == "member"
    assert policy.required("POST", "/api/interventions/education.change") == "world"
    assert not policy.allows(None, "member")


def test_university_preview_only_exposes_configured_programs(tmp_path, monkeypatch):
    from gaworld.apps import routes, world_paths

    cfg = scenario()
    cfg["enabled"] = False
    cfg["programs"]["primary"] = {"school": "小学", "stage": "小学", "terms": 12, "capacity": 15}
    cfg["programs"]["nursing"]["courses"][0]["teacher_id"] = 77
    monkeypatch.setattr(world_paths, "effective_config", lambda: {"education": cfg})
    monkeypatch.setattr(world_paths, "records_dir", lambda: str(tmp_path / "records"))
    path = "/api/education/schools"
    view = {"view": ["university"]}
    assert routes.dispatch_get(path, {})[0]["programs"] == []
    body, status = routes.dispatch_get(path, view)
    assert status == 200 and body["preview"] and not body["enabled"]
    assert "roster" not in body and "students" not in body and "catalog" not in body
    assert {p["id"] for p in body["programs"]} == {"accounts", "nursing"}
    program = next(p for p in body["programs"] if p["id"] == "nursing")
    assert program["terms"] == 1 and program["tuition_cents"] == 10000
    assert program["practice"] == {"provider": "医院", "capacity": 1, "requires_signoff": False}
    assert program["courses"][0]["credits"] == 4 and "teacher_id" not in program["courses"][0]
    assert program["available"] is None and program["enrolled"] is None
    assert routes.dispatch_get(path, {**view, "program": ["nursing"]})[0]["roster"] == []
    assert routes.dispatch_get(path, {**view, "program": ["primary"]})[1] == 404
    assert routes.dispatch_get(path, {"program": ["nursing"]})[1] == 400
    assert not (tmp_path / "records").exists()


def test_registrar_uses_actual_requirements_for_resident_choices(tmp_path, monkeypatch):
    from gaworld.apps import education_api, world_paths

    cfg = scenario()
    cfg["programs"]["accounts"]["districts"] = ["新区"]
    cfg["programs"]["nursing"]["entry_degrees"] = ["高中/中专"]
    engine = Education(tmp_path / "education.sqlite", cfg, seed=1, start_date="2025-09-01")
    engine.register(roster())
    monkeypatch.setattr(world_paths, "records_dir", lambda: str(tmp_path))
    data, _ = education_api.handle_get("/api/education/resident", {"id": ["1"]})
    assert data["eligible_programs"] == ["nursing"]
    with pytest.raises(ValueError, match="ineligible"):
        engine.change(1, "apply", target="accounts")
    engine.change(1, "apply", target="nursing")
    engine.advance(1, 1)
    data, _ = education_api.handle_get("/api/education/resident", {"id": ["1"]})
    assert data["student"]["program"] == "nursing"
    assert data["eligible_programs"] == []


def test_university_live_caps_roster_and_cohort_filter(tmp_path, monkeypatch):
    from gaworld.apps import routes, world_paths

    cfg = scenario()
    cfg["programs"]["nursing"].update(capacity=4, mentors={"陈老师": 2}, milestones=["报告"])
    cfg["students"]["1"].update(priority={"nursing": 10}, manual_report=True)
    cfg["students"]["2"].update(priority={"nursing": 5})
    cfg["students"]["3"] = {"choices": ["nursing"]}
    cfg["students"]["4"] = {"choices": ["accounts"]}
    sim = Education(tmp_path / "education.sqlite", cfg, seed=8, start_date="2025-09-01")
    sim.register([{"id": i, "name": f"同学{i}"} for i in range(1, 5)])
    sim.advance(1, 1)
    sim.change(2, "pause")
    # Editing the next run's configuration must not rewrite historical capacity.
    monkeypatch.setattr(world_paths, "effective_config", lambda: {"education": scenario()})
    monkeypatch.setattr(world_paths, "records_dir", lambda: str(tmp_path))
    path = "/api/education/schools"
    view = {"view": ["university"], "program": ["nursing"]}
    body, status = routes.dispatch_get(path, view)
    assert status == 200 and not body["preview"] and body["enabled"]
    assert [c["program"] for c in body["cohorts"]] == ["nursing"]
    (p,) = body["programs"]
    assert (p["capacity"], p["enrolled"], p["paused"], p["offered"], p["available"]) == (4, 1, 1, 1, 0)
    assert (p["applied"], p["waiting"], p["reported"]) == (3, 1, 1)
    assert [r["status"] for r in body["roster"]] == ["offered", "paused", "waitlisted"]
    assert body["roster"][2]["position"] == 1
    assert all(
        not {"plan", "district", "payer", "applications", "history"} & r.keys() for r in body["roster"]
    )
    other, _ = routes.dispatch_get(path, {**view, "cohort": ["2"]})
    assert not other["roster"] and not other["cohorts"]
    assert other["programs"][0]["enrolled"] == 0 and other["programs"][0]["available"] == 0
    sim.change(1, "decline")
    sim.change(2, "resume")
    updated, _ = routes.dispatch_get(path, view)
    assert [(r["id"], r["status"]) for r in updated["roster"]] == [(2, "active"), (3, "active")]
    assert updated["programs"][0]["barriers"] == {"practice_full": 1}
    assert updated["programs"][0]["waiting"] == updated["programs"][0]["offered"] == 0


@pytest.mark.parametrize("span", [1, 30])
def test_university_queue_applies_at_opening_then_updates_roster(tmp_path, monkeypatch, span):
    from gaworld.apps import routes, world_paths
    from gaworld.education.plugin import EducationPlugin
    from gaworld.kernel import build_kernel, remote
    from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start

    cfg = {
        "kernel": {"interventions_path": str(tmp_path / "queue.json")},
        "records": {"output_dir": str(tmp_path)},
        "calendar": {"start_date": "2025-09-01"},
        "education": dict(scenario(), terms=[["09-01", "12-31"]], students={}),
    }
    monkeypatch.setattr(world_paths, "effective_config", lambda: cfg)
    monkeypatch.setattr(world_paths, "records_dir", lambda: str(tmp_path))
    ctx = build_kernel(cfg, load_entry_points=False)
    ctx.set_agents(roster()[:1])
    EducationPlugin().setup(ctx)
    ctx.bus.emit("on_simulation_start", agents=ctx.agents, day=1)
    remote.publish(ctx)
    path = "/api/interventions/education.change"
    query = {"view": ["university"], "program": ["nursing"]}
    for step, action in enumerate(("apply", "pause")):
        item, status = routes.dispatch_post(path, {"resident_id": 1, "action": action, "target": "nursing"})
        assert status == 202 and item["status"] == "pending"
        end = (step + 1) * span
        boundary = (
            DayBoundary.intra_day(end)
            if span == 1
            else DayBoundary.coarse_chunk(chunk_end=end, chunk_days=span, period_end=True)
        )
        ctx.clock.start_day(end)
        assert remote.drain(ctx) == 1
        seen, _ = routes.dispatch_get("/api/interventions/" + item["id"], {})
        assert seen["status"] == "applied" and seen["result"]["day"] == boundary.start_day
        emit_day_start(ctx.bus, boundary.opening(), agents=ctx.agents)
        emit_day_end(ctx.bus, boundary, agents=ctx.agents)
        body, _ = routes.dispatch_get("/api/education/schools", query)
        assert body["roster"][0]["status"] == ("active" if step == 0 else "paused")
    remote.close(ctx)
    assert routes.dispatch_post(path, {"resident_id": 1, "action": "resume"})[1] == 409
