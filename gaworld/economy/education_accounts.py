"""Receipt and resident balance share one durable write; sector projections can be rebuilt."""

from __future__ import annotations

from copy import deepcopy

from gaworld.economy import finance
from gaworld.economy.organization_accounts import atomic_json


def project(runtime, receipt, *, restored):
    key = receipt["id"]
    seen = runtime.setdefault("education_projected", set())
    if key in seen:
        return
    day = receipt["day"]
    grant = receipt["aid_paid_cents"] / 100
    if grant:
        if receipt["source"] == "government":
            finance.move_government_pool(runtime, -grant, "education_aid", day)
        else:
            finance.move_sector_pool(runtime, receipt["source"], -grant)
    finance.move_sector_pool(runtime, "school:" + receipt["school"], receipt["paid_cents"] / 100)
    if restored:
        runtime["initial_system_total"] = round(
            runtime.get("initial_system_total", 0) + receipt["paid_cents"] / 100 - grant, 2
        )
    seen.add(key)


def pay(context, agent, bill, key, available_aid, source):
    econ = agent.get("economy", {})
    prior = econ.get("education_receipts", {}).get(key)
    runtime = finance._economy_state(context)
    if prior:
        project(runtime, prior, restored=True)
        return prior
    if not isinstance(econ.get("accounts"), dict) or not runtime.get("enabled"):
        return None
    grant = min(bill["aid"], available_aid, max(0, round(runtime["sectors"].get(source, 0) * 100)))
    value = deepcopy(econ)
    accounts = value["accounts"]
    accounts["checking"] = round(accounts.get("checking", 0) + grant / 100, 2)
    paid = min(bill["tuition"], max(0, round(accounts["checking"] * 100)))
    finance._record_expense(value, "education", paid / 100)
    finance._sync_balance(value)
    receipt = {
        "id": key,
        "day": bill["day"],
        "school": bill["school"],
        "source": source,
        "aid_paid_cents": grant,
        "paid_cents": paid,
        "unpaid_cents": bill["tuition"] - paid,
    }
    value.setdefault("education_receipts", {})[key] = receipt
    if finance._is_stateful(context):
        path = finance._state_path(context, agent["id"], finance._get_cfg(context))
        atomic_json(path, value)
    agent["economy"] = value
    project(runtime, receipt, restored=False)
    return receipt
