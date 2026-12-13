"""Finite organization counterparties and durable economic payment receipts.

The economy sector map owns live balances. Organization storage records their
projection and obligations; it must reconcile it with these receipts on resume.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path

MAX_CENTS = 10**14


def cents(value):
    if type(value) is not int or not 0 <= value <= MAX_CENTS:
        raise ValueError("amount must be an integer number of cents between 0 and 10^14")
    return value


def atomic_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _runtime(context):
    from gaworld.economy import finance

    runtime = finance._economy_state(context)
    if not runtime.get("enabled") or not isinstance(runtime.get("sectors"), dict):
        raise ValueError("organization payments require an initialized economy")
    return runtime


def _key(organization_id):
    value = str(organization_id)
    if not value or len(value) > 128 or any(c in value for c in "/\\\x00"):
        raise ValueError("invalid organization id")
    return "organization:" + value


def _lock(runtime):
    return runtime.setdefault("_organization_lock", threading.RLock())


def register_organization_account(context, organization_id, balance_cents=0):
    from gaworld.economy import finance

    balance = cents(balance_cents) / 100
    runtime = _runtime(context)
    key = _key(organization_id)
    with _lock(runtime):
        if key in runtime["sectors"]:
            if round(runtime["sectors"][key] * 100) != balance_cents:
                raise ValueError("recovery_required: organization account disagrees with persisted balance")
            return
        runtime["sectors"][key] = balance
        # Registering restored money establishes this run's baseline. Fresh
        # organizations register zero, then receive a conserving funding flow.
        runtime["initial_system_total"] = finance._system_total(context.get("agents", []), runtime["sectors"])


def organization_fund(context, organization_id, amount_cents, source, transaction_id):
    amount = cents(amount_cents)
    if source not in ("government", "firms"):
        raise ValueError("funding source must be government or firms")
    if not isinstance(transaction_id, str) or not transaction_id:
        raise ValueError("transaction id is required")
    runtime = _runtime(context)
    key = _key(organization_id)
    with _lock(runtime):
        if key not in runtime["sectors"]:
            raise ValueError("organization account is not registered")
        receipts = runtime.setdefault("organization_funding_receipts", {})
        prior = receipts.get(transaction_id)
        if prior:
            if (prior["organization_id"], prior["requested_cents"], prior["source"]) != (
                str(organization_id),
                amount,
                source,
            ):
                raise ValueError("funding receipt conflicts with transaction")
            return dict(prior)
        balance = round(runtime["sectors"][key] * 100)
        if balance + amount > MAX_CENTS:
            raise ValueError("organization balance exceeds supported amount")
        runtime["sectors"][source] = round(runtime["sectors"][source] - amount / 100, 2)
        runtime["sectors"][key] = (balance + amount) / 100
        receipt = {
            "transaction_id": transaction_id,
            "organization_id": str(organization_id),
            "requested_cents": amount,
            "paid_cents": amount,
            "unpaid_cents": 0,
            "source": source,
            "balance_after_cents": balance + amount,
            "purpose": "funding",
        }
        receipts[transaction_id] = receipt
        return dict(receipt)


def settle_agreement(context, source, target, amount_cents, agreement_id):
    """Move integer cents once. Only dissolution may return cash to a sector pool."""
    amount = cents(amount_cents)
    runtime = _runtime(context)
    sender = _key(source["organization_id"])
    receiver = _key(target["organization_id"]) if target else source["funding_source"]
    key = "agreement:" + agreement_id
    with _lock(runtime):
        receipts = runtime.setdefault("organization_funding_receipts", {})
        previous = receipts.get(key)
        if previous:
            if (previous["sender"], previous["receiver"], previous["paid_cents"]) != (
                sender,
                receiver,
                amount,
            ):
                raise ValueError("conflicting cash transfer")
            return dict(previous)
        sectors = runtime["sectors"]
        before = round(sectors[sender] * 100)
        other = round(sectors[receiver] * 100)
        if (
            sender == receiver
            or before != source["balance_cents"]
            or (target and other != target["balance_cents"])
        ):
            raise ValueError("agreement ledger mismatch")
        if amount > before - source["committed_cents"] or other + amount > MAX_CENTS:
            raise ValueError("agreement exceeds available funds")
        sectors[sender], sectors[receiver] = (before - amount) / 100, (other + amount) / 100
        receipt = {
            "agreement_id": agreement_id,
            "sender": sender,
            "receiver": receiver,
            "paid_cents": amount,
            "sender_after_cents": before - amount,
            "receiver_after_cents": other + amount,
        }
        receipts[key] = receipt
        return dict(receipt)


def get_organization_receipt(context, agent, transaction_id):
    receipt = agent.get("economy", {}).get("_organization_receipts", {}).get(transaction_id)
    return dict(receipt) if isinstance(receipt, dict) else None


def organization_account_balance(context, organization_id):
    return round(_runtime(context)["sectors"][_key(organization_id)] * 100)


def get_organization_funding_receipt(context, transaction_id):
    receipt = _runtime(context).get("organization_funding_receipts", {}).get(transaction_id)
    return dict(receipt) if isinstance(receipt, dict) else None


def organization_transfer(
    context,
    organization_id,
    agent,
    amount_cents,
    transaction_id,
    purpose,
    *,
    max_paid_cents=None,
    is_arrears=False,
):
    """Transfer once, then save recipient accounts and receipt in one JSON file.

    wage includes its labor tax base; aid is a transfer; bonus carries its
    existing 15% withholding; housing_fund is an employer contribution.
    Arrears retain their period classification so coarse wages can still accrue.
    """
    from gaworld.economy import finance

    amount = cents(amount_cents)
    if type(is_arrears) is not bool:
        raise ValueError("is_arrears must be a boolean")
    limit = cents(max_paid_cents) if max_paid_cents is not None else amount
    if purpose not in ("aid", "wage", "bonus", "housing_fund"):
        raise ValueError("invalid organization payment purpose")
    if not isinstance(transaction_id, str) or not transaction_id:
        raise ValueError("transaction id is required")
    econ = agent.get("economy")
    if not isinstance(econ, dict) or not isinstance(econ.get("accounts"), dict):
        raise ValueError("recipient has no initialized economic account")
    runtime = _runtime(context)
    key = _key(organization_id)
    with _lock(runtime):
        prior = get_organization_receipt(context, agent, transaction_id)
        if prior:
            signature = (str(organization_id), agent["id"], amount, purpose)
            if (
                prior["organization_id"],
                prior["agent_id"],
                prior["requested_cents"],
                prior["purpose"],
            ) != signature:
                raise ValueError("payment receipt conflicts with transaction")
            if prior.get("is_arrears", False) != is_arrears:
                raise ValueError("payment receipt conflicts with obligation period")
            return prior
        if key not in runtime["sectors"]:
            raise ValueError("organization account is not registered")
        balance = round(runtime["sectors"][key] * 100)
        if balance < 0:
            raise ValueError("recovery_required: negative organization balance")
        paid = min(amount, balance, limit)
        tax = round(paid * 0.15) if purpose == "bonus" else 0
        credited = paid - tax
        target = "housing_fund" if purpose == "housing_fund" else "checking"
        econ["accounts"][target] = round(float(econ["accounts"].get(target, 0)) + credited / 100, 2)
        runtime["sectors"][key] = (balance - paid) / 100
        if tax:
            runtime["sectors"]["government"] = round(runtime["sectors"]["government"] + tax / 100, 2)
        if purpose in ("wage", "bonus"):
            econ["daily_income"] = round(float(econ.get("daily_income", 0)) + credited / 100, 2)
            econ["lifetime_income"] = round(float(econ.get("lifetime_income", 0)) + credited / 100, 2)
            day = int(context.get("day", 0))
            if is_arrears:
                earlier = econ.get("_organization_arrears_income", {})
                income = earlier.get("amount", 0) if earlier.get("day") == day else 0
                econ["_organization_arrears_income"] = {
                    "day": day,
                    "amount": round(income + credited / 100, 2),
                }
            elif amount > 0:
                # An unpaid current wage/leave is already an obligation; coarse
                # accrual must not create another one just because cash is zero.
                econ["_organization_current_wage_day"] = day
        if purpose == "wage":
            econ["month_gross_income"] = round(float(econ.get("month_gross_income", 0)) + paid / 100, 2)
        finance._sync_balance(econ)
        receipt = {
            "transaction_id": transaction_id,
            "organization_id": str(organization_id),
            "agent_id": agent["id"],
            "purpose": purpose,
            "is_arrears": is_arrears,
            "requested_cents": amount,
            "paid_cents": paid,
            "unpaid_cents": amount - paid,
            "credited_cents": credited,
            "tax_cents": tax,
            "balance_after_cents": balance - paid,
            "day": int(context.get("day", 0)),
            "time_str": str(context.get("time_str", "")),
        }
        econ.setdefault("_organization_receipts", {})[transaction_id] = receipt
        # The previous day checkpoint is invalid as soon as a live transfer
        # occurs. A crash cannot reuse it to silently roll back one side.
        econ["_organization_checkpoint_day"] = None
        finance._save_agent_economy(context, agent, finance._get_cfg(context))
        return dict(receipt)


def _checkpoint_path(context):
    return Path(context.get("config", {}).get("memory_dir", "output/memory")) / "organization_economy.json"


def checkpoint_organization_economy(context, day):
    from gaworld.economy import finance

    if not finance._is_stateful(context):
        return
    runtime = _runtime(context)
    accounts = dict(runtime.get("organization_checkpoint_accounts", {}))
    recipient_days = dict(runtime.get("organization_checkpoint_recipient_days", {}))
    for agent in context.get("agents", []):
        econ = agent.get("economy")
        if not isinstance(econ, dict):
            continue
        econ["_organization_checkpoint_day"] = int(day)
        finance._save_agent_economy(context, agent, finance._get_cfg(context))
        accounts[str(agent["id"])] = dict(econ["accounts"])
        recipient_days[str(agent["id"])] = int(day)
    runtime["organization_checkpoint_accounts"] = accounts
    runtime["organization_checkpoint_recipient_days"] = recipient_days
    atomic_json(
        _checkpoint_path(context),
        {
            "day": int(day),
            "sectors": runtime["sectors"],
            "education_projected": sorted(runtime.get("education_projected", ())),
            "accounts": accounts,
            "recipient_days": recipient_days,
            "funding_receipts": runtime.get("organization_funding_receipts", {}),
            "macro": runtime.get("macro", {}),
            "sim_day_counter": runtime.get("sim_day_counter", 0),
            "sim_month_counter": runtime.get("sim_month_counter", 0),
            "initial_system_total": runtime.get("initial_system_total"),
        },
    )


def restore_organization_economy(context, expected_day):
    from gaworld.economy import finance

    if not finance._is_stateful(context) or not expected_day:
        return False
    path = _checkpoint_path(context)
    try:
        checkpoint = json.loads(path.read_text(encoding="utf-8"))
        if checkpoint["day"] != expected_day:
            raise ValueError("checkpoint day does not match organization day")
        sectors = checkpoint["sectors"]
        if not isinstance(sectors, dict) or not {"firms", "government", "bank"} <= sectors.keys():
            raise ValueError("missing sector balances")
        for key, balance in sectors.items():
            if not isinstance(balance, (int, float)) or not (-MAX_CENTS <= balance * 100 <= MAX_CENTS):
                raise ValueError("invalid sector balance")
            if key.startswith("organization:") and balance < 0:
                raise ValueError("negative organization balance")
        for agent in context.get("agents", []):
            econ = agent.get("economy")
            if not isinstance(econ, dict):
                continue
            agent_id = str(agent["id"])
            recorded = checkpoint["accounts"].get(agent_id)
            if recorded is None:
                if "_organization_checkpoint_day" in econ or econ.get("_organization_receipts"):
                    raise ValueError("untracked recipient has existing organization history")
                # A newly activated resident has no past organization flows;
                # its initial assets join this run's measured money stock.
                continue
            expected_recipient_day = checkpoint.get("recipient_days", {}).get(agent_id, expected_day)
            if econ.get("_organization_checkpoint_day") != expected_recipient_day:
                raise ValueError("recipient checkpoint day mismatch")
            if econ.get("accounts") != recorded:
                raise ValueError("recipient accounts do not match checkpoint")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"recovery_required: cannot reconcile organization economy: {exc}") from exc
    runtime = _runtime(context)
    runtime["sectors"] = sectors
    runtime["education_projected"] = set(checkpoint.get("education_projected", []))
    runtime["organization_funding_receipts"] = checkpoint.get("funding_receipts", {})
    runtime["organization_checkpoint_accounts"] = checkpoint["accounts"]
    runtime["organization_checkpoint_recipient_days"] = checkpoint.get("recipient_days", {})
    for name in ("macro", "sim_day_counter", "sim_month_counter"):
        runtime[name] = checkpoint[name]
    runtime["initial_system_total"] = finance._system_total(context.get("agents", []), sectors)
    return True


def settle_commerce(context, org, purpose, amount_cents, transaction_id, buyer=None):
    """Post a filled order or a supplier payment once, preserving the system total."""
    from gaworld.economy import finance

    amount = cents(amount_cents)
    if not amount or not transaction_id or purpose not in {"sale", "production", "investment"}:
        raise ValueError("invalid commerce transaction")
    if (purpose == "sale") != (buyer is not None):
        raise ValueError("sale requires exactly one buyer")
    runtime = _runtime(context)
    oid = org["organization_id"]
    key = _key(oid)
    with _lock(runtime):
        receipts = runtime.setdefault("organization_funding_receipts", {})
        identity = {
            "transaction_id": transaction_id,
            "organization_id": oid,
            "purpose": purpose,
            "requested_cents": amount,
            "buyer_id": buyer["id"] if buyer else None,
        }
        if prior := receipts.get(transaction_id):
            if any(prior.get(k) != value for k, value in identity.items()):
                raise ValueError("commerce receipt conflict")
            return dict(prior)
        sectors = runtime["sectors"]
        before = round(sectors[key] * 100)
        if before != org["balance_cents"]:
            raise ValueError("commerce ledger mismatch")
        after = cents(before + amount if buyer else before - amount)
        receipt = dict(identity, balance_after_cents=after, paid_cents=amount, unpaid_cents=0)
        if buyer:
            econ = buyer.get("economy") or {}
            cash = round(econ.get("accounts", {}).get("checking", 0) * 100)
            if buyer.get("family_dependant") or cash < amount:
                raise ValueError("insufficient personal funds")
            finance._record_expense(econ, "organization_goods", amount / 100)
            finance._sync_balance(econ)
            receipt["buyer_after_cents"] = cash - amount
            econ.setdefault("_organization_receipts", {})[transaction_id] = dict(receipt)
            econ["_organization_checkpoint_day"] = None
            finance._save_agent_economy(context, buyer, finance._get_cfg(context))
        else:
            if after < org["committed_cents"]:
                raise ValueError("reserved payroll")
            sectors["firms"] = round(sectors["firms"] + amount / 100, 2)
        sectors[key] = after / 100
        receipts[transaction_id] = receipt
        return dict(receipt)


def pay_public_goods(context, payments, project_id):
    """Settle a fully subscribed project directly with the supplier."""
    from gaworld.economy import finance

    runtime = _runtime(context)
    with _lock(runtime):
        transactions = runtime.setdefault("organization_funding_receipts", {})
        receipts = []
        for agent, amount in payments:
            econ = agent.get("economy") or {}
            before = round(econ.get("accounts", {}).get("checking", 0) * 100)
            key = f"commons:{project_id}:{agent['id']}"
            if key in transactions or agent.get("family_dependant") or not cents(amount) or before < amount:
                raise ValueError("contribution unavailable")
            receipts.append(
                {
                    "transaction_id": key,
                    "project_id": project_id,
                    "purpose": "public_good",
                    "agent_id": agent["id"],
                    "paid_cents": amount,
                    "buyer_after_cents": before - amount,
                }
            )
        for (agent, amount), receipt in zip(payments, receipts, strict=True):
            econ = agent["economy"]
            finance._record_expense(econ, "public_goods", amount / 100, runtime["sectors"])
            finance._sync_balance(econ)
            transactions[receipt["transaction_id"]] = receipt
            econ.setdefault("_organization_receipts", {})[receipt["transaction_id"]] = dict(receipt)
            econ["_organization_checkpoint_day"] = None
            finance._save_agent_economy(context, agent, finance._get_cfg(context))
        return receipts


def bequeath_cash(context, parent, children, day):
    """Split the positive checking balance among independently banked children."""
    from gaworld.economy import finance

    runtime = _runtime(context)
    key = f"estate:{parent['id']}"
    with _lock(runtime):
        receipts = runtime.setdefault("organization_funding_receipts", {})
        if key in receipts:
            return receipts[key]
        cash = max(0, round((parent.get("economy") or {}).get("accounts", {}).get("checking", 0) * 100))
        heirs = sorted(
            (
                c
                for c in children
                if not c.get("family_dependant") and (c.get("economy") or {}).get("accounts")
            ),
            key=lambda c: c["id"],
        )
        row = {
            "parent_id": parent["id"],
            "day": day,
            "available_cents": cash,
            "transfers": [],
            "transaction_id": key,
        }
        if heirs and cash:
            share, extra = divmod(cents(cash), len(heirs))
            parent["economy"]["accounts"]["checking"] = 0
            for index, child in enumerate(heirs):
                amount = share + int(index < extra)
                accounts = child["economy"]["accounts"]
                accounts["checking"] = round(accounts["checking"] + amount / 100, 2)
                row["transfers"].append({"child_id": child["id"], "amount_cents": amount})
            for person in [parent, *heirs]:
                econ = person["economy"]
                finance._sync_balance(econ)
                econ["_organization_checkpoint_day"] = None
                econ.setdefault("_organization_receipts", {})[key] = dict(row)
                finance._save_agent_economy(context, person, finance._get_cfg(context))
        receipts[key] = row
        return row


def government_allowance(context, agent, amount, transaction_id, *, purpose="relocation"):
    from gaworld.economy import finance

    runtime = _runtime(context)
    econ = agent["economy"]
    with _lock(runtime):
        receipts = runtime.setdefault("organization_funding_receipts", {})
        if transaction_id in receipts:
            raise ValueError("duplicate government allowance")
        finance.move_government_pool(
            runtime, -cents(amount) / 100, purpose, day=context["day"], sectors=runtime["sectors"]
        )
        econ["accounts"]["checking"] = round(econ["accounts"]["checking"] + amount / 100, 2)
        receipt = {
            "transaction_id": transaction_id,
            "paid_cents": amount,
            "agent_id": agent["id"],
            "purpose": purpose,
        }
        receipts[transaction_id] = receipt
        econ.setdefault("_organization_receipts", {})[transaction_id] = receipt
        econ["_organization_checkpoint_day"] = None
        finance._sync_balance(econ)
        finance._save_agent_economy(context, agent, finance._get_cfg(context))
        return receipt
