"""Conserving retail orders, physical stock, profit and unpaid payroll."""

import json

import pytest

from tests.test_organization_finance import total
from tests.test_organization_governance import boot, queue


def firm(tmp_path, balance=2000, **options):
    svc = boot(tmp_path, enabled=False, business={"enabled": True, **options})
    queue(svc, "create", name="工厂", kind="company", leader_id=1, initial_balance_cents=balance)
    return svc


def test_order_stock_costs_and_resume(tmp_path):
    svc = firm(tmp_path)
    original = total(svc.context)
    customer = svc.agents[2]["economy"]
    cash = customer["accounts"]["checking"]
    queue(svc, "invest", agent_id=1, quantity=1)
    queue(svc, "produce", agent_id=1, quantity=3)
    queue(svc, "set_price", agent_id=1, price_cents=225)
    svc.process_day(1)
    assert "225" in svc.perception(svc.agents[2])
    assert svc.handle_action(svc.agents[2], "org:buy:care:225", 1, "12:00")
    assert "org:buy:care:225" not in svc.candidates(svc.agents[2], "")
    svc.finish_day(1)
    svc.process_day(2)
    assert customer["accounts"]["checking"] == round(cash - 2.25, 2)
    assert customer["daily_expense_by_category"]["organization_goods"] == 2.25
    assert total(svc.context) == original
    svc.finish_day(2)
    svc.close()
    svc = boot(tmp_path, day=3, enabled=False, business={"enabled": True})
    svc.process_day(3)
    org = svc.store.detail("care")
    assert org["balance_cents"] == 2000 - 500 - 300 + 225
    assert org["business"]["inventory"] == 2
    assert org["business"]["capacity"] == 3
    assert svc.agents[2]["economy"]["accounts"]["checking"] == round(cash - 2.25, 2)
    assert total(svc.context) == original
    sales = [t for t in org["transactions"] if t["purpose"] == "sale"]
    assert len(sales) == 1 and sales[0]["agent_id"] == 2
    assert sales[0]["receipt"]["buyer_after_cents"] == round(cash * 100) - 225
    report = json.loads((svc.output_dir / "business.json").read_text())
    assert report["daily"][1]["profit_cents"] == 125
    assert report["daily"][0]["profit_cents"] == 0
    assert report["daily"][0]["investment_cents"] == 500
    assert report["daily"][1]["inventory_cost_cents"] == 200
    svc.close()


def test_rejected_trades_leave_no_stock_or_cash_effects(tmp_path):
    svc = firm(tmp_path, 100)
    svc.agents[4]["economy"]["accounts"]["checking"] = 0
    before = total(svc.context)
    failed = [
        queue(svc, "produce", agent_id=1, quantity=3),
        queue(svc, "invest", agent_id=1, quantity=1),
        queue(svc, "produce", agent_id=3, quantity=1),
        queue(svc, "produce", agent_id=1, quantity=2),
    ]
    queue(svc, "produce", agent_id=1, quantity=1)
    failed.extend(
        [
            queue(svc, "buy", agent_id=2, quantity=1, price_cents=130),
            queue(svc, "buy", agent_id=4, quantity=1, price_cents=150),
            queue(svc, "buy", agent_id=2, quantity=2, price_cents=150),
        ]
    )
    svc.process_day(1)
    assert all(svc.store.command(c["command_id"])["status"] == "rejected" for c in failed)
    org = svc.store.detail("care")
    assert org["business"]["inventory"] == 1 and org["balance_cents"] == 0
    assert total(svc.context) == before
    svc.close()


@pytest.mark.parametrize("rescue", [False, True])
def test_insolvency_closes_jobs_preserves_claims_and_counts_payroll_once(tmp_path, rescue):
    svc = firm(tmp_path, 100, bankruptcy_days=2)
    queue(svc, "publish_job", job_id="j", occupation="设计师", vacancies=1, monthly_salary_cents=300000)
    queue(svc, "apply_job", agent_id=2, job_id="j")
    svc.process_day(1)
    assert svc.pay_wage(svc.agents[2], 5, svc.context, "work") == 1
    svc.finish_day(1)
    if rescue:
        queue(svc, "fund", amount_cents=400)
    svc.process_day(2)
    svc.finish_day(2)
    org = svc.store.detail("care")
    assert org["status"] == ("open" if rescue else "closed")
    assert org["jobs"][0]["occupied"] == int(rescue)
    assert org["arrears_cents"] == (0 if rescue else 400)
    if not rescue:
        assert org["close_reason"] == "bankruptcy"
        assert svc.agents[2]["ext"]["organizations"]["employer_id"] is None
        assert svc.pay_wage(svc.agents[2], 5, dict(svc.context, day=3), "work") is None
        queue(svc, "fund", amount_cents=400)
    svc.process_day(3)
    svc.finish_day(3)
    assert svc.store.detail("care")["arrears_cents"] == 0
    assert sum(r["profit_cents"] for r in svc.store.rows("business_daily")) == -500
    assert sum(r["payroll_paid_cents"] for r in svc.store.rows("business_daily")) == 500
    svc.close()


def test_disabled_has_no_business_or_candidate(tmp_path):
    svc = firm(tmp_path, enabled=False)
    pending = queue(svc, "produce", agent_id=1, quantity=1)
    svc.process_day(1)
    assert svc.store.command(pending["command_id"])["status"] == "rejected"
    assert "business" not in svc.store.detail("care")
    assert not any("produce" in c for c in svc.candidates(svc.agents[1], ""))
    svc.close()
