"""Member issues compete for a fixed number of daily display slots."""

from __future__ import annotations

import hashlib

from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import RULES, OrganizationValidationError


class Agenda(Institution):
    name = "agenda"
    tables = ("issues", "exposures")
    verbs = ("raise_issue", "endorse", "reply_issue")

    def visible(self, oid, number, day):
        exposure = self.store.get("exposures", f"{oid}:{day}")
        if exposure and number in exposure["audience"]:
            for key in exposure["shown"]:
                row = self.store.get("issues", key)
                if row["status"] == "open":
                    yield row

    def decide(self, org, p, command, day):
        oid, n = org["organization_id"], p["agent_id"]
        if p["type"] == "raise_issue":
            if p["rule"] not in RULES[org["kind"]] or p["rule"] == org["rule"]:
                raise OrganizationValidationError("choose another applicable rule")
            all_rows = self.store.rows("issues", oid)
            if any(r["author"] == n and r["status"] == "open" for r in all_rows):
                raise OrganizationValidationError("one open issue per author")
            row = {
                "organization_id": oid,
                "issue_id": command["command_id"],
                "author": n,
                "rule": p["rule"],
                "reason": p.get("reason", ""),
                "signers": [n],
                "response": None,
                "opened": day,
                "deadline": day + self.options.get("days", 7),
                "status": "open",
                "version": org["rule_version"],
                "sequence": len(all_rows) + 1,
                "required": max(2, (len(self.members(oid)) + 1) // 2),
            }
        else:
            row = next((r for r in self.visible(oid, n, day - 1) if r["issue_id"] == p["issue_id"]), None)
            if not row or day > row["deadline"] or row["version"] != org["rule_version"]:
                raise OrganizationValidationError("issue unavailable")
            if p["type"] == "endorse":
                if n in row["signers"]:
                    raise OrganizationValidationError("duplicate supporter")
                row["signers"].append(n)
            else:
                if n != org["leader_id"] or row["response"]:
                    raise OrganizationValidationError("one response from the leader")
                row.update(response=p["choice"], respondent=n, response_day=day)
        row["day"] = day
        return self.save("issues", row["issue_id"], row)

    def settle(self, org, day):
        oid = org["organization_id"]
        members = self.members(oid)
        issues = sorted(self.store.rows("issues", oid), key=lambda r: r["sequence"])
        active = []
        for row in issues:
            if row["status"] != "open":
                continue
            if row["version"] != org["rule_version"] or row["author"] not in members:
                row["status"] = "invalidated"
            elif (
                day <= row["deadline"]
                and len(set(row["signers"]) & set(members)) >= row["required"]
                and row["author"] in self.service.agents
            ):
                key = row["issue_id"]
                token = hashlib.sha256(("issue:" + key).encode()).hexdigest()
                payload = {
                    "type": "propose_rule",
                    "organization_id": oid,
                    "agent_id": row["author"],
                    "rule": row["rule"],
                    "reason": row["reason"],
                }
                if not any(p["status"] in ("open", "approved") for p in self.store.rows("proposals", oid)):
                    try:
                        proposal = self.service.governance.apply(
                            {
                                "command_id": token,
                                "payload": payload,
                                "actor": {"source": "petition", "issue_id": key},
                            },
                            day,
                        )
                    except OrganizationValidationError as exc:
                        row.update(status="failed", failure=str(exc))
                    else:
                        row.update(status="submitted", proposal_id=proposal["proposal_id"])
            if row["status"] == "open" and day >= row["deadline"]:
                row["status"] = "expired"
            if row["status"] == "open":
                active.append(row)
            else:
                row["day"] = day
                self.save("issues", row["issue_id"], row)
        ranking = self.options.get("ranking", "fifo")
        if ranking == "recent":
            active.reverse()
        elif ranking == "support":
            active.sort(key=lambda r: -len(set(r["signers"]) & set(members)))
        slots = self.options.get("slots", 2)
        self.save(
            "exposures",
            f"{oid}:{day}",
            {
                "organization_id": oid,
                "day": day,
                "ranking": ranking,
                "slots": slots,
                "shown": [r["issue_id"] for r in active[:slots]],
                "eligible": [r["issue_id"] for r in active],
                "audience": [n for n in members if n in self.service.agents],
                "silent": sorted(set(members) - {r["author"] for r in issues}),
            },
        )

    def choices(self, org, number):
        oid = org["organization_id"]
        pending = self.pending(number, oid)
        if not any(p["type"] == "raise_issue" for p in pending) and not any(
            r["author"] == number and r["status"] == "open" for r in self.store.rows("issues", oid)
        ):
            for rule in sorted(RULES[org["kind"]] - {org["rule"]}):
                yield f"raise_issue:{oid}:{rule}"
        for row in self.visible(oid, number, self.service.day):
            key = row["issue_id"]
            if number not in row["signers"] and not any(
                p.get("issue_id") == key and p["type"] == "endorse" for p in pending
            ):
                yield f"endorse:{oid}:{key}"
            if (
                number == org["leader_id"]
                and not row["response"]
                and not any(p.get("issue_id") == key and p["type"] == "reply_issue" for p in pending)
            ):
                for choice in ("consider", "oppose"):
                    yield f"reply_issue:{oid}:{key}:{choice}"

    def describe(self, org, number):
        return "\n".join(
            f"议题{r['issue_id']}，#{r['author']}建议{r['rule']}，{r['reason']}。已有{len(r['signers'])}人支持，达到{r['required']}人可提案。"
            for r in self.visible(org["organization_id"], number, self.service.day)
        )
