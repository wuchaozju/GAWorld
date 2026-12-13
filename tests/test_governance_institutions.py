"""Check voting rights, information reach and resource conservation."""

import json

import pytest

from gaworld.research.governance import institutions as ins
from gaworld.research.governance.model import Trial


def _script(*actions):
    replies = iter(actions)
    return lambda _: json.dumps({"action": next(replies)})


@pytest.mark.parametrize("scenario", ins.SCENARIOS, ids=lambda s: s.SPEC.key)
def test_institutional_policy_replay_and_call_bound(scenario):
    for n in (3, 12):
        for arm in scenario.SPEC.arms:
            trial = Trial(scenario.SPEC, arm, n, 42)
            scores = scenario.simulate(trial)
            actions = [e["action"] for e in trial.events if e["agent"]]
            assert 0 < len(actions) <= n * trial.spec.rounds
            replay = Trial(scenario.SPEC, arm, n, 42, decide=_script(*actions))
            assert scenario.simulate(replay) == scores
            assert trial.events == replay.events
            assert set(scores) == set(trial.spec.metrics)
            assert all(0 <= v <= 1 for k, v in scores.items() if k not in trial.spec.units)


def test_review_veto_does_not_change_member_votes_or_expose_the_verdict(monkeypatch):
    # The rotating chair and third member say yes, the reviewer says no.
    choices = ["approve", "reject", "approve", "approve", "approve", "reject", "reject", "approve", "approve"]

    def verdict(arm):
        trial = Trial(ins.CHECKS, arm, 3, 3, decide=_script(*choices))
        monkeypatch.setattr(trial.rng, "random", lambda: 0.99)
        scores = ins.checks(trial)
        assert all("事后核验" not in e["observations"] for e in trial.events)
        assert scores["dissent"] == 1 / 3
        return scores

    assert verdict("control")["false_pass"] == verdict("committee")["false_pass"] == 1
    assert verdict("separation")["correct"] == 1


def test_long_mandates_preserve_direct_vote_ownership_without_transitive_transfer():
    # 2 and 3 delegate to 1 initially. In round 2, 1 delegates its own
    # vote to 2, not all three votes. No choice remains after round 2.
    trial = Trial(ins.OLIGARCHY, "mandate", 3, 8, decide=_script("1", "1", "1", "2"))
    scores = ins.oligarchy(trial)
    assert scores["largest"] == scores["persistence"] == 2 / 3
    assert scores["concentration"] == pytest.approx((1 + 3 * (5 / 9)) / 4)
    assert len([e for e in trial.events if e["agent"]]) == 4
    blocked = Trial(ins.OLIGARCHY, "rotation", 3, 8, decide=_script(*(["1"] * 5)))
    with pytest.raises(ValueError, match="有效动作"):
        ins.oligarchy(blocked)


def test_direct_backup_reaches_other_group_without_the_unavailable_broker(monkeypatch):
    def reach(arm, action):
        trial = Trial(ins.HOLES, arm, 6, 5, decide=lambda _: json.dumps({"action": action}))
        monkeypatch.setattr(trial.rng, "random", lambda: 0.9)
        return ins.structural_holes(trial)

    assert reach("broker", "send")["reach"] == 0
    assert reach("redundancy", "hold")["reach"] == 0
    direct = reach("redundancy", "send")
    assert direct["reach"] == 1 and direct["via_broker"] == 0


def test_repeated_transmissions_do_not_inflate_unique_leads():
    trial = Trial(ins.WEAK, "control", 4, 3, decide=lambda _: '{"action":"share"}')
    scores = ins.weak_ties(trial)
    assert scores == {"unique": 1, "contacts": 3, "coverage": 1 / 3, "cross": 0}
    idle = Trial(ins.WEAK, "random", 4, 3, decide=lambda _: '{"action":"skip"}')
    assert ins.weak_ties(idle)["coverage"] == 0


def test_pool_only_transfers_spare_capacity_and_sees_identical_needs(monkeypatch):
    def allocate(arm):
        trial = Trial(ins.POLYCENTRIC, arm, 3, 5)
        needs = iter([1, 4, 5] * 3)
        monkeypatch.setattr(trial.rng, "randint", lambda *_: next(needs))
        return ins.polycentric(trial)

    central, local, pool = (allocate(arm) for arm in ins.POLYCENTRIC.arms)
    assert central["coverage"] == local["coverage"] == 0.7
    assert central["waste"] == 2 and local["waste"] == 0
    assert pool["transfers"] == 2 and pool["coverage"] == 0.9
    plans = []
    for arm in ins.POLYCENTRIC.arms:
        trial = Trial(ins.POLYCENTRIC, arm, 5, 7)
        ins.polycentric(trial)
        plans.append([e["action"] for e in trial.events if e["agent"]])
    assert plans[0] == plans[1] == plans[2]
