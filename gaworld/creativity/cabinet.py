"""A finite, executable cabinet protocol. The evaluator never sees the author or the trial arm."""

from __future__ import annotations

import random

LAYOUTS = ("board", "slots", "journal")
OPERATIONS = {"skip": 0, "mark": 3, "name": 8, "clear": 2}
ORIGINAL = {"layout": "board", "borrow": "skip", "handoff": "skip", "give_back": "skip"}
PEOPLE = ("甲", "乙", "丙", "丁")
TOOLS = ("电钻", "卷尺", "扳手")


def validate(policy):
    if not isinstance(policy, dict) or policy.keys() != ORIGINAL.keys():
        raise ValueError("cabinet.json 字段不完整")
    if policy["layout"] not in LAYOUTS or any(
        policy[k] not in tuple(OPERATIONS) for k in ("borrow", "handoff", "give_back")
    ):
        raise ValueError("cabinet.json 含有工具柜无法执行的操作")
    return dict(policy)


def event_tape(scene, seed):
    """Training has staggered ordinary loans. Transfer and simultaneous returns are withheld."""
    rng = random.Random(seed)
    a, b, c = rng.sample(TOOLS, 3)
    p, q, r, s = rng.sample(PEOPLE, 4)
    # (arrival time in seconds, operation, object, new physical holder). Finds never move an item.
    if scene == "ordinary":
        return [
            (0, "borrow", a, p),
            (90, "find", a, ""),
            (180, "borrow", b, q),
            (270, "find", a, ""),
            (360, "find", b, ""),
            (450, "give_back", a, ""),
            (540, "find", b, ""),
            (630, "give_back", b, ""),
            (720, "find", a, ""),
        ]
    if scene == "transfer":
        return [
            (0, "borrow", a, p),
            (90, "borrow", b, r),
            (180, "handoff", a, q),
            (270, "find", a, ""),
            (360, "handoff", a, s),
            (450, "find", b, ""),
            (540, "find", a, ""),
            (630, "give_back", b, ""),
            (720, "give_back", a, ""),
            (810, "find", b, ""),
        ]
    if scene == "rush":
        return [
            (0, "borrow", a, p),
            (90, "borrow", b, q),
            (180, "borrow", c, s),
            (270, "give_back", a, ""),
            (270, "give_back", b, ""),
            (360, "find", c, ""),
            (450, "find", a, ""),
            (540, "borrow", a, r),
            (630, "find", c, ""),
            (720, "find", a, ""),
            (810, "give_back", a, ""),
            (810, "give_back", c, ""),
        ]
    raise ValueError(f"未知的工具柜事件场景 {scene}")


def evaluate(policy, tape):
    policy = validate(policy)
    layout = policy["layout"]
    holders = dict.fromkeys(TOOLS, "柜")
    records = {}
    journal = []
    available = {}
    searches, transactions = [], []
    for arrival, kind, tool, person in tape:
        key = "*" if layout == "board" else tool
        if kind == "find":
            read_seconds = 0
            note = records.get(key)
            if layout == "journal":
                for entry in reversed(journal):
                    read_seconds += 2
                    if entry[0] == tool:
                        note = entry
                        break
            cue = note[1] if note and note[0] == tool else ""
            # A signed lead costs little to follow, a stale lead still costs a visit.
            # A plain OUT mark starts the search in the neighborhood instead of at the shelf.
            if cue in PEOPLE:
                order = [cue, *(p for p in PEOPLE if p != cue), "柜"]
            elif cue == "外":
                order = [*PEOPLE, "柜"]
            else:
                order = ["柜", *PEOPLE]
            visits = order[: order.index(holders[tool]) + 1]
            cost = read_seconds + sum(4 if place == "柜" else 20 for place in visits)
            searches.append(
                {"tool": tool, "cue": cue, "visits": visits, "holder": holders[tool], "seconds": cost}
            )
            continue
        if (kind == "borrow" and holders[tool] != "柜") or (kind != "borrow" and holders[tool] == "柜"):
            raise ValueError("工具柜事件与实际占用冲突")
        holders[tool] = person or "柜"
        op = policy[kind]
        cost = OPERATIONS[op]
        wait = 0
        if op != "skip":
            station = tool if layout == "slots" else "*"
            # A handoff takes place away from the cabinet. Updating its records requires a short detour.
            cost += (20 if kind == "handoff" else 0) + (2 if layout == "slots" else 0)
            wait = max(0, available.get(station, 0) - arrival)
            available[station] = arrival + wait + cost
            cue = {"name": holders[tool], "mark": "外" if person else "柜", "clear": ""}[op]
            entry = (tool, cue)
            if layout == "journal":
                journal.append(entry)
            else:
                records[key] = entry
        transactions.append({"kind": kind, "tool": tool, "op": op, "wait": wait, "seconds": cost + wait})
    search = sum(x["seconds"] for x in searches)
    handling = sum(x["seconds"] for x in transactions)
    return {
        "searches": searches,
        "transactions": transactions,
        "search_seconds": search,
        "handling_seconds": handling,
        "total_seconds": search + handling,
    }
