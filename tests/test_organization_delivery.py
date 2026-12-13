"""Identical grants, distinct staff decisions, traced disbursements and returns."""

import pytest

from tests.test_organization_elections import advance
from tests.test_organization_finance import total
from tests.test_organization_governance import boot, queue, seed


@pytest.mark.parametrize("decision", ["pay", "deny", "defer"])
def test_delegated_grant(tmp_path, decision):
    svc = boot(tmp_path, delivery={"enabled": True, "budget_cents": 500, "grant_cents": 500, "days": 2})
    seed(svc)
    before = total(svc.context)
    svc.process_day(1)
    queue(svc, "assign_staff", agent_id=1, staff_id=2)
    queue(svc, "request_grant", agent_id=3, command_id="case")
    advance(svc, 1)
    assert svc.store.detail("care")["committed_cents"] == 500
    cash = svc.agents[3]["economy"]["accounts"]["checking"]
    forbidden = queue(svc, "process_grant", agent_id=1, case_id="case", choice="pay")
    assert svc.handle_action(svc.agents[2], f"org:process_grant:care:case:{decision}", 2, "09:00")
    advance(svc, 2)
    assert svc.store.command(forbidden["command_id"])["status"] == "rejected"
    row = svc.store.get("grants", "case")
    assert row["staff_id"] == 2 and row["decision"] == decision
    assert row["paid_cents"] == (500 if decision == "pay" else 0)
    if decision == "pay":
        assert svc.store.get("transactions", row["transaction_id"])["agent_id"] == 3
    assert svc.agents[3]["economy"]["accounts"]["checking"] == round(cash + row["paid_cents"] / 100, 2)
    assert total(svc.context) == before
    assert svc.store.detail("care")["committed_cents"] == 0
    assert svc.store.detail("care")["balance_cents"] == 1000
    assert svc.store.rows("mandates")[0]["returned_cents"] == 500 - row["paid_cents"]
    svc.close()
