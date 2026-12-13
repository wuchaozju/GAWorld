"""Deliberation, scarce public funds, voting, delivery and rejected projects."""

import pytest

from tests.test_organization_elections import advance
from tests.test_organization_finance import total
from tests.test_organization_governance import boot, queue, seed


@pytest.mark.parametrize("selected", ["room", "care"])
def test_budget_deliberation_and_delivery(tmp_path, selected):
    svc = boot(tmp_path, budget={"enabled": True, "budget_cents": 800})
    seed(svc)
    original = total(svc.context)
    svc.process_day(1)
    assert svc.store.detail("care")["committed_cents"] == 800
    for n, key in ((1, "room"), (2, "care")):
        queue(svc, "project", agent_id=n, kind=key, cost_cents=600, command_id=key)
    bad = queue(svc, "project", agent_id=3, kind="room", cost_cents=801)
    advance(svc, 1)
    assert svc.store.command(bad["command_id"])["status"] == "rejected"
    queue(svc, "discuss", agent_id=3, project_id=selected, choice="support", reason="大家都用得上")
    advance(svc, 2)
    assert "大家都用得上" in svc.perception(svc.agents[4])
    for n in (1, 2, 3, 4):
        project = selected if n != 4 else ("care" if selected == "room" else "room")
        assert svc.handle_action(svc.agents[n], f"org:allocate:care:{project}", 3, "10:00")
    advance(svc, 3)
    assert svc.store.get("projects", selected)["status"] == "selected"
    assert svc.store.detail("care")["balance_cents"] == 1000
    advance(svc, 4)
    row = svc.store.get("projects", selected)
    assert row["status"] == "delivered" and row["paid_cents"] == 600
    assert len(row["benefits"]) == 4
    assert total(svc.context) == original
    org = svc.store.detail("care")
    assert org["balance_cents"] == 400 and org["committed_cents"] == 0
    assert sorted(p["status"] for p in org["projects"]) == ["delivered", "unfunded"]
    assert svc.store.get("transactions", row["transaction_id"])["paid_cents"] == 600
    svc.close()
