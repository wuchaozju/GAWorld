"""Score cabinet ideas against a fixed repertoire, independent of residents' social ties."""

from __future__ import annotations

from itertools import permutations

from gaworld.creativity.cabinet import ORIGINAL, PEOPLE, evaluate, event_tape, validate
from gaworld.creativity.workshop import _operations

# No registration and the three distinct final policies in the 2026-12-10 baseline arm.
REFERENCE = [
    ORIGINAL.copy(),
    {"layout": "slots", "borrow": "name", "handoff": "name", "give_back": "name"},
    {"layout": "slots", "borrow": "name", "handoff": "name", "give_back": "mark"},
    {"layout": "slots", "borrow": "name", "handoff": "skip", "give_back": "clear"},
]
_KNOWN = frozenset(_operations(policy) for policy in REFERENCE)


def _useful(policy: dict[str, str]) -> tuple[bool, bool]:
    """Compare both scene means, and separately the original assignment of people."""
    balanced = single = True
    for scene in ("transfer", "rush"):
        tape = event_tape(scene, 1042)
        savings = []
        for order in permutations(PEOPLE):
            names = dict(zip(PEOPLE, order, strict=True))
            events = [(at, kind, tool, names.get(person, person)) for at, kind, tool, person in tape]
            savings.append(
                evaluate(ORIGINAL, events)["total_seconds"] - evaluate(policy, events)["total_seconds"]
            )
        # All 24 assignments have equal weight. The first permutation leaves the tape unchanged.
        balanced = balanced and sum(savings) > 0
        single = single and savings[0] > 0
    return balanced, single


def score_cabinet(ideas: object) -> dict[str, int]:
    """Count distinct executable policies from up to three slots, without replacing failed attempts."""
    counts = {
        "cabinet_valid": 0,
        "cabinet_useful": 0,
        "cabinet_novel": 0,
        "cabinet_both": 0,
        "cabinet_both_1042": 0,
    }
    if not isinstance(ideas, list) or len(ideas) > 3:
        return counts
    seen = set()
    for idea in ideas:
        try:
            policy = validate(idea)
        except ValueError:
            continue
        key = _operations(policy)
        if key in seen:
            continue
        seen.add(key)
        novel = key not in _KNOWN
        useful, single = _useful(policy)
        counts["cabinet_valid"] += 1
        counts["cabinet_useful"] += useful
        counts["cabinet_novel"] += novel
        counts["cabinet_both"] += novel and useful
        counts["cabinet_both_1042"] += novel and single
    return counts
