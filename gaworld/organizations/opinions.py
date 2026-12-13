"""Separate private responses, perceived majority and two public expressions."""

from __future__ import annotations

from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import OrganizationValidationError


def public_tally(responses, field):
    counts = {k: sum(r.get(field) == k for r in responses) for k in ("yes", "no", "silent")}
    return {**counts, "spoke": counts["yes"] + counts["no"], "missing": len(responses) - sum(counts.values())}


class Opinions(Institution):
    name = "opinions"
    tables = ("opinions",)
    requires_governance = False
    verbs = ("opinion", "express", "reconsider")

    def decide(self, org, p, command, day):
        oid = org["organization_id"]
        poll = self.store.get("opinions", oid)
        n = p["agent_id"]
        if (
            not poll
            or p["round_id"] != poll["opened"]
            or n not in poll["members"]
            or poll["phase"] != p["type"]
            or day != poll["deadline"]
        ):
            raise OrganizationValidationError("not in this round or phase")
        key = f"{oid}:{n}"
        row = self.store.get("private_opinions", key) or {"organization_id": oid, "agent_id": n}
        if p["type"] in row:
            raise OrganizationValidationError("duplicate opinion")
        if p["type"] == "opinion":
            row["opinion"] = {"position": p["position"], "expect": p["expect"]}
        else:
            row[p["type"]] = p["choice"]
        self.store.put("private_opinions", key, row)
        return {"phase": p["type"], "round_id": poll["opened"]}

    def settle(self, org, day):
        oid = org["organization_id"]
        poll = self.store.get("opinions", oid)
        if not poll:
            poll = {
                "organization_id": oid,
                "members": self.members(oid),
                "phase": "opinion",
                "opened": day,
                "rule": org["rule"],
                "feedback": self.options.get("feedback", False),
                "minimum": self.options.get("minimum", 3),
            }
        elif poll["phase"] == "complete":
            return
        elif day != poll["deadline"]:
            poll["phase"] = "interrupted"
            if poll.get("interrupted"):
                return
            poll["interrupted"] = True
        elif poll["phase"] == "opinion":
            poll["phase"] = "express"
        else:
            responses = [self.store.get("private_opinions", f"{oid}:{n}") or {} for n in poll["members"]]
            if poll["phase"] == "express":
                private = [r["opinion"] for r in responses if "opinion" in r]
                counts = {k: sum(r["position"] == k for r in private) for k in ("yes", "no")}
                majority = next((k for k in counts if counts[k] * 2 > len(responses)), None)
                released = len(private) >= poll["minimum"]
                poll.update(
                    phase="reconsider",
                    baseline=public_tally(responses, "express"),
                    answered=len(private),
                    majority=majority if released else None,
                    misjudged=sum(r["expect"] != majority for r in private if r["expect"] != "unknown")
                    if majority and released
                    else None,
                    estimated=sum(r["expect"] != "unknown" for r in private),
                    distribution=counts if released else None,
                )
            else:
                poll.update(
                    phase="complete",
                    followup=public_tally(responses, "reconsider"),
                    new_speakers=sum(
                        r.get("express") == "silent" and r.get("reconsider") in ("yes", "no")
                        for r in responses
                    ),
                )
        poll.update(day=day, deadline=day + 1)
        self.save("opinions", oid, poll)

    def choices(self, org, number):
        oid = org["organization_id"]
        poll = self.store.get("opinions", oid)
        if not poll or number not in poll["members"] or poll["phase"] not in self.verbs:
            return
        verb = poll["phase"]
        if any(p["type"] == verb for p in self.pending(number, oid)):
            return
        prefix = f"{verb}:{oid}:{poll['opened']}:"
        if verb == "opinion":
            for choice in ("yes", "no"):
                for estimate in ("yes", "no", "unknown"):
                    yield prefix + choice + ":" + estimate
        else:
            for choice in ("yes", "no", "silent"):
                yield prefix + choice

    def describe(self, org, number):
        oid = org["organization_id"]
        poll = self.store.get("opinions", oid)
        if not poll or number not in poll["members"] or poll["phase"] not in self.verbs:
            return ""
        question = f"是否支持{org['name']}保留调查开始时的规则{poll['rule']}？"
        if poll["phase"] == "opinion":
            return question + "请分别选择你的私下态度和你猜测的多数意见。"
        own = self.store.get("private_opinions", f"{oid}:{number}") or {}
        if "opinion" in own:
            question += "你私下的选择是" + ("赞成" if own["opinion"]["position"] == "yes" else "反对") + "。"
        if poll["phase"] == "reconsider":
            counts = poll["baseline"]
            question += f"上一轮公开表态有{counts['yes']}人赞成，{counts['no']}人反对。"
            if poll["feedback"] and poll.get("distribution"):
                tally = poll["distribution"]
                question += f"匿名汇总显示 {tally['yes']} 人赞成，{tally['no']} 人反对。"
        return question + "可以公开表态或保持沉默。"
