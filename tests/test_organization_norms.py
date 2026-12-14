"""Controlled visibility, social responses and persistence in a shared room."""

import pytest

from tests.test_organization_governance import boot, queue, seed


def step(svc, day):
    svc.finish_day(day)
    svc.process_day(day + 1)


@pytest.mark.parametrize("observe,feedback", [(False, False), (True, False), (True, True)])
def test_room_visibility_and_feedback(tmp_path, observe, feedback):
    svc = boot(tmp_path, norms={"enabled": True, "observe": observe, "feedback": feedback, "window_days": 2})
    seed(svc)
    svc.process_day(1)
    for n in [1, 2, 3, 4]:
        action = "tidy" if n != 4 else "mess"
        assert svc.handle_action(svc.agents[n], f"org:practice:care:{action}", 1, "08:00")
    step(svc, 1)
    rows = svc.store.rows("practices")
    assert len(rows) == 4
    ref = rows[3]["event_id"]
    copy = "org:imitate:care:" + rows[0]["event_id"]
    remind = "org:remind:care:" + ref
    assert (copy in svc.candidates(svc.agents[3], "")) == observe
    assert (remind in svc.candidates(svc.agents[1], "")) == feedback
    if observe:
        assert svc.handle_action(svc.agents[3], copy, 2, "08:00")
    if feedback:
        assert svc.handle_action(svc.agents[1], remind, 2, "08:00")
        assert svc.handle_action(svc.agents[2], "org:praise:care:" + rows[0]["event_id"], 2, "08:00")
    else:
        forged = queue(svc, "remind", agent_id=1, event_id=ref)
    step(svc, 2)
    assert ("提醒" in svc.perception(svc.agents[4])) == feedback
    stats = svc.store.rows("norms_daily", "care")[-1]
    assert stats["tidy"] == 3 and stats["mess"] == 1 and stats["silent"] == 0
    assert stats["norm"] == ("tidy" if feedback else None)
    assert stats["imitations"] == int(observe)
    if not feedback:
        assert svc.store.command(forged["command_id"])["status"] == "rejected"
    for n in [1, 2, 4]:
        queue(svc, "practice", agent_id=n, choice="tidy")
    step(svc, 3)
    assert svc.store.rows("norms_daily")[-1]["transition"] == ("sustained" if feedback else "none")
    stale = queue(svc, "imitate", agent_id=3, event_id=ref)
    step(svc, 4)
    assert svc.store.command(stale["command_id"])["status"] == "rejected"
    assert svc.store.rows("norms_daily")[-1]["transition"] == ("lost" if feedback else "none")
    step(svc, 5)
    assert svc.store.rows("norms_daily")[-1]["silent"] == 4
    svc.close()


def test_no_self_endorsement_same_day_or_duplicate(tmp_path):
    svc = boot(tmp_path, norms={"enabled": True})
    seed(svc)
    c = queue(svc, "practice", agent_id=1, choice="mess")
    failures = [
        queue(svc, "practice", agent_id=1, choice="tidy"),
        queue(svc, "praise", agent_id=2, event_id=c["command_id"]),
    ]
    svc.process_day(1)
    failures.append(queue(svc, "praise", agent_id=1, event_id=c["command_id"]))
    step(svc, 1)
    assert all(svc.store.command(c["command_id"])["status"] == "rejected" for c in failures)
    assert svc.store.rows("norms_daily")[-1]["litter"] == 1
    assert len(svc.store.rows("practices")) == 1
    svc.close()
