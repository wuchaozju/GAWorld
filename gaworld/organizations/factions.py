"""Voluntary issue coalitions. Ballots always belong to individuals."""

from __future__ import annotations

from gaworld.organizations.governance import tally
from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import RULES, OrganizationValidationError


class Factions(Institution):
    name = "factions"
    tables = ("factions",)
    verbs = ("organize", "invite", "align")

    def active(self, oid):
        members = set(self.members(oid))
        for row in self.store.rows("factions", oid):
            if row["status"] == "active" and row["founder"] in members:
                yield row

    def affiliation(self, oid, number, rule):
        return next((r for r in self.active(oid) if r["rule"] == rule and number in r["members"]), None)

    def decide(self, org, p, command, day):
        oid = org["organization_id"]
        n = p["agent_id"]
        if p["type"] == "organize":
            if p["rule"] not in RULES[org["kind"]] or self.affiliation(oid, n, p["rule"]):
                raise OrganizationValidationError("invalid issue or already affiliated")
            row = {
                "organization_id": oid,
                "faction_id": command["command_id"],
                "founder": n,
                "rule": p["rule"],
                "stance": p["choice"],
                "members": [n],
                "invited": [],
                "status": "active",
                "opened_day": day,
            }
        else:
            row = next((r for r in self.active(oid) if r["faction_id"] == p["faction_id"]), None)
            if row is None:
                raise OrganizationValidationError("no active issue coalition")
            if p["type"] == "invite":
                other = p["invitee_id"]
                if (
                    row["founder"] != n
                    or other not in self.members(oid)
                    or other in row["members"] + row["invited"]
                ):
                    raise OrganizationValidationError("invalid invitation")
                row["invited"].append(other)
            elif p["choice"] == "leave":
                if n not in row["members"]:
                    raise OrganizationValidationError("not affiliated")
                row["members"].remove(n)
                if n == row["founder"]:
                    row.update(status="dissolved", members=[], invited=[])
            else:
                if n not in row["invited"]:
                    raise OrganizationValidationError("no invitation")
                row["invited"].remove(n)
                if p["choice"] == "join":
                    if self.affiliation(oid, n, row["rule"]):
                        raise OrganizationValidationError("already affiliated on this issue")
                    row["members"].append(n)
        row.update(day=day, last_action=p["type"], actor_id=n)
        return self.save("factions", row["faction_id"], row)

    def settle(self, org, day):
        oid = org["organization_id"]
        current = set(self.members(oid))
        for row in self.store.rows("factions", oid):
            if row["status"] != "active":
                continue
            if row["founder"] not in current:
                row.update(status="dissolved", members=[], invited=[])
            elif set(row["members"] + row["invited"]) <= current:
                continue
            else:
                for key in ("members", "invited"):
                    row[key] = [n for n in row[key] if n in current]
            row.update(day=day, last_action="membership_change", actor_id=None)
            self.save("factions", row["faction_id"], row)

    def annotate(self, proposal, ballot):
        if not self.enabled or proposal["policy"]["mode"] != "member_vote":
            return
        row = self.affiliation(proposal["organization_id"], ballot["agent_id"], proposal["after"]["rule"])
        if row:
            ballot.update(
                faction_id=row["faction_id"],
                recommendation=row["stance"],
                faction_members=sorted(set(row["members"]) & set(proposal["electorate"])),
            )

    def report(self, proposal, ballots):
        groups = sorted({b["faction_id"] for b in ballots if "faction_id" in b})
        for fid in groups:
            bloc = [b for b in ballots if b.get("faction_id") == fid]
            members = sorted({n for b in bloc for n in b["faction_members"]})
            aligned = [b for b in bloc if b["choice"] == b["recommendation"]]
            without = tally(
                proposal["policy"], proposal["electorate"], [b for b in ballots if b not in aligned]
            )
            minority = len(members) * 2 < len(proposal["electorate"])
            pivotal = (
                len(members) > 1
                and len(aligned) > 1
                and proposal["decision_outcome"] in ("approved", "rejected")
                and (proposal["decision_outcome"] == "approved") != (without["status"] == "approved")
            )
            proposal.setdefault("factions", []).append(
                {
                    "faction_id": fid,
                    "members": members,
                    "voted": len(bloc),
                    "aligned": len(aligned),
                    "minority": minority,
                    "pivotal": pivotal,
                    "without_aligned": without,
                }
            )

    def choices(self, org, number):
        oid = org["organization_id"]
        pending = self.pending(number, oid)
        for rule in sorted(RULES[org["kind"]]):
            if not self.affiliation(oid, number, rule) and not any(
                p["type"] == "organize" and p["rule"] == rule for p in pending
            ):
                for stance in ("yes", "no"):
                    yield f"organize:{oid}:{rule}:{stance}"
        for r in self.active(oid):
            fid = r["faction_id"]
            if any(p.get("faction_id") == fid for p in pending):
                continue
            if number == r["founder"]:
                for n in self.members(oid):
                    if n not in r["members"] + r["invited"]:
                        yield f"invite:{oid}:{fid}:{n}"
            if number in r["members"]:
                yield f"align:{oid}:{fid}:leave"
            if number in r["invited"]:
                yield f"align:{oid}:{fid}:join"
                yield f"align:{oid}:{fid}:decline"

    def describe(self, org, number):
        lines = []
        for r in self.active(org["organization_id"]):
            if number in r["members"] + r["invited"]:
                status = "你所属的" if number in r["members"] else "邀请你加入的"
                stance = "赞成" if r["stance"] == "yes" else "反对"
                lines.append(f"{status}联盟{r['faction_id']}对{r['rule']}建议{stance}。你仍可独立投票。")
        return "".join(lines)
