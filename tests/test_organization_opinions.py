"""Private positions and majority expectations are separate from speaking."""

import pytest

from tests.test_organization_elections import advance
from tests.test_organization_governance import boot, queue, seed


@pytest.mark.parametrize("feedback", [False, True])
def test_private_expectation_anonymous_feedback_and_followup(tmp_path, feedback):
    svc = boot(tmp_path, opinions={"enabled": True, "feedback": feedback})
    seed(svc)
    svc.process_day(1)
    for n in range(1, 5):
        private = "yes" if n <= 3 else "no"
        assert svc.handle_action(svc.agents[n], f"org:opinion:care:1:{private}:no", 1, "10:00")
    advance(svc, 1)
    assert "匿名汇总" not in svc.perception(svc.agents[1])
    for n in range(1, 5):
        queue(svc, "express", agent_id=n, round_id=1, choice="silent" if n < 4 else "no")
    advance(svc, 2)
    obs = svc.perception(svc.agents[1])
    assert ("匿名汇总" in obs) == feedback
    assert ("3 人赞成" in obs) == feedback
    assert "公开表态" in obs
    for n in range(1, 5):
        choice = "yes" if "匿名汇总" in svc.perception(svc.agents[n]) and n < 4 else "silent"
        assert svc.handle_action(svc.agents[n], f"org:reconsider:care:1:{choice}", 3, "08:00")
    advance(svc, 3)
    poll = svc.store.detail("care")["opinions"][0]
    assert poll["misjudged"] == 4 and poll["majority"] == "yes"
    assert poll["baseline"]["silent"] == 3 and poll["followup"]["spoke"] == (3 if feedback else 0)
    assert poll["new_speakers"] == (3 if feedback else 0)
    assert "private" not in poll and "responses" not in poll
    assert "匿名汇总" not in svc.perception(svc.agents[1])
    svc.close()


def test_incomplete_private_round_does_not_manufacture_majority(tmp_path):
    svc = boot(tmp_path, opinions={"enabled": True})
    seed(svc)
    svc.process_day(1)
    queue(svc, "opinion", agent_id=1, round_id=1, position="yes", expect="no")
    duplicate = queue(svc, "opinion", agent_id=1, round_id=1, position="no", expect="no")
    advance(svc, 1)
    assert svc.store.command(duplicate["command_id"])["status"] == "rejected"
    advance(svc, 2)
    poll = svc.store.detail("care")["opinions"][0]
    assert poll["majority"] is None and poll["misjudged"] is None
    assert poll["baseline"]["silent"] == 0 and poll["baseline"]["missing"] == 4
    assert "匿名汇总" not in svc.perception(svc.agents[1])
    svc.close()
