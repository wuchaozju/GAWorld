"""Candidate coverage uses an independent fixture oracle and no hidden balances."""

import pytest

from gaworld.human_behavior.contracts import ActionIntent, HBEError
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.observations import candidates
from gaworld.human_behavior.runtime import assemble
from gaworld.human_behavior.storage import Store


def test_observation_candidate_coverage_and_privacy(tmp_path):
    with Store.create(tmp_path / "db", build_fixture(2, 2, 21)) as s:
        ctx, ex = assemble(s, tmp_path)
        obs = ex.observe("a0001")
        assert "queue:external:close" not in str(dict(obs))
        assert "1000000000000" not in str(dict(obs))
        assert obs["visible_event_ids"] == ()
        rows = candidates(obs)
        assert {r["activity_code"] for r in rows} >= {"sleep", "meal", "housework", "care", "wait", "commute"}
        assert {r["route_id"] for r in rows if r["location_id"] == "work"} == {
            "home0-work-main",
            "home0-work-alternative",
        }
        edge = s.get("edge:home0-work-main") | {"open": False}
        s.commit("close", "Closure", 0, {"edge:home0-work-main": edge})
        assert {r["route_id"] for r in candidates(ex.observe("a0001")) if r["location_id"] == "work"} == {
            "home0-work-alternative"
        }
        ctx.recorder.close()


def test_unexpected_validator_error_fails_closed(tmp_path, monkeypatch):
    with Store.create(tmp_path / "db", build_fixture(1, 1, 21)) as s:
        ctx, ex = assemble(s, tmp_path)
        before = s.head()

        def broken(*args, **kwargs):
            raise RuntimeError("unexpected validator bug")

        monkeypatch.setattr(ex, "_prepare_start", broken)
        with pytest.raises(HBEError, match="VALIDATION_ERROR"):
            ex.validate(ActionIntent("a", "a0000", "sleep", "home0", 60))
        assert s.head() == before
        ctx.recorder.close()


def test_invalid_intentions_replan_at_most_twice_then_wait(tmp_path):
    from gaworld.human_behavior.scheduler import EventScheduler

    with Store.create(tmp_path / "db", build_fixture(1, 1, 21, disruption=False)) as s:
        ctx, ex = assemble(s, tmp_path)
        scheduler = EventScheduler(ex, seed=21)

        def bad(obs, seed):
            return ActionIntent("bad", "a0000", "meal", "home0", 60, cost_minor=999)

        for _ in range(5):
            scheduler.step(bad)
        rejected = [e for e in s.events() if e["event_type"] == "ActionRejected"]
        assert [e["payload"]["retry_count"] for e in rejected] == [0, 1, 2]
        assert s.get("action:a0000-0-wait")["activity"] == "wait"
        assert not s.contains("queue:start:a0000")
        ctx.recorder.close()


def test_candidates_exclude_other_households_private_homes(tmp_path):
    state = build_fixture(4, 1, 21, disruption=False)
    state["agent:a0001"]["location_id"] = "work"
    state["location:home0"]["occupants"].remove("a0001")
    state["location:work"]["occupants"].append("a0001")
    with Store.create(tmp_path / "db", state) as s:
        ctx, ex = assemble(s, tmp_path)
        routes = [row for row in candidates(ex.observe("a0001")) if row["activity_code"] == "commute"]
        assert {row["location_id"] for row in routes} == {"home0"}
        ctx.recorder.close()
