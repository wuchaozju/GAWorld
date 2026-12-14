"""Compare visibility under equal slot counts, then turn petitions into proposals."""

import pytest

from tests.test_organization_elections import advance
from tests.test_organization_governance import boot, queue, seed


@pytest.mark.parametrize("rank", ["fifo", "recent"])
def test_exposure_petition_and_response(tmp_path, rank):
    svc = boot(tmp_path, agenda={"enabled": True, "ranking": rank, "slots": 1})
    seed(svc)
    svc.process_day(1)
    for n, key in ((1, "a"), (2, "b")):
        queue(svc, "raise_issue", agent_id=n, rule="need_first", command_id=key, reason="调整互助规则")
    advance(svc, 1)
    key, other = ("a", "b") if rank == "fifo" else ("b", "a")
    exposure = svc.store.rows("exposures")[1]
    assert exposure["slots"] == 1 and exposure["shown"] == [key]
    assert exposure["silent"] == [3, 4]
    assert svc.handle_action(svc.agents[3], f"org:endorse:care:{key}", 2, "10:00")
    queue(svc, "reply_issue", agent_id=1, issue_id=key, choice="consider")
    blind = queue(svc, "endorse", agent_id=4, issue_id=other)
    advance(svc, 2)
    assert svc.store.command(blind["command_id"])["status"] == "rejected"
    issue = svc.store.get("issues", key)
    assert issue["response"] == "consider" and issue["status"] == "submitted"
    p = svc.store.get("proposals", "care:" + issue["proposal_id"])
    assert p["actor"]["issue_id"] == key
    assert svc.store.rows("exposures")[-1]["shown"] == [other]
    assert svc.store.detail("care")["rule"] == "equal_split"
    svc.close()
