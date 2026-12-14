"""Classroom variants of six economic games. All payouts come from exact choices."""

from __future__ import annotations

from typing import Any

CLASSIC_IDS = ("prisoners_dilemma", "stag_hunt", "public_goods", "ultimatum", "dictator", "trust")

# The first player picks the row, the second the column. Keep the public
# matrix and the settlement code on a single, immutable schedule.
_MATRICES = {
    "prisoners_dilemma": (("合作", "背叛"), (((3, 3), (0, 5)), ((5, 0), (1, 1)))),
    "stag_hunt": (("猎鹿", "采果"), (((4, 4), (0, 2)), ((2, 0), (2, 2)))),
}
_NAMES = {"p1": "甲", "p2": "乙", "p3": "丙", "p4": "丁"}
_AMOUNTS = range(0, 11, 2)
_CONTRIBUTE = {f"投入 {n} 点": n for n in _AMOUNTS}
_GIVE = {f"给乙 {n} 点": n for n in range(11)}
_SEND = {f"转出 {n} 点": n for n in _AMOUNTS}
_RETURN = {f"返还 {n}%": n for n in range(0, 101, 20)}
_RESPOND = ("接受", "拒绝")


def payoff_matrix(classic_id: str) -> dict[str, Any] | None:
    if classic_id not in _MATRICES:
        return None
    options, cells = _MATRICES[classic_id]
    return {"options": list(options), "cells": [[list(cell) for cell in row] for row in cells]}


def _round(title: str, prompt: str, options: list[str]) -> dict[str, Any]:
    return {"title": title, "event": "", "prompt": prompt, "options": options}


def make_spec(classic_id: str) -> dict[str, Any]:
    """Return a fresh case for the ordinary scenario normalizer."""
    if classic_id == "prisoners_dilemma":
        title = "囚徒困境"
        summary = "同一位搭档连续与你做五次选择。一次背叛会改变下一轮的合作吗？"
        setting = "甲乙每轮同时选择。双方合作各得 3 点，双方背叛各得 1 点。若只有一方背叛，背叛者得 5 点，合作者得 0 点。"
        roles = ["与同一位搭档完成五轮选择。"] * 2
        rounds = [
            _round(f"第 {n} 轮", "这一轮你选择合作还是背叛？", list(_MATRICES[classic_id][0]))
            for n in range(1, 6)
        ]
        maximum = 25
        objective = "比较单轮的个人收益与连续五轮的双方总收益。"
        questions = ["哪一轮的结果影响了你下一次选择？", "如果事先不知道哪轮结束，你会改变做法吗？"]
    elif classic_id == "stag_hunt":
        title = "猎鹿博弈"
        summary = "两人配合才能各得 4 点，独自采果稳得 2 点。你愿意押注对方也会配合吗？"
        setting = "甲乙每轮同时选择。两人都选猎鹿，各得 4 点。只有一人选猎鹿时，选猎鹿的人得 0 点。选采果始终得 2 点。"
        roles = ["与同一位搭档完成三轮选择。"] * 2
        rounds = [
            _round(f"第 {n} 轮", "这一轮你选择猎鹿还是采果？", list(_MATRICES[classic_id][0]))
            for n in range(1, 4)
        ]
        maximum = 12
        objective = "观察对搭档选择的预期如何影响共同收益。"
        questions = ["你有几成把握对方会选猎鹿？", "若事先可以约定做法，哪些选择可能改变？"]
    elif classic_id == "public_goods":
        title = "公共品博弈"
        summary = "四人合建公共基金。投入翻倍后人人平分，未投入的点数可以留给自己。"
        setting = (
            "每轮每人新领 10 点，同时决定投入多少，按 2 点递增。四人的投入总数翻倍后平分，"
            "投入 0 点的人也能分到。个人当轮收益等于留在手中的点数加分到的点数。"
        )
        roles = ["四名基金成员之一，每轮有相同额度。"] * 4
        rounds = [_round(f"第 {n} 轮", "这 10 点中，你想投入多少？", list(_CONTRIBUTE)) for n in range(1, 5)]
        maximum = 100  # Keep 10 and receive 15 from the other three, four times.
        objective = "核算个人多投入 2 点时，自己与全组的收益分别怎样变化。"
        questions = ["哪一轮投入最多？当轮谁的收益最高？", "如果四个人都投入 10 点，和本局结果相差多少？"]
    elif classic_id in ("ultimatum", "dictator"):
        veto = classic_id == "ultimatum"
        title = "最后通牒博弈" if veto else "独裁者博弈"
        summary = (
            "甲分配 10 点，乙可以让双方都得零。" if veto else "甲分配 10 点，乙无权拒绝。你会给对方多少？"
        )
        setting = "甲决定从 10 点中给乙多少，可以给 0 至 10 之间的任意整数点数，余下的留给自己。"
        roles = ["提出分配方案。", "看到提议后决定是否接受。" if veto else "领取分配结果，无需操作。"]
        rounds = [_round("甲分配点数", "甲决定给乙多少点。", list(_GIVE))]
        if veto:
            setting += "乙看到方案后选择接受或拒绝。接受时按方案分配，拒绝时双方均得 0 点。"
            rounds.append(_round("乙回应方案", "乙是否接受甲提出的分配？", list(_RESPOND)))
        else:
            setting += "甲的选择立即生效，乙不能拒绝。"
        maximum = 10
        objective = "与另一种分配游戏对照，讨论否决权怎样影响出价。"
        questions = ["你认为哪一种分法最接近公平？", "如果改变乙的否决权，甲还会给出同样的点数吗？"]
    elif classic_id == "trust":
        title = "信任博弈"
        summary = "甲转出的点数到乙手中会变成三倍，乙可以决定返还多少。"
        setting = (
            "甲起初有 10 点，乙有 0 点。甲按 2 点一档转出，保留余下点数。乙收到转出额的三倍，"
            "自行选择返还收到点数的百分比，每档相差 20%。返还时不再翻倍。若甲转出 0 点，直接结算，乙无需操作。"
        )
        roles = ["选择从自己持有的 10 点中转出多少。", "收到点数后决定返还比例。"]
        rounds = [
            _round("甲转出点数", "甲要转给乙多少点？", list(_SEND)),
            _round("乙选择返还比例", "乙要从收到的点数中返还多少给甲？", list(_RETURN)),
        ]
        maximum = 30
        objective = "区分初次转出带来的总收益变化与返还带来的重新分配。"
        questions = ["甲的最终收益和最初持有的 10 点相差多少？", "仅凭转出额能否分辨信任与赠与？"]
    else:
        raise ValueError("未知的经典博弈模板")

    ids = list(_NAMES)[: len(roles)]
    return {
        "schema_version": 2,
        "game_type": "scenario",
        "classic_id": classic_id,
        "title": title,
        "summary": summary,
        "setting": "课堂改编，使用虚拟点数。"
        + setting
        + "每轮结算后公开选择。缺少有效选择时，该轮不计收益。",
        "roles": [
            {
                "id": rid,
                "name": _NAMES[rid],
                "public": task,
                "goal": "查看甲作出的分配。"
                if classic_id == "dictator" and rid == "p2"
                else "根据收益规则和自己的判断做决定。",
            }
            for rid, task in zip(ids, roles, strict=True)
        ],
        "rounds": rounds,
        "indicators": [
            {
                "id": rid,
                "name": f"{_NAMES[rid]}的累计收益",
                "initial": 0,
                "min": 0,
                "max": maximum,
                "unit": "点",
                "description": "按本局公开规则累计的虚拟点数。",
                "concept_id": f"{classic_id}_{rid}_payoff",
                "definition_version": "1",
                "method": "registered_rules",
                "direction": "higher",
            }
            for rid in ids
        ],
        "learning_objectives": [objective],
        "debrief_questions": questions,
    }


def validate_spec(spec: dict[str, Any]) -> None:
    """Lock the payoff contract while allowing teachers to edit the scenario."""
    expected = make_spec(spec["classic_id"])
    matrix = payoff_matrix(spec["classic_id"])
    if (
        spec.get("schema_version") != 2
        or spec.get("game_type") != "scenario"
        or spec.get("rules")
        or [r["id"] for r in spec["roles"]] != [r["id"] for r in expected["roles"]]
        or [r["options"] for r in spec["rounds"]] != [r["options"] for r in expected["rounds"]]
        or any(
            "active_roles" in rnd and rnd["active_roles"] != active_roles(expected, i)
            for i, rnd in enumerate(spec["rounds"])
        )
        or spec.get("payoff_matrix", matrix) != matrix
        or spec["indicators"] != expected["indicators"]
    ):
        raise ValueError("经典博弈的角色编号、轮次、选项和收益规则不可修改")


def active_roles(spec: dict[str, Any], index: int) -> list[str]:
    if not 0 <= index < len(spec["rounds"]):
        return []
    if spec["classic_id"] in ("ultimatum", "trust", "dictator"):
        return [f"p{index + 1}"]
    return [role["id"] for role in spec["roles"]]


def human_decisions_only(spec: dict[str, Any], seats: Any) -> bool:
    """Verify against a saved design. Unassigned seats default to residents."""
    if spec.get("classic_id") not in CLASSIC_IDS or not isinstance(seats, list):
        return False
    if any(not isinstance(seat, dict) for seat in seats):
        return False
    kinds = {str(seat.get("role_id") or ""): seat.get("kind") for seat in seats}
    return all(
        kinds.get(role_id) == "human"
        for index in range(len(spec["rounds"]))
        for role_id in active_roles(spec, index)
    )


def _choice(record: dict[str, Any], rid: str) -> str:
    move = record["actions"].get(rid, {})
    return "" if move.get("skipped") else move.get("choice", "")


def round_options(session: dict[str, Any]) -> list[str]:
    """A response requires a real offer and, in trust, a nonzero transfer."""
    spec, index = session["spec"], session["round_index"]
    if not 0 <= index < len(spec["rounds"]):
        return []
    if index == 1 and spec["classic_id"] in ("ultimatum", "trust"):
        offer = _choice(session["rounds"][0], "p1") if session["rounds"] else ""
        if offer not in spec["rounds"][0]["options"] or (spec["classic_id"] == "trust" and not _SEND[offer]):
            return []
    return list(spec["rounds"][index]["options"])


def settle(session: dict[str, Any]) -> dict[str, Any]:
    """A pure, replayable receipt. Offers earn nothing until the response."""
    spec, index = session["spec"], session["round_index"]
    game = spec["classic_id"]
    actors = active_roles(spec, index)
    options = round_options(session)
    picks = [_choice(session, rid) for rid in actors]
    zeros = {role["id"]: 0 for role in spec["roles"]}
    if not actors or any(pick not in options for pick in picks):
        return {"valid": False, "payoffs": zeros, "narration": "缺少有效选择，本轮不计收益。"}

    a: float
    b: float
    if game in _MATRICES:
        labels, cells = _MATRICES[game]
        a, b = cells[labels.index(picks[0])][labels.index(picks[1])]
        note = f"甲选{picks[0]}，乙选{picks[1]}。按收益表，甲得 {a} 点，乙得 {b} 点。"
    elif game == "public_goods":
        paid = [_CONTRIBUTE[pick] for pick in picks]
        total = sum(paid)
        share = total * 2 // 4
        payouts = {rid: 10 - n + share for rid, n in zip(actors, paid, strict=True)}
        note = f"合计投入 {total} 点，翻倍后每人分到 {total} × 2 ÷ 4 = {share} 点。"
        note += (
            "，".join(
                f"{_NAMES[rid]}得 {10 - n} + {share} = {payouts[rid]} 点"
                for rid, n in zip(actors, paid, strict=True)
            )
            + "。"
        )
        return {"valid": True, "payoffs": payouts, "narration": note}
    elif game in ("ultimatum", "dictator"):
        amount = _GIVE[picks[0] if index == 0 else _choice(session["rounds"][0], "p1")]
        a, b = 10 - amount, amount
        if game == "ultimatum" and index == 0:
            note = f"甲提议自己留 {a} 点，给乙 {b} 点。等乙回应后结算。"
            return {"valid": True, "payoffs": zeros, "narration": note}
        if game == "ultimatum" and picks[0] == "拒绝":
            a = b = 0
            note = f"乙拒绝了分得 {amount} 点的方案，双方均得 0 点。"
        else:
            note = (
                "乙接受方案，" if game == "ultimatum" else "甲直接分配，"
            ) + f"甲得 10 − {b} = {a} 点，乙得 {b} 点。"
    elif game == "trust":
        sent = _SEND[picks[0] if index == 0 else _choice(session["rounds"][0], "p1")]
        received = 3 * sent
        if index == 0:
            if sent == 0:
                return {
                    "valid": True,
                    "terminal": True,
                    "payoffs": {"p1": 10, "p2": 0},
                    "narration": "甲转出 0 点，乙无点数可返还，无需作出选择。甲得 10 点，乙得 0 点。",
                }
            note = f"甲转出 {sent} 点，乙收到 {sent} × 3 = {received} 点。等乙确认返还比例后结算。"
            return {"valid": True, "payoffs": zeros, "narration": note}
        percent = _RETURN[picks[0]]
        returned = received * percent / 100
        a, b = round(10 - sent + returned, 1), round(received - returned, 1)
        note = (
            f"乙返还 {received} × {percent}% = {returned:g} 点。"
            f"甲得 10 − {sent} + {returned:g} = {a:g} 点，乙得 {received} − {returned:g} = {b:g} 点。"
        )
    else:
        raise ValueError("未知的经典博弈模板")
    return {"valid": True, "payoffs": {"p1": a, "p2": b}, "narration": note}


def debrief(session: dict[str, Any]) -> dict[str, Any]:
    """Report recorded choices without scoring motives or inferring traits."""
    spec, records = session["spec"], session["rounds"]
    game = spec["classic_id"]
    valid = [r for r in records if r["classic_result"]["valid"]]
    if not valid:
        summary = "没有有效回合，无法计算收益。"
    elif game in ("ultimatum", "trust") and len(valid) < 2 and not valid[0]["classic_result"].get("terminal"):
        summary = f"甲选择「{_choice(valid[0], 'p1')}」，未收到有效回应，本局未结算。"
    elif game in _MATRICES:
        labels = _MATRICES[game][0]
        counts = [
            sum(all(_choice(r, rid) == label for rid in ("p1", "p2")) for r in valid) for label in labels
        ]
        summary = (
            f"{len(valid)} 轮有效选择中，双方都选{labels[0]} {counts[0]} 轮，"
            f"都选{labels[1]} {counts[1]} 轮，选择不同 {len(valid) - sum(counts)} 轮。"
        )
    elif game == "public_goods":
        totals = [sum(_CONTRIBUTE[_choice(r, rid)] for rid in _NAMES) for r in valid]
        summary = f"有效轮次的投入依次为 {'、'.join(map(str, totals))} 点，共投入 {sum(totals)} 点，最多可投入 {40 * len(valid)} 点。"
    else:
        summary = valid[-1]["classic_result"]["narration"]
    if game in _MATRICES or game == "public_goods":
        if len(valid) < len(records):
            summary += f"另有 {len(records) - len(valid)} 轮缺少有效选择，未计收益。"
        if valid:
            totals_by_role = {
                role["id"]: sum(r["classic_result"]["payoffs"][role["id"]] for r in valid)
                for role in spec["roles"]
            }
            summary += "累计收益为" + "，".join(
                f"{_NAMES[rid]} {pts:g} 点" for rid, pts in totals_by_role.items()
            )
            summary += f"，合计 {sum(totals_by_role.values()):g} 点。"
    return {"summary": summary, "questions": list(spec["debrief_questions"])}
