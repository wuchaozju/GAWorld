"""Reconcile resident choices, command receipts, daily archives and the final SQLite ledger."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from gaworld.research.society.emergence import indicators
from gaworld.research.society.intent_check import question
from gaworld.research.society.natural import INSTRUCTION, read, write
from gaworld.research.society.records import Archives


def category(action):
    if not action:
        return "silent"
    prefix, verb, _, value = action.split(":", 3)
    if prefix != "org":
        raise ValueError("unrecognized action")
    if verb in ("offer", "charter"):
        return verb + "." + value.split(":")[0]
    return verb


def verified_days(root, days):
    generation = read(root / "day-1.json")["generation_id"]
    history = Archives(root / "organizations" / "generations" / generation)
    states = []
    for day in range(1, days + 2):
        data = read(root / f"day-{day}.json")
        snapshot = history.read(day)
        governance = history.read(day, "governance")
        if (
            any(
                snapshot[k] != data[k]
                for k in ("day", "last_processed_day", "generation_id", "organizations", "recovery_required")
            )
            or governance["charters"] != data["charters"]
        ):
            raise ValueError(f"mismatched archive on day {day}")
        states.append(data)
    if states[0]["organizations"] or states[0]["charters"]:
        raise ValueError("organizations or charters already existed")
    final = states[-1]
    db = (root / "memory" / "organizations.sqlite").resolve().as_uri()
    with closing(sqlite3.connect(db + "?mode=ro", uri=True)) as con:
        rows = con.execute("SELECT data FROM commands ORDER BY rowid")
        if [json.loads(c[0]) for c in rows] != final["commands"]:
            raise ValueError("mismatched command ledger")
        rows = con.execute("SELECT data FROM charters WHERE generation=? ORDER BY rowid", (generation,))
        if [json.loads(c[0]) for c in rows] != final["charters"]:
            raise ValueError("mismatched charter ledger")
    return states


def receipts(root, residents, days, states, *, opt_in=False):
    generation = states[0]["generation_id"]
    index = {}
    for c in states[-1]["commands"]:
        actor = c["actor"]
        if actor["source"] == "organization_governance" and c["type"] == "set_rule":
            continue
        key = actor.get("day"), actor.get("agent_id")
        if actor["source"] != "resident" or key in index:
            raise ValueError("unexpected or duplicate command")
        index[key] = c
    rows = []
    opportunities = Counter()
    for day in range(1, days + 1):
        for n in residents:
            call = read(root / "calls" / f"{day:04}-{n:04}.json")
            response = json.loads(call["response"])
            action = response["selected_action"]
            menu = call["menu"]
            if (call["day"], call["agent_id"]) != (day, n) or action not in ["", *menu]:
                raise ValueError("missing or invalid choice")
            consent = None
            if opt_in:
                probe = call["intent"]
                consent = json.loads(probe["response"])["participate"]
                if (
                    type(consent) is not bool
                    or probe["reused"] != (day == 1)
                    or probe["prompt"] != question(call["prompt"], menu, INSTRUCTION)
                    or (not consent and action)
                ):
                    raise ValueError("intent does not match action or context")
            elif "intent" in call:
                raise ValueError("unexpected intent record")
            opportunities.update({category(a) for a in menu})
            command = index.pop((day, n), None)
            if command:
                token = hashlib.sha256(f"{generation}:{n}:{day}:fast_forward:{action}".encode()).hexdigest()
                if (
                    not action
                    or command["command_id"] != token
                    or command["payload"]["agent_id"] != n
                    or [command["type"], command["organization_id"]] != action.split(":")[1:3]
                    or command.get("applied_day") != day + 1
                ):
                    raise ValueError("command does not match resident choice")
            rows.append(
                {
                    "day": day,
                    "agent_id": n,
                    "consent": consent,
                    "choice": category(action),
                    "action": action,
                    "status": command["status"] if command else ("not_queued" if action else "silent"),
                    "reason": (command["result"] or {}).get("reason", "") if command else "",
                    "command_id": command["command_id"] if command else "",
                    "applied_day": command["applied_day"] if command else None,
                    "brief": response["brief"],
                    "memory": response.get("memory", ""),
                    "input_tokens": call.get("prompt_eval_count"),
                    "output_tokens": call.get("eval_count"),
                    "intent_input_tokens": call.get("intent", {}).get("prompt_eval_count"),
                    "intent_output_tokens": call.get("intent", {}).get("eval_count"),
                }
            )
    if index:
        raise ValueError("command outside the study")
    return rows, opportunities


def daily(state):
    day = state["day"]
    active = [o for o in state["organizations"] if o["status"] == "open"]
    leaders = Counter(o["leader_id"] for o in active)
    multi = [
        f["faction_id"]
        for o in active
        for f in o.get("factions", [])
        if f["status"] == "active" and len(set(f["members"])) >= 2
    ]
    norms = [
        o["organization_id"]
        for o in active
        for r in o.get("norms_daily", [])
        if r["day"] == day and r["norm"]
    ]
    return {
        "day": day,
        "charters": dict(Counter(c["status"] for c in state["charters"])),
        "open_organizations": len(active),
        "leaders": dict(leaders),
        "leadership_hhi": indicators(state, None)["leadership"],
        "multiple_offices": [n for n, v in leaders.items() if v > 1],
        "factions": multi,
        "norms": norms,
    }


def outcomes(states):
    final = states[-1]
    groups = {o["organization_id"]: o for o in final["organizations"]}
    charters = {c["organization_id"]: c for c in final["charters"]}
    for oid, c in charters.items():
        if c["status"] != "formed":
            continue
        members = set(c["founding_members"])
        joined = {v["agent_id"] for v in c["history"] if v["choice"] == "join"}
        if (
            len(members) < max(3, c["minimum_members"])
            or members != set(c["signers"])
            or c["founder_id"] not in members
            or not (members - {c["founder_id"]}) <= joined
            or groups[oid]["created_by"]["source"] != "resident_charter"
        ):
            raise ValueError("unverified formation")
    splits = set()
    for org in groups.values():
        for a in org.get("agreements", []):
            if a["operation"] == "split" and a["status"] == "executed":
                target = groups.get(a["target_id"], {})
                if target.get("created_by", {}).get("agreement_id") != a["agreement_id"]:
                    raise ValueError("unverified split")
                splits.add(a["agreement_id"])
    if any(
        (oid not in charters or charters[oid]["status"] != "formed")
        and o["created_by"].get("agreement_id") not in splits
        for oid, o in groups.items()
    ):
        raise ValueError("unexplained organization")
    timeline = [daily(s) for s in states]
    return {
        "charters": dict(Counter(c["status"] for c in charters.values())),
        "goals": dict(Counter(c["goal"] for c in charters.values())),
        "formations": [
            {
                "id": oid,
                "day": c["resolved_day"],
                "founder": c["founder_id"],
                "members": c["founding_members"],
            }
            for oid, c in charters.items()
            if c["status"] == "formed"
        ],
        "issues": dict(Counter(p["status"] for o in groups.values() for p in o.get("proposals", []))),
        "ballots": sum(len(o.get("ballots", [])) for o in groups.values()),
        "terms": dict(Counter(t["outcome"] for o in groups.values() for t in o.get("terms", []))),
        "factions": len({f for d in timeline for f in d["factions"]}),
        "organizations_with_norm": len({o for d in timeline for o in d["norms"]}),
        "split_count": len(splits),
        "timeline": timeline,
    }


def audit_seed(root, protocol):
    states = verified_days(root, protocol["days"])
    rows, opportunities = receipts(
        root, protocol["residents"], protocol["days"], states, opt_in=protocol.get("arm") == "post_hoc_opt_in"
    )
    counts = {}
    for name in sorted(
        set(opportunities)
        | {
            "silent",
            "found",
            "charter.join",
            "charter.withdraw",
            "organize",
            "cast_vote",
            "practice",
            "praise",
            "stand",
            "elect",
            "offer.split",
            "propose_rule",
        }
    ):
        choices = [r for r in rows if r["choice"] == name]
        counts[name] = {
            "offered_resident_days": len(rows) if name == "silent" else opportunities[name],
            "selected": len(choices),
            "status": dict(Counter(r["status"] for r in choices)),
        }
    with (root / "economy" / "conservation_audit.csv").open(encoding="utf-8-sig") as handle:
        money = list(csv.DictReader(handle))
    if [int(r["day"]) for r in money] != list(range(1, protocol["days"] + 2)):
        raise ValueError("incomplete daily audit")
    summary = {
        "generation_id": states[-1]["generation_id"],
        "decisions": len(rows),
        "intent": dict(Counter("yes" if r["consent"] else "no" for r in rows if r["consent"] is not None)),
        "receipts": dict(Counter(r["status"] for r in rows)),
        "tokens": {
            key: sum(r[key] or 0 for r in rows)
            for key in ("input_tokens", "output_tokens", "intent_input_tokens", "intent_output_tokens")
        },
        "counts": counts,
        "drift_max": max(abs(float(r["drift"])) for r in money),
        **outcomes(states),
    }
    return summary, rows


def audit(source, out):
    protocol = read(source / "protocol.json")
    if hashlib.sha256((source / "roster.json").read_bytes()).hexdigest() != protocol["sha256"]["roster.json"]:
        raise ValueError("roster hash mismatch")
    result = {}
    all_rows = []
    for seed in protocol["seeds"]:
        summary, rows = audit_seed(source / str(seed), protocol)
        result[str(seed)] = summary
        all_rows.extend({"seed": seed, **r} for r in rows)
    out.mkdir(parents=True)
    write(out / "summary.json", result)
    with (out / "decisions.csv").open("x", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(all_rows[0]))
        writer.writeheader()
        writer.writerows(all_rows)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    audit(args.source, args.out)
