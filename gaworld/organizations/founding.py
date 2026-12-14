"""An invitation is a proposed charter. Only consenting residents become members."""

from __future__ import annotations

from gaworld.organizations.schemas import OrganizationValidationError

CAUSES = {"care": "邻里照护", "relief": "失业救助"}
CHARTER_COMMANDS = {"found", "charter"}


def _choices(row, number):
    if number in row["signers"]:
        return ("withdraw",)
    if any(v["agent_id"] == number for v in row["history"]):
        return ()
    return ("join", "decline")


def action_fields(verb, value, number):
    if verb == "charter":
        return {"choice": value}
    cause, rule, mode = value.split(":")
    return {"name": f"{CAUSES[cause]}互助会 · {number}", "goal": CAUSES[cause], "rule": rule, "mode": mode}


class Founding:
    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.options = service.options.get("founding", {})
        self.enabled = bool(service.governance.enabled and self.options.get("enabled"))

    def _open(self):
        return [c for c in self.store.rows("charters") if c["status"] == "recruiting"]

    def candidates(self, number):
        if not self.enabled or number not in self.service.agents:
            return []
        if any(
            c["type"] in CHARTER_COMMANDS
            and c["status"] == "pending"
            and c["payload"]["agent_id"] == number
            and c.get("target_generation_id") in (None, self.service.generation_id)
            for c in self.store.commands()
        ):
            return []
        rows = self._open()
        result = [
            f"org:charter:{c['organization_id']}:{choice}"
            for c in rows
            if self.service.day < c["deadline"]
            for choice in _choices(c, number)
        ]
        oid = f"club-{number}-{self.service.day}"
        if (
            not any(c["founder_id"] == number for c in rows)
            and not self.store.get("charters", oid)
            and not self.store.get("organizations", oid)
        ):
            result.extend(
                f"org:found:{oid}:{cause}:{rule}:{mode}"
                for cause in CAUSES
                for rule in ("equal_split", "need_first")
                for mode in ("member_vote", "leader")
            )
        return result

    def _record(self, row, day):
        oid = row["organization_id"]
        self.store.put("charters", oid, row)
        event = {
            "organization_id": oid,
            "day": day,
            "status": row["status"],
            "founder_id": row["founder_id"],
            "signers": row["signers"],
            "minimum_members": row["minimum_members"],
            "deadline": row["deadline"],
        }
        if row["status"] == "recruiting" or row["status"] == "cancelled":
            event["response"] = row["history"][-1]
        self.store.add_history(oid, "charter", event)
        self.service._event("charter", event)
        return event

    def apply(self, command, day):
        if not self.enabled:
            raise OrganizationValidationError("resident founding is disabled")
        if command.get("target_generation_id") not in (None, self.service.generation_id):
            raise OrganizationValidationError("charter belongs to another generation")
        p = command["payload"]
        oid, number = p["organization_id"], p["agent_id"]
        self.service._person(number)
        row = self.store.get("charters", oid)
        if p["type"] == "found":
            if row or self.store.get("organizations", oid) or oid == "commands":
                raise OrganizationValidationError("charter identifier unavailable")
            if any(c["founder_id"] == number for c in self._open()):
                raise OrganizationValidationError("founder already has an open charter")
            row = {
                "organization_id": oid,
                "name": p["name"].strip(),
                "goal": p["goal"].strip(),
                "founder_id": number,
                "rule": p["rule"],
                "governance": {**self.service.governance.default, "mode": p["mode"]},
                "opened_day": day,
                "deadline": day + self.options.get("recruitment_days", 7),
                "minimum_members": self.options.get("minimum_members", 3),
                "status": "recruiting",
                "signers": [number],
                "history": [],
            }
            choice = "found"
        else:
            if not row or row["status"] != "recruiting" or day > row["deadline"]:
                raise OrganizationValidationError("charter is not recruiting")
            choice = p["choice"]
            if choice not in _choices(row, number):
                raise OrganizationValidationError("duplicate or invalid charter response")
            if choice == "join":
                row["signers"].append(number)
                row["signers"].sort()
            elif choice == "withdraw":
                row["signers"].remove(number)
                if row["founder_id"] == number:
                    row.update(status="cancelled", resolved_day=day)
        row["history"].append(
            {
                "agent_id": number,
                "choice": choice,
                "reason": p.get("reason", ""),
                "day": day,
                "actor": command["actor"],
                "command_id": command["command_id"],
            }
        )
        with self.store.atomic():
            return self._record(row, day)

    def resolve(self, day):
        for row in self._open():
            available = [i for i in row["signers"] if i in self.service.agents]
            if not self.enabled:
                status = "disabled"
            elif row["founder_id"] not in available:
                status = "founder_absent"
            elif day > row["deadline"]:
                status = "expired"
            elif len(available) >= row["minimum_members"]:
                status = "formed"
            elif day == row["deadline"]:
                status = "expired"
            else:
                continue
            with self.store.atomic():
                if status == "formed":
                    fields = {k: row[k] for k in ("organization_id", "name", "goal", "rule", "governance")}
                    command = {
                        "payload": {
                            **fields,
                            "kind": "community",
                            "leader_id": row["founder_id"],
                            "member_ids": available,
                        },
                        "actor": {
                            "source": "resident_charter",
                            "charter_id": row["organization_id"],
                            "founder_id": row["founder_id"],
                        },
                    }
                    self.service._create(command, day)
                    row["founding_members"] = available
                row.update(status=status, resolved_day=day)
                self._record(row, day)

    def perception(self, number):
        if not self.enabled:
            return ""
        lines = [
            "可以自愿发起邻里照护(care)或失业救助(relief)互助会，选择等额分配(equal_split)或困难优先(need_first)，"
            "由成员表决(member_vote)或发起人决定(leader)。不自动拨款。"
        ]
        for row in self._open():
            choices = _choices(row, number)
            if not choices:
                continue
            options = "已签署，可撤回(withdraw)" if "withdraw" in choices else "可加入(join)或拒绝(decline)"
            lines.append(
                f"倡议 {row['organization_id']} {row['name']}，目标{row['goal']}，发起人#{row['founder_id']}，"
                f"{row['rule']}，{row['governance']['mode']}，已签署{len(row['signers'])}/{row['minimum_members']}，"
                f"截止 Day {row['deadline']}。{options}。"
            )
        return "\n".join(lines)
