"""Voluntary contributions with observable costs, failures and free riders."""

import pytest

from tests.test_organization_elections import advance
from tests.test_organization_finance import total
from tests.test_organization_governance import boot, queue, seed


@pytest.mark.parametrize("outcome", ["delivered", "unaffordable", "shortfall"])
def test_common_room(tmp_path, outcome):
    svc = boot(tmp_path, collective={"enabled": True, "duration": 1, "cost_cents": 500, "workers": 1})
    seed(svc)
    svc.process_day(1)
    assert svc.handle_action(svc.agents[1], "org:commons:care:room", 1, "08:00")
    advance(svc, 1)
    project = svc.store.rows("collective")[0]
    key = project["project_id"]
    if outcome == "unaffordable":
        svc.agents[2]["economy"]["accounts"]["checking"] = 0
    cash = svc.agents[2]["economy"]["accounts"]["checking"]
    before = total(svc.context)
    if outcome != "shortfall":
        assert svc.handle_action(svc.agents[3], "org:contribute:care:" + key + ":labor", 2, "08:00")
    assert svc.handle_action(svc.agents[2], "org:contribute:care:" + key + ":pay", 2, "09:00")
    duplicate = queue(svc, "contribute", agent_id=2, project_id=key, choice="pay")
    advance(svc, 2)
    assert svc.store.command(duplicate["command_id"])["status"] == "rejected"
    row = svc.store.rows("collective")[0]
    assert row["status"] == ("delivered" if outcome == "delivered" else "failed")
    assert 4 in row["nonparticipants"]
    assert total(svc.context) == before
    if outcome == "delivered":
        assert row["beneficiaries"] == [1, 2, 3, 4]
        assert svc.agents[4]["state"]["stress"] < 0.5
        assert svc.agents[3]["state"]["time_pressure"] > 0
        assert svc.agents[2]["economy"]["accounts"]["checking"] == round(cash - 5, 2)
        assert len(row["receipts"]) == 1
    else:
        assert row["beneficiaries"] == []
        assert svc.agents[2]["economy"]["accounts"]["checking"] == cash
        assert svc.agents[4]["state"]["stress"] == 0.5
        if outcome == "unaffordable":
            assert row["unable"] == [2]
    assert svc.store.detail("care")["balance_cents"] == 1000
    svc.close()
