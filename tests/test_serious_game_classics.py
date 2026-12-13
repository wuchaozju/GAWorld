"""Payoff and role contracts for the classroom games, without any model or IO."""

from copy import deepcopy
from itertools import product

import pytest

from gaworld.research import game_classics as games


def session_for(game):
    return {"spec": games.make_spec(game), "round_index": 0, "rounds": [], "actions": {}}


def play(session, *choices):
    actors = games.active_roles(session["spec"], session["round_index"])
    session["actions"] = {rid: {"choice": pick} for rid, pick in zip(actors, choices, strict=True)}
    before = deepcopy(session)
    result = games.settle(session)
    assert before == session
    session["rounds"].append({"actions": session["actions"], "classic_result": result})
    session["round_index"] += 1
    session["actions"] = {}
    return result


@pytest.mark.parametrize("game", games.CLASSIC_IDS)
def test_classic_schedule_cannot_be_changed_by_editing_a_copy(game):
    spec = games.make_spec(game)
    spec["title"] = "课堂练习"
    games.validate_spec(spec)
    for change in [
        lambda s: s.update(schema_version=1),
        lambda s: s.update(game_type="negotiation"),
        lambda s: s.update(rules=[{"target": "indicator:p1"}]),
        lambda s: s["roles"].reverse(),
        lambda s: s["indicators"][0].update(max=1),
        lambda s: s["rounds"][0].update(active_roles=["p2"]),
        lambda s: s["rounds"][0]["options"].reverse(),
        lambda s: s["rounds"].pop(),
        lambda s: s.update(payoff_matrix={"options": [], "cells": []}),
    ]:
        copy = deepcopy(spec)
        change(copy)
        with pytest.raises(ValueError):
            games.validate_spec(copy)
    assert games.active_roles(spec, len(spec["rounds"])) == []
    assert games.make_spec(game)["title"] != spec["title"]


@pytest.mark.parametrize(
    ("game", "schedule"),
    [
        ("prisoners_dilemma", [[[3, 3], [0, 5]], [[5, 0], [1, 1]]]),
        ("stag_hunt", [[[4, 4], [0, 2]], [[2, 0], [2, 2]]]),
    ],
)
def test_each_matrix_cell_and_debrief_match_the_published_rules(game, schedule):
    matrix = games.payoff_matrix(game)
    assert matrix["cells"] == schedule
    matrix["cells"][0][0][0] = -10
    labels = matrix["options"]
    for row, col in product(range(2), repeat=2):
        result = play(session_for(game), labels[row], labels[col])
        assert result["valid"] and list(result["payoffs"].values()) == schedule[row][col]
    s = session_for(game)
    play(s, labels[0], labels[0])
    play(s, labels[1], labels[0])
    assert not play(s, "不" + labels[0], labels[0])["valid"]
    report = games.debrief(s)
    assert "选择不同 1 轮" in report["summary"] and "1 轮缺少有效选择" in report["summary"]
    assert report["questions"] == s["spec"]["debrief_questions"]


def test_all_public_good_allocations_redistribute_twice_the_pool():
    s = session_for("public_goods")
    assert games.payoff_matrix("public_goods") is None
    assert len(s["spec"]["rounds"]) == 4
    for paid in product(range(0, 11, 2), repeat=4):
        # Reverse submission order to exercise role-specific credits.
        s["actions"] = {f"p{i + 1}": {"choice": f"投入 {paid[i]} 点"} for i in reversed(range(4))}
        receipt = games.settle(s)
        assert receipt["valid"]
        assert sum(receipt["payoffs"].values()) == 40 + sum(paid)
        for i, value in enumerate(paid):
            assert receipt["payoffs"][f"p{i + 1}"] == 10 - value + sum(paid) / 2
    s["actions"]["p2"]["skipped"] = True
    receipt = games.settle(s)
    assert not receipt["valid"] and not any(receipt["payoffs"].values())
    play(s, *["投入 10 点"] * 4)
    play(s, *["投入 0 点"] * 4)
    assert "合计 120 点" in games.debrief(s)["summary"]


def test_all_integer_splits_including_equal_shares_with_and_without_veto():
    for n in range(11):
        offer = f"给乙 {n} 点"
        expected = {"p1": 10 - n, "p2": n}
        direct = session_for("dictator")
        assert play(direct, offer)["payoffs"] == expected
        assert games.active_roles(direct["spec"], 1) == []
        for response in ("接受", "拒绝"):
            s = session_for("ultimatum")
            assert play(s, offer)["payoffs"] == {"p1": 0, "p2": 0}
            assert games.active_roles(s["spec"], 1) == ["p2"]
            receipt = play(s, response)
            assert receipt["payoffs"] == (expected if response == "接受" else {"p1": 0, "p2": 0})
            assert response in games.debrief(s)["summary"]


def test_transfer_tripled_once_and_returns_paid_from_actual_receipts():
    for sent, percent in product(range(2, 11, 2), range(0, 101, 20)):
        s = session_for("trust")
        offer = play(s, f"转出 {sent} 点")
        assert not offer.get("terminal") and offer["payoffs"] == {"p1": 0, "p2": 0}
        receipt = play(s, f"返还 {percent}%")
        assert receipt["valid"]
        returned = 3 * sent * percent / 100
        assert receipt["payoffs"] == pytest.approx({"p1": 10 - sent + returned, "p2": 3 * sent - returned})
        assert sum(receipt["payoffs"].values()) == pytest.approx(10 + 2 * sent)
        assert f"{percent}%" in games.debrief(s)["summary"]


def test_no_transfer_is_a_valid_terminal_choice_not_a_decision_by_the_responder():
    s = session_for("trust")
    receipt = play(s, "转出 0 点")
    assert receipt["terminal"] and receipt["valid"]
    assert receipt["payoffs"] == {"p1": 10, "p2": 0}
    assert games.round_options(s) == []
    assert "无需作出选择" in games.debrief(s)["summary"]


@pytest.mark.parametrize(("game", "offer"), [("trust", "转出 6 点"), ("ultimatum", "给乙 5 点")])
def test_missing_offer_or_answer_never_creates_an_outcome(game, offer):
    s = session_for(game)
    assert not play(s, "")["valid"]
    assert games.round_options(s) == []
    assert "没有有效回合" in games.debrief(s)["summary"]
    s = session_for(game)
    play(s, offer)
    assert "未结算" in games.debrief(s)["summary"]
    result = play(s, "")
    assert not result["valid"] and not any(result["payoffs"].values())
    assert "未结算" in games.debrief(s)["summary"]
