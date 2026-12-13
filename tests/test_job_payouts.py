"""Accepted commissions enter the active world's economy once per account history."""

from __future__ import annotations

import json

import pytest

from gaworld.economy import finance
from gaworld.work import job_store
from gaworld.work.job_payouts import ledger_path


def _pay(root, *rows):
    with job_store.connection(ledger_path(root), write=True) as conn:
        conn.executemany("INSERT INTO payouts VALUES (?, ?, ?, 'private brief', 1)", rows)


def _start(root, *, enabled=True):
    config = {
        "run_output_dir": str(root),
        "memory_dir": str(root / "memory"),
        "log_dir": str(root / "logs"),
        "stateful": True,
        "random_seed": 42,
        "economy": {
            "enabled": enabled,
            "output_dir": str(root / "economy"),
            "daily_utilities_cost": 0,
            "shocks": {"enabled": False},
        },
    }
    agents = [{"id": i, "name": f"Worker {i}", "age": 29, "state": {}} for i in (1, 2)]
    context = {"config": config, "agents": agents, "day": 1, "daily_logs": {}}
    finance.on_simulation_start(context)
    for agent in agents:
        if enabled:
            agent["economy"]["monthly_rent"] = 0
    return context


def test_delivered_work_only_earns_income_after_committed_acceptance(tmp_path):
    db = ledger_path(tmp_path)
    context = _start(tmp_path)
    econ = context["agents"][0]["economy"]
    with job_store.connection(db, write=True) as conn:
        job = job_store.start(conn, {"title": "Copy edit", "reward": 150})
    job_store.progress(db, job, resident={"agent_id": 1}, status="working")
    job_store.progress(db, job, content="Final copy")
    finance.on_day_start(context)
    assert econ["daily_income"] == 0
    with job_store.connection(db, write=True) as conn:
        job_store.accept(conn, job["id"], 1)
        finance.on_day_start(context)
        assert econ["daily_income"] == 0
    with job_store.connection(db, write=True) as conn:
        job_store.accept(conn, job["id"], 1)
    finance.on_day_start(context)
    assert econ["daily_income"] == 150
    assert econ["job_board_receipts"] == {job["id"]: 150}


@pytest.mark.parametrize("days", [1, 7])
def test_payouts_reach_checking_once_across_days_and_restarts(tmp_path, days):
    root = tmp_path / "甲 #1"
    context = _start(root)
    context.update(period_days=days, coarse=days > 1)
    _pay(root, ("a", 1, 120), ("b", 1, 1_000_000), ("c", 3, 50))
    one, two = [a["economy"] for a in context["agents"]]
    initial = one["accounts"]["checking"]
    runtime = context["extension_state"]["economy_module"]
    firms = runtime["sectors"]["firms"]
    finance.on_day_start(context)
    assert one["accounts"]["checking"] == pytest.approx(initial + 1_000_120)
    assert one["daily_income"] == one["lifetime_income"] == one["month_gross_income"] == 1_000_120
    assert runtime["sectors"]["firms"] == firms - 1_000_120
    assert two["daily_income"] == 0
    assert "job_board_receipts" not in two
    assert "private brief" not in str(context)
    finance.on_day_end(context)
    if days > 1:
        # An extra commission in a fast-forward period does not replace wages.
        assert one["daily_income"] > 1_000_120
    assert runtime["audit_rows"][-1]["drift"] == 0
    saved = json.loads((root / "memory" / "agent_1_economy.json").read_text(encoding="utf-8"))
    assert saved["job_board_receipts"] == {"a": 120, "b": 1_000_000}
    context["day"] += days
    finance.on_day_start(context)
    assert one["daily_income"] == 0
    finance.on_day_end(context)
    income = one["lifetime_income"]

    resumed = _start(root)
    _pay(root, ("d", 1, 35), ("e", 2, 40))
    finance.on_day_start(resumed)
    one, two = [a["economy"] for a in resumed["agents"]]
    assert one["daily_income"] == 35
    assert one["lifetime_income"] == pytest.approx(income + 35)
    assert two["daily_income"] == 40


def test_payouts_are_world_local_and_do_not_initialize_the_board(tmp_path):
    _pay(tmp_path / "other", ("a", 1, 250))
    root = tmp_path / "here"
    context = _start(root)
    finance.on_day_start(context)
    assert not ledger_path(root).parent.exists()
    assert context["agents"][0]["economy"]["daily_income"] == 0
    _pay(root, ("b", 1, 25))
    disabled = _start(root, enabled=False)
    finance.on_day_start(disabled)
    assert "economy" not in disabled["agents"][0]
    context["day"] += 1
    finance.on_day_start(context)
    assert context["agents"][0]["economy"]["daily_income"] == 25


def test_incomplete_ledger_is_retried_without_changing_the_economy(tmp_path):
    db = ledger_path(tmp_path)
    db.parent.mkdir()
    db.touch()
    context = _start(tmp_path)
    finance.on_day_start(context)
    econ = context["agents"][0]["economy"]
    assert econ["daily_income"] == 0
    _pay(tmp_path, ("good", 1, 25), ("bad", 1, -50), ("malformed", 1, "abc"))
    context["day"] += 1
    finance.on_day_start(context)
    assert econ["daily_income"] == 25
    assert econ["job_board_receipts"] == {"good": 25}
