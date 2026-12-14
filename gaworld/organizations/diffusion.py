"""Voluntary disclosure of past decisions and traceable policy borrowing."""

from __future__ import annotations

from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import OrganizationValidationError


class Diffusion(Institution):
    name = "diffusion"
    tables = ("reports", "learning")
    verbs = ("publish_result", "learn")

    def _report(self, org):
        oid = org["organization_id"]
        last = self.store.get_meta("last_processed_day", 0)
        rows = [
            a
            for a in self.store.rows("applications", oid)
            if a.get("decided_day", last + 1) <= last and a.get("rule_version") == org["rule_version"]
        ]
        if not rows or any(r["as_of"] == last for r in self.store.rows("reports", oid)):
            return None
        return {
            "organization_id": oid,
            "as_of": last,
            "kind": org["kind"],
            "rule": org["rule"],
            "rule_version": org["rule_version"],
            "cap": org["rule_params"].get("max_award_cents"),
            "eligible": sum(bool(r.get("eligible")) for r in rows),
            "decided": len(rows),
            "covered": sum(r["status"] in ("paid", "hired") for r in rows),
            "aid_paid_cents": sum(r.get("paid_cents", 0) for r in rows),
        }

    def _visible(self, org, day):
        if not self.options.get("observe", True):
            return []
        return [
            r
            for r in self.store.rows("reports")
            if r["organization_id"] != org["organization_id"]
            and r["kind"] == org["kind"]
            and day - self.options.get("visible_days", 7) < r["day"] <= day
        ]

    def decide(self, org, p, command, day):
        oid, key = org["organization_id"], command["command_id"]
        if p["type"] == "publish_result":
            report = self._report(org)
            if org["leader_id"] != p["agent_id"] or not report:
                raise OrganizationValidationError("only the leader can publish a new completed result")
            report.update(report_id=key, day=day)
            return self.save("reports", key, report)
        r = next((r for r in self._visible(org, day - 1) if r["report_id"] == p["report_id"]), None)
        if not r or any(
            learned["report_id"] == p["report_id"] and learned["agent_id"] == p["agent_id"]
            for learned in self.store.rows("learning", oid)
        ):
            raise OrganizationValidationError("unknown, expired or previously considered report")
        row = {
            **p,
            "day": day,
            "source_id": r["organization_id"],
            "source_version": r["rule_version"],
            "learning_id": key,
            "status": "declined",
        }
        if p["choice"] != "decline":
            cap = r["cap"]
            if p["choice"] == "adapt":
                if cap is None or cap < 2:
                    raise OrganizationValidationError("adaptation requires a divisible aid cap")
                cap = cap // 2
            payload = {
                "type": "propose_rule",
                "organization_id": oid,
                "rule": r["rule"],
                "agent_id": p["agent_id"],
                "rule_params": {} if cap is None else {"max_award_cents": cap},
                "reason": f"参考公开记录 {r['report_id']}",
            }
            actor = {**(command["actor"] or {}), "report_id": r["report_id"], "learning_id": key}
            proposal = self.service.governance.apply({**command, "payload": payload, "actor": actor}, day)
            row.update(proposal_id=proposal["proposal_id"], status="open")
        return self.save("learning", key, row)

    def resolve(self, day):
        if not self.enabled:
            return
        for row in self.store.rows("learning"):
            if row["status"] not in ("open", "approved"):
                continue
            proposal = self.store.get("proposals", f"{row['organization_id']}:{row['proposal_id']}")
            if row["status"] != proposal["status"]:
                row.update(
                    status=proposal["status"],
                    updated_day=day,
                    execution_rule_version=proposal.get("execution_rule_version"),
                )
                self.save("learning", row["learning_id"], row)

    def choices(self, org, number):
        oid = org["organization_id"]
        pending = self.pending(number, oid)
        if (
            number == org["leader_id"]
            and not any(c["type"] == "publish_result" for c in pending)
            and self._report(org)
        ):
            yield f"publish_result:{oid}:public"
        seen = {r["report_id"] for r in self.store.rows("learning", oid) if r["agent_id"] == number}
        seen.update(r["report_id"] for r in pending if r["type"] == "learn")
        busy = any(p["status"] in ("approved", "open") for p in self.store.rows("proposals", oid))
        for r in self._visible(org, self.service.day):
            rid = r["report_id"]
            if rid in seen:
                continue
            yield f"learn:{oid}:{rid}:decline"
            if not busy:
                if org["rule"] != r["rule"] or (
                    r["cap"] is not None and org["rule_params"].get("max_award_cents") != r["cap"]
                ):
                    yield f"learn:{oid}:{rid}:copy"
                if r["cap"] and r["cap"] >= 2:
                    yield f"learn:{oid}:{rid}:adapt"

    def describe(self, org, number):
        return "\n".join(
            f"同类组织{r['organization_id']}公开记录{r['report_id']}，截至第{r['as_of']}天，"
            f"规则{r['rule']}，符合条件{r['eligible']}件，获助或获聘{r['covered']}件。"
            + (f"资助上限{r['cap']}分，改编时减半。" if r["cap"] is not None else "")
            for r in self._visible(org, self.service.day)
        )
