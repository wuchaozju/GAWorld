"""Deliver pending invoices and reconstruct their receiving accounts on resume."""

from __future__ import annotations

import json

from gaworld.economy import education_accounts
from gaworld.education import store


def settle(path, cfg, hook, agents):
    runtime = (hook.get("extension_state") or {}).get("economy_module") or {}
    if not runtime.get("enabled"):
        return
    by_id = {int(a["id"]): a for a in agents}
    source = cfg.get("aid_source", "firms")
    budget = cfg.get("aid_budget_cents", 0)
    if source == "government" and not (hook["config"].get("public_sector") or {}).get("enabled"):
        budget = 0
    with store.connection(path) as db:
        bills = [
            (key, json.loads(data)) for key, data in db.execute("SELECT id,data FROM bills ORDER BY rowid")
        ]
        spent = sum(b.get("aid_paid_cents", 0) for _, b in bills if b["status"] == "settled")
        for key, bill in bills:
            if bill["status"] == "settled":
                education_accounts.project(runtime, bill["receipt"], restored=True)
                continue
            payer = by_id.get(bill["payer"])
            if payer is None:
                continue
            receipt = education_accounts.pay(hook, payer, bill, key, max(0, budget - spent), source)
            if receipt is None:
                continue
            spent += receipt["aid_paid_cents"]
            bill.update(
                status="settled",
                receipt=receipt,
                paid_cents=receipt["paid_cents"],
                aid_paid_cents=receipt["aid_paid_cents"],
                unpaid_cents=receipt["unpaid_cents"],
            )
            db.execute("UPDATE bills SET data=? WHERE id=?", (store.encode(bill), key))
        for agent in agents:
            agent.pop("school_cost_covered", None)
        for _, bill in bills:
            if bill["status"] != "settled" or not bill["day"] <= hook["day"] <= bill["end"]:
                continue
            days = bill["end"] - bill["day"] + 1
            total = min(bill["overlap"], bill["paid_cents"])
            offset = hook["day"] - bill["day"]
            share = total * (offset + 1) // days - total * offset // days
            if share and bill["payer"] in by_id:
                payer = by_id[bill["payer"]]
                covered = payer.setdefault("school_cost_covered", {})
                covered[bill["student"]] = share / 100
