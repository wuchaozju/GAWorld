"""Only released, completed peer outcomes can seed an ordinary proposal."""

import pytest

from tests.test_organization_governance import boot, queue, seed


def advance(svc, day):
    svc.finish_day(day)
    svc.process_day(day + 1)


@pytest.mark.parametrize("choice", ["copy", "adapt", "decline", "hidden"])
def test_peer_information_through_execution(tmp_path, choice):
    svc = boot(tmp_path, diffusion={"enabled": True, "observe": choice != "hidden"})
    seed(svc)
    queue(
        svc,
        "create",
        "source",
        kind="community",
        name="照护站",
        leader_id=4,
        initial_balance_cents=1500,
        rule="need_first",
        rule_params={"max_award_cents": 600},
    )
    queue(svc, "apply_aid", "source", agent_id=4, amount_cents=800)
    svc.process_day(1)
    queue(svc, "publish_result", "source", agent_id=4, command_id="report")
    advance(svc, 1)
    report = svc.store.get("reports", "report")
    assert report["as_of"] == 1 and report["covered"] == 1 and report["eligible"] == 1
    assert report["aid_paid_cents"] == 600
    assert "agent_id" not in report
    if choice == "hidden":
        assert "report" not in svc.perception(svc.agents[1])
        c = queue(svc, "learn", agent_id=1, report_id="report", choice="copy")
    else:
        assert "report" in svc.perception(svc.agents[1])
        assert svc.handle_action(svc.agents[1], f"org:learn:care:report:{choice}", 2, "10:00")
    advance(svc, 2)
    if choice in ("hidden", "decline"):
        assert not svc.store.rows("proposals")
        if choice == "hidden":
            assert svc.store.command(c["command_id"])["status"] == "rejected"
        else:
            assert svc.store.rows("learning")[0]["choice"] == "decline"
        svc.close()
        return
    p = svc.store.rows("proposals")[0]
    assert p["actor"]["report_id"] == "report"
    assert svc.store.detail("care")["rule"] == "equal_split"
    for n in (1, 2, 3):
        queue(svc, "cast_vote", proposal_id=p["proposal_id"], agent_id=n, choice="yes")
    advance(svc, 3)
    assert svc.store.detail("care")["rule"] == "equal_split"
    advance(svc, 4)
    org = svc.store.detail("care")
    assert org["rule"] == "need_first"
    assert org["rule_params"]["max_award_cents"] == (300 if choice == "adapt" else 600)
    assert org["learning"][0]["status"] == "executed"
    assert org["learning"][0]["execution_rule_version"] == 2
    svc.close()
