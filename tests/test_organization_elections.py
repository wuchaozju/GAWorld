"""Office turnover must change authority and keep verifiable promises."""

import pytest

from tests.test_organization_governance import boot, queue, seed


def advance(svc, day):
    svc.finish_day(day)
    svc.process_day(day + 1)


def setup(tmp_path):
    svc = boot(tmp_path, elections={"enabled": True, "term_days": 3, "voting_days": 1})
    seed(svc, mode="leader")
    svc.process_day(1)
    return svc


def test_term_election_authority_and_promise(tmp_path):
    svc = setup(tmp_path)
    assert svc.handle_action(svc.agents[2], "org:stand:care:1:need_first", 1, "10:00")
    advance(svc, 1)
    assert "困难优先" in svc.perception(svc.agents[3])
    for n in (1, 2, 3):
        assert svc.handle_action(svc.agents[n], "org:elect:care:1:2", 2, "10:00")
    bad = queue(svc, "elect", agent_id=1, term=1, candidate_id=2)
    advance(svc, 2)
    assert svc.store.command(bad["command_id"])["status"] == "rejected"
    org = svc.store.detail("care")
    assert org["leader_id"] == 2 and org["leader_version"] == 2
    assert org["terms"][-1]["promise"] == "need_first"
    assert org["terms"][-1]["promise_status"] == "pending"
    queue(svc, "propose_rule", agent_id=3, proposal_id="a", rule="need_first")
    advance(svc, 3)
    old = queue(svc, "leader_decide", agent_id=1, proposal_id="a", choice="yes")
    queue(svc, "leader_decide", agent_id=2, proposal_id="a", choice="yes")
    advance(svc, 4)
    assert svc.store.command(old["command_id"])["status"] == "rejected"
    advance(svc, 5)
    term = svc.store.get("terms", "care:2")
    assert term["promise_status"] == "fulfilled" and term["fulfilled_version"] == 2
    assert svc.store.detail("care")["terms"][-1]["start"] == 7
    svc.close()


@pytest.mark.parametrize("support", [2, 3])
def test_constructive_no_confidence_changes_authority_only_with_majority(tmp_path, support):
    svc = setup(tmp_path)
    queue(svc, "recall", agent_id=2, term=1, rule="need_first")
    advance(svc, 1)
    for n in range(1, support + 1):
        queue(svc, "confidence", agent_id=n, term=1, choice="remove")
    advance(svc, 2)
    term = svc.store.get("terms", "care:1")
    assert term["recall"]["passed"] == (support > 2)
    assert svc.store.detail("care")["leader_id"] == (2 if support > 2 else 1)
    svc.close()


def test_handover_invalidates_election_and_stale_ballots(tmp_path):
    svc = setup(tmp_path)
    queue(svc, "stand", agent_id=2, term=1, rule="need_first")
    advance(svc, 1)
    queue(svc, "handover", leader_id=3)
    bad = queue(svc, "elect", agent_id=1, term=1, candidate_id=2)
    advance(svc, 2)
    assert svc.store.command(bad["command_id"])["status"] == "rejected"
    assert svc.store.get("terms", "care:1")["outcome"] == "superseded"
    assert svc.store.detail("care")["leader_id"] == 3
    svc.close()
