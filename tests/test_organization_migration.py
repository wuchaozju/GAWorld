"""One world, two municipal jurisdictions and conserved mobile accounts."""

from tests.test_organization_elections import advance
from tests.test_organization_finance import total
from tests.test_organization_governance import boot, queue, seed


def start(path, day=1):
    return boot(path, day=day, migration={"enabled": True, "cities": ["east", "west"]})


def test_migration_moves_assets_and_market_then_resumes(tmp_path):
    svc = start(tmp_path)
    seed(svc, kind="company")
    queue(svc, "publish_job", job_id="j", occupation="设计师", vacancies=1, monthly_salary_cents=300000)
    svc.process_day(1)
    original = total(svc.context)
    cash = svc.agents[2]["economy"]["accounts"]["checking"]
    queue(svc, "city_policy", "west", resident_cents=100, company_cents=500, capacity=2)
    advance(svc, 1)
    assert "100分" in svc.perception(svc.agents[2])
    assert svc.handle_action(svc.agents[2], "org:relocate:east:west", 2, "09:00")
    advance(svc, 2)
    assert svc.agents[2]["ext"]["organizations"]["city"] == "west"
    assert svc.agents[2]["economy"]["accounts"]["checking"] == round(cash + 1, 2)
    assert "org:apply_job:care:j" not in svc.candidates(svc.agents[2], "")
    assert "招聘设计师" not in svc.perception(svc.agents[2])
    bad = queue(svc, "apply_job", "care", job_id="j", agent_id=2)
    assert svc.handle_action(svc.agents[1], "org:move_company:care:west", 3, "10:00")
    advance(svc, 3)
    assert svc.store.command(bad["command_id"])["status"] == "rejected"
    assert svc.store.detail("care")["balance_cents"] == 1500
    assert total(svc.context) == original
    assert "org:apply_job:care:j" in svc.candidates(svc.agents[2], "")
    assert "招聘设计师" in svc.perception(svc.agents[2])
    svc.finish_day(4)
    svc.close()
    svc = start(tmp_path, 5)
    svc.process_day(5)
    assert svc.agents[2]["ext"]["organizations"]["city"] == "west"
    assert svc.store.detail("care")["city"] == "west"
    assert total(svc.context) == original
    assert len(svc.store.rows("moves")) == 2
    svc.close()


def test_invalid_destination_stale_origin_and_independent_world(tmp_path):
    a, b = start(tmp_path / "a"), start(tmp_path / "b")
    for svc in (a, b):
        svc.process_day(1)
    bad = queue(a, "relocate", "east", agent_id=2, destination="other")
    queue(a, "relocate", "east", agent_id=2, destination="west")
    stale = queue(a, "relocate", "east", agent_id=2, destination="west")
    advance(a, 1)
    assert all(a.store.command(c["command_id"])["status"] == "rejected" for c in (bad, stale))
    assert b.agents[2]["ext"]["organizations"]["city"] == "east"
    assert not b.store.rows("moves")
    a.close()
    b.close()
