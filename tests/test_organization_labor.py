"""Union participation, counteroffers, ratification and conserved wage arrears."""

import pytest

from tests.test_organization_elections import advance
from tests.test_organization_governance import boot, queue, seed


@pytest.mark.parametrize("response", ["reject", "accept", "counter", "quit"])
def test_wage_agreement(tmp_path, response):
    svc = boot(tmp_path, labor={"enabled": True})
    seed(svc, kind="company")
    queue(svc, "publish_job", occupation="设计师", job_id="job", monthly_salary_cents=300000, vacancies=3)
    for n in (2, 3, 4):
        queue(svc, "apply_job", agent_id=n, job_id="job")
    svc.process_day(1)
    for n in (2, 3):
        assert svc.handle_action(svc.agents[n], "org:union:care:join", 1, "10:00")
    advance(svc, 1)
    queue(svc, "demand", agent_id=2, raise_percent=10, command_id="ask")
    advance(svc, 2)
    assert svc.store.rows("bargains")[0]["electorate"] == [2, 3]
    if response == "quit":
        queue(svc, "remove_member", agent_id=3)
    else:
        assert svc.handle_action(svc.agents[1], f"org:negotiate:care:ask:{response}", 3, "10:00")
    advance(svc, 3)
    if response in ("counter", "accept"):
        for n in (2, 3):
            assert svc.handle_action(svc.agents[n], "org:ratify:care:ask:yes", 4, "10:00")
    advance(svc, 4)
    row = svc.store.rows("bargains")[0]
    expected = {"counter": 3150, "accept": 3300}.get(response, 3000)
    assert row["status"] == {"reject": "rejected", "quit": "invalidated"}.get(response, "executed")
    assert svc.agents[2]["economy"]["gross_monthly_salary"] == expected
    assert svc.agents[4]["economy"]["gross_monthly_salary"] == 3000
    assert svc.pay_wage(svc.agents[2], expected, dict(svc.context, day=5), "wage") == 10
    assert svc.store.detail("care")["arrears_cents"] == expected * 100 - 1000
    svc.finish_day(5)
    svc.close()
