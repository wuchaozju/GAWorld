"""Recorded alliances, discretionary votes and a transparent pivotality test."""

import pytest

from tests.test_organization_governance import boot, proposal, propose, queue, seed, vote


def step(svc, day):
    svc.finish_day(day)
    svc.process_day(day + 1)


@pytest.mark.parametrize("follow", [True, False])
def test_minor_bloc_can_be_pivotal_but_does_not_control_votes(tmp_path, follow):
    svc = boot(tmp_path, ids=(1, 2, 3, 4, 5), factions={"enabled": True})
    seed(svc)
    queue(svc, "add_member", agent_id=5)
    queue(svc, "organize", agent_id=1, rule="need_first", choice="yes", command_id="bloc")
    queue(svc, "invite", agent_id=1, faction_id="bloc", invitee_id=2)
    svc.process_day(1)
    assert svc.handle_action(svc.agents[2], "org:align:care:bloc:join", 1, "09:00")
    forged = queue(svc, "align", agent_id=3, faction_id="bloc", choice="join")
    propose(svc)
    step(svc, 1)
    assert svc.store.command(forged["command_id"])["status"] == "rejected"
    assert "建议赞成" in svc.perception(svc.agents[2])
    assert "建议赞成" not in svc.perception(svc.agents[3])
    vote(svc, 1)
    vote(svc, 2, "yes" if follow else "no")
    vote(svc, 3, "no")
    vote(svc, 4, "yes")
    vote(svc, 5, "no")
    step(svc, 2)
    p = proposal(svc)
    assert (p["status"] == "approved") == follow
    bloc = p["factions"][0]
    assert bloc["members"] == [1, 2]
    assert bloc["minority"] and bloc["pivotal"] == follow
    assert bloc["aligned"] == 1 + int(follow)
    assert "faction_id" not in svc.store.get("ballots", "care:p1:4")
    assert svc.store.get("ballots", "care:p1:2")["faction_id"] == "bloc"
    assert svc.handle_action(svc.agents[2], "org:align:care:bloc:leave", 3, "10:00")
    step(svc, 3)
    assert svc.store.get("factions", "bloc")["members"] == [1]
    assert proposal(svc)["factions"] == p["factions"]
    svc.close()
