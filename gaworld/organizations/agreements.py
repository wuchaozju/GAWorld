"""Signed offers, voluntary membership transfers and auditable succession."""

from __future__ import annotations

from gaworld.economy.organization_accounts import MAX_CENTS, settle_agreement
from gaworld.organizations.schemas import OrganizationValidationError

OPERATIONS = {
    "share": "共享资金",
    "split": "分立",
    "merge": "合并",
    "recruit": "邀请加入",
    "dissolve": "解散",
}


def action_fields(verb, value, number):
    if verb == "sign":
        aid, choice = value.split(":")
        return {"agreement_id": aid, "choice": choice}
    op, *parts = value.split(":")
    fields = {"operation": op}
    if op == "recruit":
        fields["invitee_id"] = int(parts[0])
    elif op != "dissolve":
        fields["target_id"] = parts[0]
        if op == "share":
            fields["amount_cents"] = int(parts[1])
        if op == "split":
            fields["name"] = f"居民{number}发起的分会"
    return fields


class Agreements:
    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.options = service.options.get("agreements", {})
        self.enabled = bool(service.governance.enabled and self.options.get("enabled"))

    def _members(self, oid):
        return sorted(m["agent_id"] for m in self.store.rows("members", oid) if m["left_day"] is None)

    def _authority(self, org):
        return {
            "leader_id": org["leader_id"],
            "leader_version": org.get("leader_version", 1),
            "governance_version": org.get("governance_version"),
            "rule_version": org["rule_version"],
            "members": self._members(org["organization_id"]),
        }

    def _save(self, row, day):
        self.store.put("agreements", row["agreement_id"], row)
        for oid in row["parties"]:
            self.store.add_history(
                oid,
                "agreement",
                {
                    "day": day,
                    "agreement_id": row["agreement_id"],
                    "operation": row["operation"],
                    "status": row["status"],
                    "origin_id": row["organization_id"],
                    "target_id": row.get("target_id"),
                    "signatures": row["signatures"],
                },
            )
        self.service._event("agreement", dict(row, day=day))
        return {"agreement_id": row["agreement_id"], "status": row["status"]}

    def _open(self):
        return [a for a in self.store.rows("agreements") if a["status"] == "pending"]

    def _valid(self, row):
        for oid, snapshot in row["parties"].items():
            org = self.store.get("organizations", oid)
            if not org or org["status"] != "open" or self._authority(org) != snapshot:
                return False
        return not (
            row["operation"] == "split"
            and (
                self.store.get("organizations", row["target_id"])
                or self.store.get("charters", row["target_id"])
            )
        )

    def _offer(self, p, day):
        oid, op, number = p["organization_id"], p["operation"], p["agent_id"]
        org = self.service._organization(oid, open_only=True)
        members = self._members(oid)
        leader = org["leader_id"]
        if number not in members or (op != "split" and number != leader):
            raise OrganizationValidationError("only the current leader can make this offer")
        if op != "share" and org["kind"] != "community":
            raise OrganizationValidationError("membership restructuring requires a community")
        parties = {oid: self._authority(org)}
        required = {leader}
        if op in ("share", "merge"):
            other = self.service._organization(p["target_id"], open_only=True)
            if other["leader_id"] == leader:
                raise OrganizationValidationError("two independent signatories are required")
            if op == "merge" and other["kind"] != "community":
                raise OrganizationValidationError("a community can only merge into another community")
            if op == "share" and p["amount_cents"] > org["balance_cents"] - org["committed_cents"]:
                raise OrganizationValidationError("insufficient uncommitted balance")
            parties[p["target_id"]] = self._authority(other)
            required.add(other["leader_id"])
            if op == "merge":
                required.update(parties[p["target_id"]]["members"])
        elif op == "recruit":
            self.service._person(p["invitee_id"])
            if p["invitee_id"] in members:
                raise OrganizationValidationError("invitee is already a member")
            required.add(p["invitee_id"])
        elif op == "split":
            if number == leader or len(members) < 3:
                raise OrganizationValidationError("splitting requires two non-leader members")
            if self.store.get("organizations", p["target_id"]) or self.store.get("charters", p["target_id"]):
                raise OrganizationValidationError("branch identifier unavailable")
            required.add(number)
        if op in ("merge", "dissolve"):
            required.update(members)
        if any(
            self.store.get("organizations", k)["governance"]["mode"] == "off"
            or data["leader_id"] not in data["members"]
            for k, data in parties.items()
        ):
            raise OrganizationValidationError("all parties require governance and a current leader")
        for offer in self._open():
            if offer["organization_id"] == oid and (
                op != "recruit" or offer["operation"] != "recruit" or offer["invitee_id"] == p["invitee_id"]
            ):
                raise OrganizationValidationError("another offer is pending")
        return {
            **{k: v for k, v in p.items() if k not in ("type", "command_id")},
            "agreement_id": p["command_id"],
            "status": "pending",
            "opened_day": day,
            "deadline": day + self.options.get("decision_days", 7),
            "parties": parties,
            "required": sorted(required),
            "eligible": members if op == "split" else sorted(required),
            "signatures": [],
        }

    def apply(self, command, day):
        if not self.enabled:
            raise OrganizationValidationError("organization agreements disabled")
        if command.get("target_generation_id") not in (None, self.service.generation_id):
            raise OrganizationValidationError("agreement belongs to another generation")
        p = command["payload"]
        number = p["agent_id"]
        self.service._person(number)
        if p["type"] == "offer":
            row = self._offer(p, day)
        else:
            row = self.store.get("agreements", p["agreement_id"])
            if (
                not row
                or row["status"] != "pending"
                or row["organization_id"] != p["organization_id"]
                or day > row["deadline"]
                or not self._valid(row)
            ):
                raise OrganizationValidationError("agreement is no longer open")
            if number not in row["eligible"] or any(s["agent_id"] == number for s in row["signatures"]):
                raise OrganizationValidationError("ineligible or duplicate signatory")
        row["signatures"].append(
            {
                "agent_id": number,
                "choice": p.get("choice", "accept"),
                "day": day,
                "actor": command["actor"],
                "reason": p.get("reason", ""),
                "command_id": command["command_id"],
            }
        )
        with self.store.atomic():
            return self._save(row, day)

    def _move(self, row, source, target, amount, day):
        aid = row["agreement_id"]
        try:
            receipt = settle_agreement(self.service.context, source, target, amount, aid)
        except (KeyError, ValueError) as exc:
            self.service._fail_recovery("unverifiable agreement transfer", exc)
        row["settled_cents"] = amount
        for org, direction, sign in ((source, "out", -1), (target, "in", 1)):
            if not org:
                continue
            oid = org["organization_id"]
            tid = f"agreement:{aid}:{direction}"
            tx = {
                "organization_id": oid,
                "transaction_id": tid,
                "day": day,
                "stage": "committed",
                "balance_before_cents": org["balance_cents"],
                "purpose": "agreement_" + direction,
                "requested_cents": amount,
                "paid_cents": amount,
                "unpaid_cents": 0,
                "receipt": receipt,
            }
            org["balance_cents"] += sign * amount
            org["income_cents" if sign > 0 else "expense_cents"] += amount
            org["state_version"] += 1
            self.store.put("organizations", oid, org)
            self.store.put("transactions", tid, tx)
            self.store.add_history(oid, "transaction", tx)
            self.service._event("transaction", tx)

    def _execute(self, row, day, accepted):
        op, oid = row["operation"], row["organization_id"]
        org = self.store.get("organizations", oid)
        target_id = row.get("target_id")
        members = row["parties"][oid]["members"]
        if op == "recruit":
            self.service._join(oid, row["invitee_id"], "member", day, "invitation")
            return "executed"
        funds = org["balance_cents"]
        if op == "split":
            moved = sorted(accepted - {org["leader_id"]})
            amount = funds * len(moved) // len(members)
            self.service._create(
                {
                    "actor": {"source": "split", "agreement_id": row["agreement_id"]},
                    "payload": {
                        "organization_id": target_id,
                        "leader_id": row["agent_id"],
                        "member_ids": moved,
                        "name": row["name"],
                        "kind": "community",
                        "goal": org["goal"],
                        "rule": org["rule"],
                        "rule_params": org["rule_params"],
                        "governance": org["governance"],
                        "decision_interval": org["decision_interval"],
                        "funding_source": org["funding_source"],
                    },
                },
                day,
            )
            target = self.store.get("organizations", target_id)
            target["parent_id"] = oid
            org.setdefault("branch_ids", []).append(target_id)
            for number in moved:
                self.service._remove_member(org, number, day, "split")
            row["moved_members"] = moved
        else:
            target = self.store.get("organizations", target_id) if target_id else None
            amount = row.get("amount_cents", funds)
            if amount > funds - org["committed_cents"] or (
                target and target["balance_cents"] + amount > MAX_CENTS
            ):
                return "insufficient_funds"
            if op in ("merge", "dissolve"):
                if org["committed_cents"]:
                    return "outstanding_obligations"
                if target:
                    target.setdefault("predecessor_ids", []).append(oid)
                    org["successor_id"] = target_id
                for number in members:
                    member = self.store.get("members", f"{oid}:{number}")
                    member.update(left_day=day, left_reason=op, active=False)
                    self.store.put("members", member["membership_id"], member)
                    self.store.add_history(oid, "membership", dict(member, day=day))
                    self.service._event("membership", member)
                    if target:
                        self.service._join(target_id, number, "member", day, op)
                org.update(status="closed", closed_day=day, close_reason=op, retired_by=row["agreement_id"])
                for app in self.store.rows("applications", oid):
                    if app["status"] == "pending":
                        app.update(status="rejected", reason="organization_closed", decided_day=day)
                        self.store.put("applications", app["application_id"], app)
        self._move(row, org, target, amount, day)
        return "executed"

    def resolve(self, day):
        for row in self._open():
            accepted = {s["agent_id"] for s in row["signatures"] if s["choice"] == "accept"}
            declined = {s["agent_id"] for s in row["signatures"] if s["choice"] == "decline"}
            required = set(row["required"])
            enough = row["operation"] != "split" or len(accepted) >= 3
            with self.store.atomic():
                if not self.enabled or not self._valid(row):
                    status = "invalidated"
                elif required & declined:
                    status = "rejected"
                elif day > row["deadline"]:
                    status = "expired"
                elif enough and required <= accepted and accepted <= self.service.agents.keys():
                    status = self._execute(row, day, accepted)
                elif day == row["deadline"]:
                    status = "expired"
                else:
                    continue
                row.update(status=status, resolved_day=day)
                self._save(row, day)

    def candidates(self, number):
        if not self.enabled or number not in self.service.agents:
            return []
        pending = [
            c["payload"]
            for c in self.store.commands()
            if c["status"] == "pending"
            and c.get("target_generation_id") in (None, self.service.generation_id)
        ]
        offers = self._open()
        result = []
        for row in offers:
            if (
                number in row["eligible"]
                and self.service.day < row["deadline"]
                and not any(s["agent_id"] == number for s in row["signatures"])
                and not any(
                    p.get("agreement_id") == row["agreement_id"] and p["agent_id"] == number for p in pending
                )
            ):
                result.extend(
                    f"org:sign:{row['organization_id']}:{row['agreement_id']}:{choice}"
                    for choice in ("accept", "decline")
                )
        orgs = [
            o
            for o in self.store.list_organizations()
            if o["status"] == "open" and o["governance"]["mode"] != "off"
        ]
        for org in orgs:
            oid = org["organization_id"]
            if any(a["organization_id"] == oid for a in offers) or any(
                p["type"] == "offer" and p["organization_id"] == oid for p in pending
            ):
                continue
            members = self._members(oid)
            if number not in members:
                continue
            prefix = f"org:offer:{oid}:"
            community = org["kind"] == "community"
            if number != org["leader_id"]:
                if community and len(members) >= 3:
                    result.append(prefix + f"split:branch-{number}-{self.service.day}")
                continue
            if community:
                result.append(prefix + "dissolve")
                for peer in self.service.agents[number].get("social_neighbors", []):
                    if peer in self.service.agents and peer not in members:
                        result.append(prefix + f"recruit:{peer}")
            for other in orgs:
                tid = other["organization_id"]
                if tid == oid or other["leader_id"] == number:
                    continue
                if community and other["kind"] == "community":
                    result.append(prefix + f"merge:{tid}")
                gift = (org["balance_cents"] - org["committed_cents"]) // 10
                if gift > 0:
                    result.append(prefix + f"share:{tid}:{gift}")
        return result

    def perception(self, number):
        if not self.enabled:
            return ""
        lines = []
        for row in self._open():
            if number not in row["eligible"]:
                continue
            lines.append(
                f"协议 {row['agreement_id']}：{row['organization_id']} 提议{OPERATIONS[row['operation']]}，"
                f"对方 {row.get('target_id', row.get('invitee_id', '无'))}，"
                f"金额（分）{row.get('amount_cents', '按结算时余额分配')}，截止 Day {row['deadline']}。"
                "accept 签署，decline 拒绝。"
            )
        return "\n".join(lines)
