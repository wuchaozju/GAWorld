"""Community norms require a public, witnessed source and a local recipient."""

import json

import pytest

from gaworld.human_behavior.config import resolve
from gaworld.human_behavior.contracts import HBEError
from gaworld.human_behavior.history import audit_history
from gaworld.human_behavior.runtime import run
from gaworld.human_behavior.storage import Store


def test_scoped_norms_need_social_and_remain_optional():
    with pytest.raises(HBEError, match="requires social"):
        resolve({"norms": {"enabled": True}})
    assert not resolve()["norms"]["enabled"]


def test_public_meeting_outcomes_reach_only_its_neighborhood(tmp_path):
    folder = tmp_path / "city"
    manifest = run(
        folder,
        agents=8,
        days=3,
        seed=21,
        config={"social": {"enabled": True}, "norms": {"enabled": True}, "learning": {"enabled": True}},
    )
    assert manifest["status"] == "completed"
    report = json.loads((folder / "p3.json").read_text())["institutions"]
    assert report["public_meetings_witnessed"] and report["notices_delivered"]
    with Store(folder / "state.sqlite") as store:
        from gaworld.human_behavior.institutions import view

        events = list(store.events())
        notices = [e for e in events if e["event_type"] == "NormNoticeDelivered"]
        private = {
            m["interaction_id"]
            for m in store.snapshot("interaction:").values()
            if m["actual_s"] and not store.contains("meta:forum:" + m["interaction_id"])
        }
        assert private
        norm_events = {e["event_id"]: e for e in events}
        assert report["notices_delivered"] == len(notices)
        assert not audit_history(events)
        for e in notices:
            p = e["payload"]
            forum = store.get("meta:forum:" + p["source"])
            source = norm_events[forum["source_event"]]
            assert p["source"] not in private
            assert source["sim_time_s"] < e["sim_time_s"]
            assert p["recipient"] in forum["audience"]
            assert view(store, p["recipient"])["institution"] == forum["institution"]
            if p["recipient"] not in forum["witnesses"]:
                assert p["standing_delta"] == 0
        notice = notices[0]
        through_first = events[: notice["commit_index"]]
        wrong_issuer = notice | {"payload": notice["payload"] | {"institution": "another-council"}}
        assert "NORM_SCOPE" in {e["code"] for e in audit_history([*through_first[:-1], wrong_issuer])}
        source_id = notice["payload"]["source"]
        outsider = next(
            v["actor"]
            for v in store.snapshot("meta:norm:").values()
            if v["institution"] != store.get("meta:forum:" + source_id)["institution"]
        )
        previous = store.get("meta:norm:" + outsider)
        store.commit(
            "tamper-delivery",
            "NormNoticeDelivered",
            store.get("meta:time")["sim_time_s"],
            {"meta:norm:" + outsider: previous | {"heard": previous["heard"] + 1}},
            payload=notice["payload"] | {"recipient": outsider},
        )
        assert "NORM_SCOPE" in {x["code"] for x in audit_history(store.events())}


def test_identical_group_agendas_can_be_compared_with_council_off_and_on(tmp_path):
    from gaworld.human_behavior.p3_experiments import experiment

    report = experiment(tmp_path / "ablation", "community_norms", 8, 1, 21)
    assert report["valid"] and report["treatment_field"] == "norms.enabled"
    assert report["arms"]["control"]["notices_delivered"] == 0
    assert report["arms"]["treatment"]["notices_delivered"] > 0
    assert (
        report["arms"]["control"]["participation"]["proposals"]
        == report["arms"]["treatment"]["participation"]["proposals"]
    )


def test_only_witnessed_public_departure_changes_standing_after_delivery(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.execution import WorldExecutor
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.institutions import receive
    from gaworld.human_behavior.p3 import coordinate, install, invite, respond
    from gaworld.kernel import build_kernel

    fixture = build_fixture(6, 1, 21)
    install(fixture, resolve({"social": {"enabled": True}, "norms": {"enabled": True}}))
    with Store.create(tmp_path / "state.sqlite", fixture) as store:
        ctx = build_kernel({"records": {"output_dir": str(tmp_path / "records")}}, load_entry_points=False)
        ex = WorldExecutor(ctx, store)

        def clock(t):
            ex.clock.advance_seconds(t, epoch="2026-11-16T00:00:00+08:00", timezone="Asia/Shanghai")

        clock(66720)
        for agent in store.snapshot("agent:").values():
            ex.start(
                ActionIntent(
                    "primary-" + agent["agent_id"], agent["agent_id"], "leisure", agent["home_id"], 1500
                )
            )
        subject = "meeting-household0-0"
        sponsor = "a0000"
        invite(ex, {"actor": sponsor, "subject": subject}, ex.p3)
        meeting = store.get("interaction:" + subject)
        for a in meeting["participants"]:
            respond(ex, subject, 1, a, "accept")

        def send(op):
            coordinate(ex, {"op": op, "subject": subject, "revision": 1, "actor": ""})

        send("reserve")
        clock(meeting["start_s"])
        send("begin")
        clock(meeting["start_s"] + 10)
        ex.interrupt("primary-" + sponsor, "private reason")
        forum = store.get("meta:forum:" + subject)
        assert forum["departed"] == sponsor
        assert "private reason" not in json.dumps(forum)
        with pytest.raises(HBEError, match="delivery time"):
            receive(ex, subject, sponsor)
        clock(meeting["start_s"] + 11)
        for a in forum["audience"]:
            result = receive(ex, subject, a)
            assert receive(ex, subject, a) == result
            assert store.get("meta:norm:" + a)["standing"] == (-1 if a == sponsor else 0)
        with pytest.raises(HBEError, match="jurisdiction"):
            receive(ex, subject, "a0005")
        assert not audit_history(store.events())
