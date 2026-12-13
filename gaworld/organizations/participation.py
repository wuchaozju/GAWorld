"""Voluntary member responses. Signatures request a new decision, never a payment reversal."""

from __future__ import annotations

from gaworld.organizations.schemas import RESPONSES, OrganizationValidationError

LABELS = {"stay": "明确留任", "complain": "投诉", "leave": "主动退出", "petition": "联署复议"}


class Participation:
    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.options = service.options.get("participation", {})
        self.enabled = bool(self.options.get("enabled") and service.governance.enabled)

    def _members(self, oid):
        return {m["agent_id"] for m in self.store.rows("members", oid) if m["left_day"] is None}

    def current(self, org):
        return self.store.get("participation", f"{org['organization_id']}:{org['rule_version']}")

    def _save(self, row):
        oid = row["organization_id"]
        current = self._members(oid)
        initial = set(row["cohort"])
        choices = {k: set() for k in RESPONSES}
        for response in row["responses"]:
            choices[response["choice"]].add(response["agent_id"])
        row.update(
            silent_ids=sorted(initial.difference(*choices.values())),
            stayed_ids=sorted(initial & choices["stay"]),
            complainants=sorted(initial & choices["complain"]),
            voluntary_exits=sorted(initial & choices["leave"]),
            signers=sorted(choices["petition"] & current & initial),
            retained_ids=sorted(current & initial),
        )
        self.store.put("participation", f"{oid}:{row['rule_version']}", row)

    def observe(self, org, day):
        if not self.enabled or org["status"] != "open" or self.current(org):
            return
        oid, version = org["organization_id"], org["rule_version"]
        members = sorted(self._members(oid))
        previous = self.store.get("rules", f"{oid}:{version - 1}")
        different = previous and (previous["name"], previous["params"]) != (org["rule"], org["rule_params"])
        self._save(
            {
                "organization_id": oid,
                "rule_version": version,
                "cohort": members,
                "observed_day": day,
                "responses": [],
                "required": max(1, (len(members) * self.options.get("petition_percent", 50) + 99) // 100),
                "deadline": day + self.options.get("petition_days", 7) if different else None,
                "petition_status": "collecting" if different else "unavailable",
            }
        )

    def _choices(self, org, row, number):
        if not row or org["status"] != "open" or number not in self.service.agents:
            return []
        member = self.store.get("members", f"{org['organization_id']}:{number}")
        if not member or member["left_day"] is not None:
            return []
        used = {r["choice"] for r in row["responses"] if r["agent_id"] == number}
        choices = [c for c in ("stay", "complain") if c not in used]
        if (
            row["petition_status"] == "collecting"
            and "petition" not in used
            and number in row["cohort"]
            and org["governance"]["mode"] != "off"
        ):
            choices.append("petition")
        if number != org["leader_id"]:
            choices.append("leave")
        return choices

    def candidates(self, number):
        if not self.enabled:
            return []
        pending = {
            c["organization_id"]
            for c in self.store.commands()
            if c["status"] == "pending"
            and c["type"] == "respond"
            and c["payload"]["agent_id"] == number
            and c.get("target_generation_id") in (None, self.service.generation_id)
        }
        result = []
        for org in self.store.list_organizations():
            oid = org["organization_id"]
            if oid in pending:
                continue
            row = self.current(org)
            for choice in self._choices(org, row, number):
                if choice != "petition" or self.service.day < row["deadline"]:
                    result.append(f"org:respond:{oid}:{org['rule_version']}:{choice}")
        return result

    def apply(self, command, day):
        if not self.enabled:
            raise OrganizationValidationError("member participation is disabled")
        if command.get("target_generation_id") not in (None, self.service.generation_id):
            raise OrganizationValidationError("response belongs to another generation")
        p = command["payload"]
        number, choice, oid = p["agent_id"], p["choice"], p["organization_id"]
        org = self.service._organization(oid, open_only=True)
        row = self.current(org)
        if p["rule_version"] != org["rule_version"]:
            raise OrganizationValidationError("response targets an outdated rule")
        if choice not in self._choices(org, row, number):
            raise OrganizationValidationError("ineligible member or duplicate response")
        if choice == "petition" and day > row["deadline"]:
            raise OrganizationValidationError("petition deadline passed")
        response = {**p, "actor": command["actor"], "day": day}
        with self.store.atomic():
            if choice == "leave":
                self.service._remove_member(org, number, day, p.get("reason") or "voluntary_exit")
            row["responses"].append(response)
            self._save(row)
            self.store.add_history(oid, "member_response", {k: v for k, v in response.items() if k != "type"})
        self.service._event("member_response", response)
        return response

    def resolve(self, day):
        if not self.enabled:
            return
        for row in self.store.rows("participation"):
            oid = row["organization_id"]
            org = self.store.get("organizations", oid)
            current = org["status"] == "open" and org["rule_version"] == row["rule_version"]
            if not current and row["petition_status"] != "collecting":
                continue
            with self.store.atomic():
                self._save(row)
                if row["petition_status"] != "collecting":
                    continue
                if not current or org["governance"]["mode"] == "off":
                    row["petition_status"] = "invalidated"
                elif day > row["deadline"]:
                    row["petition_status"] = "expired"
                else:
                    signers = [n for n in row["signers"] if n in self.service.agents]
                    busy = any(p["status"] in {"open", "approved"} for p in self.store.rows("proposals", oid))
                    if len(row["signers"]) >= row["required"] and signers and not busy:
                        pid = self.service.governance.reconsider(org, signers[0], day)
                        row.update(review_proposal_id=pid, petition_status="submitted")
                    elif day == row["deadline"]:
                        row["petition_status"] = "expired"
                    else:
                        continue
                self._save(row)
                event = {k: v for k, v in row.items() if k != "responses"}
                self.store.add_history(oid, "petition", dict(event, day=day))
                self.service._event("petition", dict(event, day=day))

    def perception(self, number):
        if not self.enabled:
            return ""
        lines = []
        for org in self.store.list_organizations():
            row = self.current(org)
            if not row or org["status"] != "open" or number not in self._members(org["organization_id"]):
                continue
            text = f"{org['name']}本版规则下原成员中已有{len(row['complainants'])}人投诉。"
            if row["petition_status"] == "collecting":
                text += (
                    f"恢复上一版规则的联署已有{len(row['signers'])}/{row['required']}，"
                    f"截止 Day {row['deadline']}，达到门槛后仍需重新决策。"
                )
            text += " 可用回应含义：" + "、".join(f"{k}={v}" for k, v in LABELS.items())
            if org["kind"] == "company":
                text += "在职员工退出会解除雇佣，既有欠薪保留。"
            lines.append(text)
        return "\n".join(lines)
