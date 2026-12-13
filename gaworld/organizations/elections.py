"""Term elections and constructive no-confidence votes with rule commitments."""

from __future__ import annotations

from collections import Counter

from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import RULES, OrganizationValidationError

LABELS = {
    "equal_split": "等额分配",
    "need_first": "困难优先",
    "skill_first": "技能匹配优先",
    "lottery": "抽签招聘",
}


class Elections(Institution):
    name = "elections"
    tables = ("terms",)
    verbs = ("stand", "elect", "recall", "confidence")

    def current(self, oid):
        rows = self.store.rows("terms", oid)
        return rows[-1] if rows and rows[-1]["outcome"] == "open" else None

    def record(self, row, day):
        row["day"] = day
        return self.save("terms", f"{row['organization_id']}:{row['term']}", row, "term")

    def start(self, org, day, number, promise=None):
        oid = org["organization_id"]
        end = day + self.options.get("term_days", 30) - 1
        self.record(
            {
                "organization_id": oid,
                "term": number,
                "leader_id": org["leader_id"],
                "leader_version": org["leader_version"],
                "start": day,
                "end": end,
                "nomination_end": end - self.options.get("voting_days", 3),
                "electorate": self.members(oid),
                "candidates": [],
                "votes": {},
                "outcome": "open",
                "promise": promise,
                "promise_status": "pending" if promise else None,
                "initial_rule_version": org["rule_version"],
                "recall": None,
            },
            day,
        )

    def decide(self, org, p, command, day):
        oid, n, verb = org["organization_id"], p["agent_id"], p["type"]
        row = self.current(oid)
        if (
            not row
            or row["term"] != p["term"]
            or row["leader_version"] != org["leader_version"]
            or n not in row["electorate"]
            or not row["start"] <= day <= row["end"]
        ):
            raise OrganizationValidationError("stale term or ineligible voter")
        recall = row["recall"]
        if verb in ("stand", "recall"):
            if day > row["nomination_end"] or p["rule"] not in RULES[org["kind"]]:
                raise OrganizationValidationError("invalid campaign period or promise")
            if verb == "stand":
                if any(c["agent_id"] == n for c in row["candidates"]):
                    raise OrganizationValidationError("already running")
                row["candidates"].append({"agent_id": n, "rule": p["rule"]})
            else:
                if n == org["leader_id"] or recall:
                    raise OrganizationValidationError("invalid recall challenger")
                row["recall"] = {
                    "challenger": n,
                    "rule": p["rule"],
                    "opened": day,
                    "deadline": day + self.options.get("voting_days", 3),
                    "votes": {},
                    "passed": None,
                }
        elif verb == "confidence":
            if (
                not recall
                or recall["passed"] is not None
                or not recall["opened"] < day <= recall["deadline"]
                or str(n) in recall["votes"]
            ):
                raise OrganizationValidationError("closed or duplicate recall vote")
            recall["votes"][str(n)] = p["choice"]
        else:
            if (
                day <= row["nomination_end"]
                or str(n) in row["votes"]
                or not any(c["agent_id"] == p["candidate_id"] for c in row["candidates"])
                or p["candidate_id"] not in self.members(oid)
            ):
                raise OrganizationValidationError("closed or duplicate election vote or invalid candidate")
            row["votes"][str(n)] = p["candidate_id"]
        self.record(row, day)
        return {"term": row["term"], "agent_id": n, "action": verb}

    def resolve(self, day):
        eligible = {org["organization_id"]: org for org in self.organizations()}
        for row in self.store.rows("terms"):
            if row["outcome"] != "open":
                continue
            org = eligible.get(row["organization_id"])
            if not org or org["leader_version"] != row["leader_version"]:
                row.update(outcome="superseded", closed_day=day)
                if row["promise_status"] == "pending":
                    row["promise_status"] = "interrupted"
                self.record(row, day)
        for org in eligible.values():
            self.settle(org, day)

    def settle(self, org, day):
        oid = org["organization_id"]
        row = self.current(oid)
        if not row:
            self.start(org, day, len(self.store.rows("terms", oid)) + 1)
            return
        if day < row["start"]:
            return
        if row["promise_status"] == "pending" and org["rule"] == row["promise"]:
            row.update(promise_status="fulfilled", fulfilled_day=day, fulfilled_version=org["rule_version"])
            self.record(row, day)
        recall = row["recall"]
        voters = row["electorate"]
        winner = None
        promise = None
        members = self.members(oid)
        if recall and recall["passed"] is None and day >= recall["deadline"]:
            recall["passed"] = recall["challenger"] in members and list(recall["votes"].values()).count(
                "remove"
            ) * 2 > len(voters)
            if recall["passed"]:
                winner = recall["challenger"]
                promise = recall["rule"]
                row["outcome"] = "recalled"
            self.record(row, day)
        if winner is None:
            if day < row["end"]:
                return
            counts = Counter(row["votes"].values())
            candidates = [
                c
                for c in row["candidates"]
                if c["agent_id"] in members and counts[c["agent_id"]] * 2 > len(voters)
            ]
            if candidates:
                winner = candidates[0]["agent_id"]
                promise = candidates[0]["rule"]
                row["outcome"] = "elected"
            else:
                row["outcome"] = "no_majority"
        if row["promise_status"] == "pending":
            row["promise_status"] = "unfulfilled"
        with self.store.atomic():
            if winner is not None:
                self.service._apply_command(
                    {"payload": {"type": "handover", "organization_id": oid, "leader_id": winner}}, day
                )
                org = self.service._organization(oid)
            row.update(closed_day=day, successor_id=org["leader_id"])
            self.record(row, day)
            self.start(org, day + 1, row["term"] + 1, promise)

    def choices(self, org, number):
        oid = org["organization_id"]
        row = self.current(oid)
        if not row or number not in row["electorate"]:
            return
        day = self.service.day + 1
        term = row["term"]
        pending = {p["type"] for p in self.pending(number, oid) if p.get("term") == term}
        recall = row["recall"]
        if day <= row["nomination_end"]:
            for rule in sorted(RULES[org["kind"]]):
                if "stand" not in pending and not any(c["agent_id"] == number for c in row["candidates"]):
                    yield f"stand:{oid}:{term}:{rule}"
                if "recall" not in pending and not recall and org["leader_id"] != number:
                    yield f"recall:{oid}:{term}:{rule}"
        elif "elect" not in pending and str(number) not in row["votes"]:
            for c in row["candidates"]:
                if c["agent_id"] in self.members(oid):
                    yield f"elect:{oid}:{term}:{c['agent_id']}"
        if (
            recall
            and recall["passed"] is None
            and str(number) not in recall["votes"]
            and "confidence" not in pending
        ):
            for choice in ("remove", "retain"):
                yield f"confidence:{oid}:{term}:{choice}"

    def describe(self, org, number):
        row = self.current(org["organization_id"])
        if not row:
            return ""
        lines = [f"{org['name']}第{row['term']}届，任期至第{row['end']}天。"]
        for c in row["candidates"]:
            lines.append(f"候选人#{c['agent_id']}承诺实行{LABELS[c['rule']]}。")
        recall = row["recall"]
        if recall and recall["passed"] is None:
            lines.append(f"不信任案拟由#{recall['challenger']}接任，承诺{LABELS[recall['rule']]}。")
        if row["promise"]:
            lines.append(f"现任负责人承诺{LABELS[row['promise']]}。")
        return "".join(lines)
