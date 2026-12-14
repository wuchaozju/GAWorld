"""A single homogeneous good, explicit purchases, capacity and payroll insolvency."""

from __future__ import annotations

from gaworld.economy.organization_accounts import MAX_CENTS, settle_commerce
from gaworld.organizations.schemas import OrganizationValidationError

BUSINESS_COMMANDS = {"buy", "invest", "produce", "set_price"}


def action_fields(verb, value):
    if verb == "set_price":
        return {"price_cents": int(value)}
    if verb == "buy":
        return {"price_cents": int(value), "quantity": 1}
    return {"quantity": int(value)}


class Business:
    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.options = service.options.get("business", {})
        self.enabled = self.options.get("enabled", False)

    def initialize(self, org, day):
        if not self.enabled or org["kind"] != "company" or "business" in org:
            return
        org["business"] = {
            "started_day": day,
            "price_cents": self.options.get("price_cents", 150),
            "capacity": self.options.get("capacity", 2),
            "unit_cost_cents": self.options.get("unit_cost_cents", 100),
            "equipment_cents": self.options.get("equipment_cents", 500),
            "inventory": 0,
            "produced_today": 0,
            "production_day": None,
            "insolvent_since": None,
        }
        self.store.put("organizations", org["organization_id"], org)

    def apply(self, command, day):
        if not self.enabled or command.get("target_generation_id") not in (None, self.service.generation_id):
            raise OrganizationValidationError("business disabled or stale generation")
        p = command["payload"]
        oid, verb = p["organization_id"], p["type"]
        org = self.service._organization(oid, open_only=True, kind="company")
        person = self.service._person(p["agent_id"])
        if verb != "buy" and org["leader_id"] != p["agent_id"]:
            raise OrganizationValidationError("only the current leader can manage a company")
        b = org["business"]
        org["state_version"] += 1
        if verb == "set_price":
            prior = b["price_cents"]
            b["price_cents"] = p["price_cents"]
            result = {"previous_cents": prior, "price_cents": b["price_cents"]}
            self.store.put("organizations", oid, org)
            self.service._event("price", dict(result, organization_id=oid, day=day))
            return result

        qty = p["quantity"]
        buyer = None
        if verb == "buy":
            purpose = "sale"
            if p["price_cents"] != b["price_cents"] or qty > b["inventory"]:
                raise OrganizationValidationError("stale price or insufficient stock")
            amount = b["price_cents"] * qty
            buyer = person
            cash = (buyer.get("economy") or {}).get("accounts", {}).get("checking", 0)
            if buyer.get("family_dependant") or round(cash * 100) < amount:
                raise OrganizationValidationError("insufficient personal funds")
            if org["balance_cents"] + amount > MAX_CENTS:
                raise OrganizationValidationError("company balance limit")
            b["inventory"] -= qty
        elif verb == "produce":
            purpose = "production"
            amount = b["unit_cost_cents"] * qty
            if b["production_day"] != day:
                b.update(produced_today=0, production_day=day)
            if b["produced_today"] + qty > b["capacity"]:
                raise OrganizationValidationError("daily production limit")
            b["produced_today"] += qty
            b["inventory"] += qty
        else:
            purpose = "investment"
            amount = b["equipment_cents"] * qty
            b["capacity"] += qty
        if not buyer and amount > org["balance_cents"] - org["committed_cents"]:
            raise OrganizationValidationError("insufficient uncommitted company funds")
        tid = "commerce:" + command["command_id"]
        if self.store.get("transactions", tid):
            self.service._fail_recovery("commerce ID already applied")
        row = {
            "transaction_id": tid,
            "organization_id": oid,
            "day": day,
            "agent_id": p["agent_id"],
            "purpose": purpose,
            "requested_cents": amount,
            "quantity": qty,
            "unit_price_cents": amount // qty,
            "inventory_after": b["inventory"],
            "balance_before_cents": org["balance_cents"],
            "stage": "committed",
            "paid_cents": amount,
            "unpaid_cents": 0,
            "arrears_remaining_cents": 0,
        }
        try:
            row["receipt"] = settle_commerce(self.service.context, org, purpose, amount, tid, buyer)
            org["balance_cents"] = row["receipt"]["balance_after_cents"]
            org["income_cents" if buyer else "expense_cents"] += amount
            with self.store.atomic():
                self.store.put("organizations", oid, org)
                self.store.put("transactions", tid, row)
                self.store.add_history(oid, "transaction", row)
        except Exception as exc:
            self.service._fail_recovery("commerce settlement incomplete", exc)
        self.service._event("transaction", row)
        return row["receipt"]

    def _bankrupt(self, org, day):
        oid = org["organization_id"]
        self.service._apply_command(
            {"payload": {"organization_id": oid, "type": "close", "reason": "bankruptcy"}}, day
        )
        for member in self.store.rows("members", oid):
            if member.get("job_id"):
                self.service._remove_member(org, member["agent_id"], day, "bankruptcy", terminate=True)
        for job in self.store.rows("jobs", oid):
            job["status"] = "closed"
            self.store.put("jobs", f"{oid}:{job['job_id']}", job)
        event = {"organization_id": oid, "day": day, "arrears_cents": org["arrears_cents"]}
        self.store.add_history(oid, "bankruptcy", event)
        self.service._event("bankruptcy", event)

    def finish(self, day):
        if not self.enabled:
            return
        for org in self.store.list_organizations():
            if "business" not in org:
                continue
            oid, b = org["organization_id"], org["business"]
            if self.store.get("business_daily", f"{oid}:{day}"):
                continue
            if org["status"] == "open":
                b["insolvent_since"] = (b["insolvent_since"] or day) if org["arrears_cents"] else None
                self.store.put("organizations", oid, org)
                if b["insolvent_since"] and day - b["insolvent_since"] + 1 >= self.options.get(
                    "bankruptcy_days", 7
                ):
                    self._bankrupt(org, day)
                    org = self.service._organization(oid)
                    self.service._refresh_agents()
            entries = [t for t in self.store.rows("transactions", oid) if t["day"] == day]
            sales = [t for t in entries if t["purpose"] == "sale"]
            wages = [t for t in entries if t["purpose"] in {"wage", "bonus", "housing_fund"}]
            payroll = sum(t["requested_cents"] for t in wages if t.get("new_obligation"))
            revenue = sum(t["paid_cents"] for t in sales)
            sold = sum(t["quantity"] for t in sales)
            cost = sold * b["unit_cost_cents"]
            row = {
                "day": day,
                "organization_id": oid,
                "status": org["status"],
                "capacity": b["capacity"],
                "production": sum(t["quantity"] for t in entries if t["purpose"] == "production"),
                "production_cents": sum(t["paid_cents"] for t in entries if t["purpose"] == "production"),
                "investment_cents": sum(t["paid_cents"] for t in entries if t["purpose"] == "investment"),
                "orders": len(sales),
                "sold": sold,
                "revenue_cents": revenue,
                "cost_of_sales_cents": cost,
                "inventory": b["inventory"],
                "inventory_cost_cents": b["inventory"] * b["unit_cost_cents"],
                "payroll_cents": payroll,
                "payroll_paid_cents": sum(t["paid_cents"] for t in wages),
                "profit_cents": revenue - cost - payroll,
                "balance_cents": org["balance_cents"],
                "arrears_cents": org["arrears_cents"],
                "price_cents": b["price_cents"],
            }
            self.store.put("business_daily", f"{oid}:{day}", row)
            self.service._event("business", row)

    def _open(self):
        if self.enabled:
            for org in self.store.list_organizations():
                if "business" in org and org["status"] == "open":
                    yield org

    def candidates(self, number):
        if not self.enabled:
            return []
        pending = {
            (c["organization_id"], c["type"])
            for c in self.store.commands()
            if c["status"] == "pending" and c["payload"].get("agent_id") == number
        }
        choices = []
        for org in self._open():
            oid, b = org["organization_id"], org["business"]
            price = b["price_cents"]
            if number == org["leader_id"]:
                free = org["balance_cents"] - org["committed_cents"]
                if free >= b["unit_cost_cents"] and (oid, "produce") not in pending:
                    choices.append(f"org:produce:{oid}:1")
                if free >= b["equipment_cents"] and (oid, "invest") not in pending:
                    choices.append(f"org:invest:{oid}:1")
                if (oid, "set_price") not in pending:
                    for new in (price - max(1, price // 10), price + max(1, price // 10)):
                        if 0 < new <= MAX_CENTS:
                            choices.append(f"org:set_price:{oid}:{new}")
            if b["inventory"] and (oid, "buy") not in pending:
                choices.append(f"org:buy:{oid}:{price}")
        return choices

    def perception(self, number):
        lines = []
        for org in self._open():
            b = org["business"]
            detail = f"{org['name']}（{org['organization_id']}）日用品每件{b['price_cents']}分，库存{b['inventory']}，购买从本人活期扣款。"
            if number == org["leader_id"]:
                detail += f"你负责经营，每天最多生产{b['capacity']}件，每件成本{b['unit_cost_cents']}分，投资{b['equipment_cents']}分可增加一件日产能。"
            if b["inventory"] or number == org["leader_id"]:
                lines.append(detail)
        return "\n".join(lines)
