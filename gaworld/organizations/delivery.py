"""Delegated government grants with ring-fenced cash and a staff workload limit."""

from __future__ import annotations

from gaworld.economy.organization_accounts import settle_agreement
from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import OrganizationValidationError


def release_reserve(service, oid, amount):
    org = service._organization(oid)
    if amount > org["committed_cents"] or amount > org["balance_cents"]:
        service._fail_recovery("invalid reserved balance")
    org["committed_cents"] -= amount
    service.store.put("organizations", oid, org)
    return org


def pay_supplier(service, org, amount, tid, day, *, purpose, sector):
    oid = org["organization_id"]
    receipt = settle_agreement(service.context, {**org, "funding_source": sector}, None, amount, tid)
    row = {
        "organization_id": oid,
        "transaction_id": tid,
        "day": day,
        "stage": "committed",
        "purpose": purpose,
        "receipt": receipt,
        "balance_before_cents": org["balance_cents"],
        "paid_cents": amount,
        "requested_cents": amount,
        "unpaid_cents": 0,
    }
    org.update(
        balance_cents=receipt["sender_after_cents"],
        expense_cents=org["expense_cents"] + amount,
        state_version=org["state_version"] + 1,
    )
    service.store.put("organizations", oid, org)
    service.store.put("transactions", tid, row)
    service.store.add_history(oid, "transaction", row)
    service._event("transaction", row)
    return receipt


class Delivery(Institution):
    name = "delivery"
    tables = ("mandates", "grants")
    verbs = ("assign_staff", "request_grant", "process_grant")
    requires_governance = False

    def decide(self, org, p, command, day):
        oid, n, verb = org["organization_id"], p["agent_id"], p["type"]
        program = self.store.get("mandates", oid)
        if not program or program["status"] != "active" or day > program["deadline"]:
            raise OrganizationValidationError("no active grant")
        if verb == "assign_staff":
            if (
                n != org["leader_id"]
                or p["staff_id"] not in self.members(oid)
                or p["staff_id"] not in self.service.agents
            ):
                raise OrganizationValidationError("only the agency head may assign active staff")
            program.update(staff_id=p["staff_id"], assigned_by=n, day=day)
            return self.save("mandates", oid, program)
        cases = self.store.rows("grants", oid)
        if verb == "request_grant":
            if any(c["applicant_id"] == n for c in cases):
                raise OrganizationValidationError("duplicate application")
            row = {
                "organization_id": oid,
                "case_id": command["command_id"],
                "applicant_id": n,
                "day": day,
                "status": "pending",
                "paid_cents": 0,
                "submitted": day,
                "funding_id": program["funding_id"],
                "reviews": [],
            }
        else:
            row = self.store.get("grants", p["case_id"])
            if (
                not row
                or row["organization_id"] != oid
                or row["status"] != "pending"
                or row["submitted"] >= day
                or n != program["staff_id"]
                or row["applicant_id"] == n
                or sum(c["day"] == day and bool(c["reviews"]) for c in cases) >= program["capacity"]
                or (row["reviews"] and row["day"] == day)
            ):
                raise OrganizationValidationError("invalid staff decision or capacity reached")
            row.update(staff_id=n, day=day, decision=p["choice"])
            row["reviews"].append(
                {"staff_id": n, "day": day, "choice": p["choice"], "reason": p.get("reason", "")}
            )
            if p["choice"] == "deny":
                row["status"] = "denied"
            elif p["choice"] == "pay":
                amount = program["grant_cents"]
                recipient = self.service._person(row["applicant_id"])
                if (
                    row["applicant_id"] not in self.members(oid)
                    or not recipient.get("economy")
                    or recipient.get("family_dependant")
                ):
                    raise OrganizationValidationError("applicant no longer eligible")
                if program["remaining_cents"] < amount:
                    row["status"] = "unfunded"
                else:
                    release_reserve(self.service, oid, amount)
                    tid = "grant:" + row["case_id"]
                    receipt = self.service._transfer(oid, recipient, amount, tid, "aid", day)
                    if receipt["paid_cents"] != amount:
                        self.service._fail_recovery("grant receipt mismatch")
                    row.update(status="paid", transaction_id=tid, paid_cents=amount)
                    program["remaining_cents"] -= amount
                    self.store.put("mandates", oid, program)
        return self.save("grants", row["case_id"], row)

    def resolve(self, day):
        if not self.enabled and not self.store.rows("mandates"):
            return
        for org in self.store.list_organizations():
            if org["kind"] != "community":
                continue
            oid = org["organization_id"]
            row = self.store.get("mandates", oid)
            active = self.enabled and org["status"] == "open"
            if not row and active:
                amount = self.options.get("budget_cents", 10000)
                tid = "mandate:" + oid
                sim = self.service.context.get("sim")
                government = sim.plugin_state("public_sector").get("government") if sim else None
                self.service._fund(org, amount, "government", tid, day)
                org = self.service._organization(oid)
                org["committed_cents"] += amount
                self.store.put("organizations", oid, org)
                self.save(
                    "mandates",
                    oid,
                    {
                        "organization_id": oid,
                        "government": government or "government",
                        "funding_id": tid,
                        "budget_cents": amount,
                        "remaining_cents": amount,
                        "status": "active",
                        "staff_id": None,
                        "grant_cents": self.options.get("grant_cents", 1000),
                        "capacity": self.options.get("capacity", 2),
                        "day": day,
                        "deadline": day + self.options.get("days", 7),
                    },
                )
            elif row and row["status"] == "active" and (not active or day >= row["deadline"]):
                with self.store.atomic():
                    amount = row["remaining_cents"]
                    if amount:
                        org = release_reserve(self.service, oid, amount)
                        pay_supplier(
                            self.service,
                            org,
                            amount,
                            "return:" + oid,
                            day,
                            purpose="grant_return",
                            sector="government",
                        )
                    row.update(
                        day=day,
                        status="completed" if active else "cancelled",
                        remaining_cents=0,
                        returned_cents=amount,
                    )
                    self.save("mandates", oid, row)
                    for case in self.store.rows("grants", oid):
                        if case["status"] == "pending":
                            case.update(day=day, status="expired" if active else "cancelled")
                            self.save("grants", case["case_id"], case)

    def choices(self, org, number):
        oid = org["organization_id"]
        row = self.store.get("mandates", oid)
        if not row or row["status"] != "active":
            return
        pending = self.pending(number, oid)
        if number == org["leader_id"] and not any(c["type"] == "assign_staff" for c in pending):
            for n in self.members(oid):
                if n != row["staff_id"] and n in self.service.agents:
                    yield f"assign_staff:{oid}:{n}"
        cases = self.store.rows("grants", oid)
        if not any(c["applicant_id"] == number for c in cases) and not any(
            c["type"] == "request_grant" for c in pending
        ):
            yield f"request_grant:{oid}:apply"
        if number == row["staff_id"]:
            for case in cases:
                key = case["case_id"]
                if (
                    case["status"] == "pending"
                    and case["applicant_id"] != number
                    and not any(c.get("case_id") == key for c in pending)
                ):
                    for k in ("pay", "deny", "defer"):
                        yield f"process_grant:{oid}:{key}:{k}"

    def describe(self, org, number):
        oid = org["organization_id"]
        row = self.store.get("mandates", oid)
        if not row:
            return ""
        lines = [f"{org['name']}专项补助每人{row['grant_cents']}分，截止第{row['deadline']}天。"]
        for case in self.store.rows("grants", oid):
            if case["applicant_id"] == number:
                lines.append(f"你的申请状态{case['status']}，实际收到{case['paid_cents']}分。")
            elif row["staff_id"] == number and case["status"] == "pending":
                lines.append(f"需办理#{case['applicant_id']}的申请{case['case_id']}。")
        return "".join(lines)
