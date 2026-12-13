"""Read day archives with generation checks and retain source fingerprints."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


class Archives:
    def __init__(self, root):
        self.root = Path(root)
        self.sources = {}
        self.gaps = []
        self.days = sorted(
            int(p.name[4:]) for p in self.root.glob("day-*") if p.is_dir() and p.name[4:].isdigit()
        )
        if not self.days:
            raise ValueError("选择包含 day-N 子目录的世代目录")
        self.generation = None

    def read(self, day, stem="snapshot", required=True):
        path = self.root / f"day-{day}" / f"{stem}.json"
        if not required and not path.exists():
            self.gaps.append(f"missing {stem} day {day}")
            return None
        raw = path.read_bytes()
        self.sources[str(path)] = hashlib.sha256(raw).hexdigest()
        doc = json.loads(raw)
        generation = doc["generation_id"]
        if (
            not generation
            or generation != (self.generation or generation)
            or doc["day"] != day
            or (stem == "snapshot" and (doc.get("last_processed_day") != day or doc.get("recovery_required")))
        ):
            raise ValueError("世代不一致或快照未完成")
        self.generation = generation
        return doc

    def wrap(self, data):
        return {**data, "generation_id": self.generation, "source_sha256": self.sources, "gaps": self.gaps}


def selected(doc, oid):
    return next((o for o in doc["organizations"] if o["organization_id"] == oid), None) if doc else None


def trace(root, oid, day):
    archive = Archives(root)
    state = archive.read(day)
    org = selected(state, oid)
    if not org:
        raise ValueError("当天没有该组织")
    current = selected(archive.read(day, "metrics"), oid)
    prior = selected(archive.read(day - 1, "metrics", False), oid) if day > 1 else None
    if not prior:
        archive.gaps.append("no previous organization metrics")
    change = {
        k: current[k] - prior[k] if prior else None
        for k in (
            "aid_paid_cents",
            "hires",
            "balance_cents",
            "wage_paid_cents",
            "arrears_cents",
            "applications",
        )
    }
    tx = {t["transaction_id"]: t for t in org["transactions"] if t["day"] == day}
    proposals = {p["proposal_id"]: p for p in org.get("proposals", [])}
    versions = {r["version"]: r for r in org["rules"]}
    decisions = []
    for a in org["applications"]:
        if a.get("decided_day") != day:
            continue
        key = a["application_id"]
        rule = versions.get(a["rule_version"])
        if not rule or rule["effective_day"] > day:
            archive.gaps.append(f"missing active rule {key}")
        pid = ((rule or {}).get("modified_by") or {}).get("proposal_id")
        proposal = proposals.get(pid)
        if pid and (
            not proposal or proposal.get("status") != "executed" or proposal.get("execution_day", day) > day
        ):
            archive.gaps.append(f"unverified execution {pid}")
        tid = hashlib.sha256(f"{archive.generation}:{a['batch_id']}:{key}:aid".encode()).hexdigest()
        payment = tx.get(tid, {})
        receipt = payment.get("receipt")
        if a.get("paid_cents") and (
            payment.get("stage") != "committed"
            or not receipt
            or receipt.get("paid_cents") != a["paid_cents"]
            or receipt.get("agent_id") != a["agent_id"]
            or receipt.get("transaction_id") != tid
        ):
            archive.gaps.append(f"unverified receipt {key}")
            receipt = None
        actor = (proposal or {}).get("actor") or {}
        evidence = []
        for field, table in (("report_id", "reports"), ("issue_id", "issues")):
            if ref := actor.get(field):
                found = next(
                    (r for o in state["organizations"] for r in o.get(table, []) if r[field] == ref), None
                )
                if not found:
                    archive.gaps.append(f"missing {table} {ref}")
                else:
                    evidence.append(found)
        decisions.append(
            {
                "agent_id": a["agent_id"],
                "application_id": key,
                "day": day,
                "submitted_day": a["submitted_day"],
                "status": a["status"],
                "reason": a.get("reason"),
                "version": a["rule_version"],
                "proposal_id": pid,
                "decision_rule": rule,
                "proposal": proposal,
                "voters": sorted(b["agent_id"] for b in org.get("ballots", []) if b["proposal_id"] == pid),
                "information": evidence,
                "receipt": receipt,
            }
        )
    if prior and change["aid_paid_cents"] != sum(
        (d["receipt"] or {}).get("paid_cents", 0) for d in decisions
    ):
        archive.gaps.append("aid change not fully accounted for")
    return archive.wrap(
        {
            "organization_id": oid,
            "day": day,
            "evidence": "record_linkage",
            "change": change,
            "decisions": decisions,
            "transactions": list(tx.values()),
            "policy_cases": [r for r in org.get("grants", []) if r["day"] == day],
            "note": "只表示可核对的记录关联。相同日期内不推断未记录的先后关系。",
        }
    )


def evolution(root):
    archive = Archives(root)
    events, edges, days = [], [], []
    previous = {}
    for day in range(archive.days[0], archive.days[-1] + 1):
        snapshot = archive.read(day, required=False)
        if not snapshot:
            previous = {}
            continue
        now = {o["organization_id"]: o for o in snapshot["organizations"]}
        days.append(
            {
                "day": day,
                "organizations": [
                    {
                        k: o.get(k)
                        for k in (
                            "organization_id",
                            "status",
                            "rule",
                            "rule_version",
                            "leader_id",
                            "balance_cents",
                            "parent_id",
                            "successor_id",
                        )
                    }
                    for o in now.values()
                ],
            }
        )
        for oid, org in now.items():
            prior = previous.get(oid)

            def record(kind, oid=oid, day=day, **payload):
                events.append({"day": day, "organization_id": oid, "type": kind, **payload})

            if not prior:
                record(
                    "created" if org["created_day"] == day else "first_observed", leader_id=org["leader_id"]
                )
            elif prior["leader_id"] != org["leader_id"]:
                record("leader", before=prior["leader_id"], after=org["leader_id"])
            for rule in org["rules"]:
                if rule["effective_day"] == day and rule["version"] > 1:
                    record("rule", rule=rule["name"], version=rule["version"], source=rule["modified_by"])
            if org.get("closed_day") == day:
                record("closed", reason=org.get("close_reason"))
            for a in org.get("agreements", []):
                if a["organization_id"] != oid or a["status"] != "executed" or a["resolved_day"] != day:
                    continue
                op = a["operation"]
                dest = a.get("target_id")
                record(op, target=dest, agreement_id=a["agreement_id"])
                if op not in ("split", "merge", "dissolve"):
                    continue
                target = now.get(dest, {})
                verified = {
                    "split": target.get("parent_id") == oid and dest in org.get("branch_ids", []),
                    "merge": org.get("successor_id") == dest and oid in target.get("predecessor_ids", []),
                    "dissolve": org.get("retired_by") == a["agreement_id"],
                }[op]
                for party, direction in [(org, "out"), *([(target, "in")] if dest else [])]:
                    tid = f"agreement:{a['agreement_id']}:{direction}"
                    verified = verified and any(
                        t["transaction_id"] == tid
                        and t["stage"] == "committed"
                        and t["paid_cents"] == a["settled_cents"]
                        for t in party.get("transactions", [])
                    )
                if not verified:
                    archive.gaps.append(f"unverified succession {a['agreement_id']}")
                edges.append(
                    {
                        "day": day,
                        "organization_id": oid,
                        "target": dest,
                        "operation": op,
                        "agreement_id": a["agreement_id"],
                        "settled_cents": a["settled_cents"],
                        "verified": verified,
                    }
                )
        previous = now
    return archive.wrap({"days": days, "timeline": events, "lineage": edges, "resolution": "daily_close"})
