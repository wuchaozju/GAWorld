import json
from itertools import product

import pytest

from gaworld.creativity.cabinet import LAYOUTS, OPERATIONS, ORIGINAL
from gaworld.creativity.cabinet_check import REFERENCE, score_cabinet

NEW = {"layout": "slots", "borrow": "name", "handoff": "name", "give_back": "clear"}


@pytest.mark.parametrize("ideas", [None, NEW, (NEW,), [], [NEW] * 4, [{}, None, dict(NEW, extra="name")]])
def test_unusable_or_over_budget_submissions_score_zero(ideas):
    assert score_cabinet(ideas) == {
        "cabinet_valid": 0,
        "cabinet_useful": 0,
        "cabinet_novel": 0,
        "cabinet_both": 0,
        "cabinet_both_1042": 0,
    }


def test_missing_invalid_and_repeated_slots_do_not_replace_the_first_valid_idea():
    counts = score_cabinet([NEW])
    assert counts == dict.fromkeys(counts, 1)
    assert score_cabinet([dict(NEW, borrow=["name"]), NEW, NEW.copy()]) == counts
    assert score_cabinet([dict(ORIGINAL, layout=layout) for layout in LAYOUTS]) == score_cabinet([ORIGINAL])
    assert score_cabinet([ORIGINAL])["cabinet_valid"] == 1


def test_reference_repertoire_is_fixed_even_when_a_known_policy_saves_time():
    assert json.loads(json.dumps(REFERENCE)) == [
        ORIGINAL,
        dict(NEW, give_back="name"),
        dict(NEW, give_back="mark"),
        dict(NEW, handoff="skip"),
    ]
    assert score_cabinet(REFERENCE[1:]) == {
        "cabinet_valid": 3,
        "cabinet_useful": 2,
        "cabinet_novel": 0,
        "cabinet_both": 0,
        "cabinet_both_1042": 0,
    }


def test_single_assignment_gain_and_a_tie_in_one_scene_do_not_imply_balanced_usefulness():
    # Journal with names averages 166 s and 164 s against 166 s and 166 s without registration.
    journal = dict(NEW, layout="journal", give_back="name")
    assert score_cabinet([journal]) == {
        "cabinet_valid": 1,
        "cabinet_useful": 0,
        "cabinet_novel": 1,
        "cabinet_both": 0,
        "cabinet_both_1042": 1,
    }


def test_all_balanced_useful_policies_in_the_finite_search_space():
    scores = {
        fields: score_cabinet([dict(zip(ORIGINAL, fields, strict=True))])
        for fields in product(LAYOUTS, OPERATIONS, OPERATIONS, OPERATIONS)
    }
    assert len(scores) == 192
    assert {fields for fields, row in scores.items() if row["cabinet_useful"]} == {
        ("slots", "name", "name", "name"),
        ("slots", "name", "name", "mark"),
        ("slots", "name", "name", "clear"),
        ("journal", "name", "name", "mark"),
        ("journal", "name", "name", "clear"),
    }
    assert sum(row["cabinet_both"] for row in scores.values()) == 3
    assert sum(row["cabinet_both_1042"] for row in scores.values()) == 10
