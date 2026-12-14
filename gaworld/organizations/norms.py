"""A shared room. Distinguish repeated behaviour from public reinforcement."""

from __future__ import annotations

from gaworld.organizations.institutions import Institution
from gaworld.organizations.schemas import OrganizationValidationError

ACTS = ("practice", "imitate")
LABELS = {"tidy": "收拾公共空间", "mess": "留下杂物"}


class Norms(Institution):
    name = "norms"
    tables = ("practices", "norms_daily")
    verbs = (*ACTS, "praise", "remind")
    requires_governance = False

    def _recent(self, oid, day):
        start = day - self.options.get("window_days", 3)
        return [r for r in self.store.rows("practices", oid) if start < r["day"] <= day]

    def _visible(self, oid, number, day):
        if not self.options.get("observe", True):
            return []
        my_join = self.store.get("members", f"{oid}:{number}")["joined_day"]
        return [
            r
            for r in self._recent(oid, day)
            if r["type"] in ACTS and r["agent_id"] != number and r["day"] >= my_join
        ]

    def decide(self, org, p, command, day):
        oid = org["organization_id"]
        actor, verb = p["agent_id"], p["type"]
        prior = [r for r in self._recent(oid, day) if r["agent_id"] == actor]
        if verb in ACTS and any(r["type"] in ACTS and r["day"] == day for r in prior):
            raise OrganizationValidationError("one room action per person per day")
        row = {**p, "day": day, "actor": command["actor"], "event_id": command["command_id"]}
        if verb != "practice":
            source = next(
                (r for r in self._visible(oid, actor, day - 1) if r["event_id"] == p["event_id"]), None
            )
            if not source:
                raise OrganizationValidationError("no matching prior observation")
            if verb != "imitate" and (
                not self.options.get("feedback", True)
                or any(
                    r.get("source_id") == p["event_id"] and r["type"] not in ACTS
                    for r in self.store.rows("practices", oid)
                    if r["agent_id"] == actor
                )
            ):
                raise OrganizationValidationError("feedback disabled or already given")
            row.update(source_id=p["event_id"], target_id=source["agent_id"], choice=source["choice"])
        return self.save("practices", row["event_id"], row)

    def settle(self, org, day):
        oid = org["organization_id"]
        previous = self.store.get("norms_daily", f"{oid}:{day - 1}") or {}
        members = self.members(oid)
        active = {
            m["agent_id"]: m["joined_day"] for m in self.store.rows("members", oid) if m["left_day"] is None
        }
        rows = [
            r for r in self._recent(oid, day) if r["agent_id"] in active and r["day"] >= active[r["agent_id"]]
        ]
        acts = [r for r in rows if r["type"] in ACTS]
        last = {r["agent_id"]: r["choice"] for r in acts}
        counts = {k: sum(v == k for v in last.values()) for k in LABELS}
        backing = {k: set() for k in LABELS}
        for row in rows:
            if (
                not self.options.get("observe", True)
                or not self.options.get("feedback", True)
                or row["type"] in ACTS
                or row["target_id"] not in members
            ):
                continue
            choice = row["choice"]
            if row["type"] == "remind":
                choice = "mess" if choice == "tidy" else "tidy"
            backing[choice].add(row["agent_id"])
        norm = next(
            (
                k
                for k in LABELS
                if counts[k] >= 2
                and counts[k] * 100 >= len(members) * self.options.get("threshold_percent", 67)
                and len(backing[k]) > len(backing["mess" if k == "tidy" else "tidy"])
            ),
            None,
        )
        old = previous.get("norm")
        transition = (
            ("none" if not old else "lost")
            if norm is None
            else ("sustained" if norm == old else ("changed" if old else "formed"))
        )
        today = [r for r in acts if r["day"] == day]
        litter = max(0, previous.get("litter", 0) + sum(1 if r["choice"] == "mess" else -1 for r in today))
        self.save(
            "norms_daily",
            f"{oid}:{day}",
            {
                "organization_id": oid,
                "day": day,
                **counts,
                "members": members,
                "silent": len(members) - len(last),
                "backing": {k: sorted(ids) for k, ids in backing.items()},
                "norm": norm,
                "transition": transition,
                "litter": litter,
                "imitations": sum(r["type"] == "imitate" for r in rows),
                "observation_enabled": self.options.get("observe", True),
                "feedback_enabled": self.options.get("feedback", True),
            },
        )

    def choices(self, org, number):
        oid = org["organization_id"]
        pending = self.pending(number, oid)
        free = not any(p["type"] in ACTS for p in pending)
        if free:
            for k in LABELS:
                yield f"practice:{oid}:{k}"
        responded = {
            r["source_id"]
            for r in self._recent(oid, self.service.day)
            if r["type"] not in ACTS and r["agent_id"] == number
        }
        responded.update(p["event_id"] for p in pending if p["type"] in ("praise", "remind"))
        for r in self._visible(oid, number, self.service.day)[-4:]:
            eid = r["event_id"]
            if free:
                yield f"imitate:{oid}:{eid}"
            if self.options.get("feedback", True) and eid not in responded:
                yield f"praise:{oid}:{eid}"
                yield f"remind:{oid}:{eid}"

    def describe(self, org, number):
        oid = org["organization_id"]
        lines = [f"{org['name']}公共空间可收拾（tidy）或留下杂物（mess）。"]
        if self.options.get("observe", True):
            for r in self._visible(oid, number, self.service.day)[-4:]:
                lines.append(f"你看到#{r['agent_id']}{LABELS[r['choice']]}（{r['event_id']}）。")
            if self.options.get("feedback", True):
                for r in self._recent(oid, self.service.day):
                    if r["type"] not in ACTS and r["target_id"] == number:
                        reaction = "赞许了" if r["type"] == "praise" else "提醒你重新考虑"
                        lines.append(f"#{r['agent_id']}{reaction}你之前的做法（{LABELS[r['choice']]}）。")
        return "".join(lines)
