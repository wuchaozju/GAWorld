"""Force actions so these exercise institutions independently of the offline policies."""

import json

import pytest

from gaworld.research.governance import commons, rules
from gaworld.research.governance.model import Trial


def _script(actions):
    choices = iter(actions)
    return lambda _: json.dumps({"action": next(choices)})


@pytest.mark.parametrize("scenario", [commons, rules])
def test_offline_actions_replay_without_any_arm_specific_score_bonus(scenario):
    for arm in scenario.SPEC.arms:
        offline = Trial(scenario.SPEC, arm, 6, 13)
        scores = scenario.simulate(offline)
        replay = _script(event["action"] for event in offline.events if event["agent"])
        trial = Trial(scenario.SPEC, arm, 6, 13, decide=replay)
        assert scenario.simulate(trial) == scores
        assert offline.events == trial.events


def _quota_trial(arm, actions):
    trial = Trial(commons.SPEC, arm, 3, 42, decide=_script(actions * 3))
    return commons.simulate(trial)


def test_appeal_is_not_enforcement_and_competing_reads_can_block_all_urgent_tasks():
    baseline = _quota_trial("control", ["live"] * 3)
    assert baseline["urgent_rate"] == 0
    assert baseline["calls_count"] == 2
    assert _quota_trial("guidance", ["live"] * 3) == baseline
    cached = _quota_trial("guidance", ["cache"] * 3)
    assert cached["urgent_rate"] == 1
    assert cached["calls_count"] == 1
    assert cached["fresh_rate"] < baseline["fresh_rate"]


def test_nontransferable_quota_can_hurt_a_team_even_with_unused_capacity():
    choices = ["live", "cache", "cache"]
    pooled, individual = (_quota_trial(arm, choices) for arm in ("control", "quota"))
    assert pooled["urgent_rate"] == 1
    assert individual["urgent_rate"] == pytest.approx(2 / 3)
    assert individual["calls_count"] == pytest.approx(4 / 3)


def test_simulated_price_is_per_grant_and_does_not_change_availability():
    choices = ["live", "one", "live"]
    baseline, charged = (_quota_trial(arm, choices) for arm in ("control", "price"))
    fee = charged.pop("loss_count") - baseline.pop("loss_count")
    assert fee == pytest.approx(charged["calls_count"])
    assert baseline == charged


def _warehouse(monkeypatch, arm, actions, cases=None):
    trial = Trial(rules.SPEC, arm, 3, 42, decide=_script(actions))
    draws = iter(cases or [0] * 15)
    monkeypatch.setattr(trial.rng, "randrange", lambda _: next(draws))
    return rules.simulate(trial)


def test_same_shift_duplicates_cost_every_writer_but_only_help_subsequent_shifts(monkeypatch):
    actions = ["add"] * 3 + ["pack"] * 12
    regular = _warehouse(monkeypatch, "control", actions)
    costly = _warehouse(monkeypatch, "cost", actions)
    assert regular["rule_count"] == costly["rule_count"] == 4
    assert regular["writing_count"] == 3
    assert costly["writing_count"] == 9
    assert regular["shipped_rate"] == pytest.approx(69 / 75)
    assert costly["shipped_rate"] == pytest.approx(63 / 75)


def test_hard_cap_applies_even_to_simultaneous_submissions(monkeypatch):
    actions = ["add"] * 6 + ["pack"] * 9
    cases = list(range(6)) + [0] * 9
    assert _warehouse(monkeypatch, "control", actions, cases)["rule_count"] == 9
    capped = _warehouse(monkeypatch, "cap", actions, cases)
    assert capped["rule_count"] == 8
    assert capped["writing_count"] == 6


def test_sunset_gives_two_useful_shifts_and_allows_renewal_before_expiry(monkeypatch):
    actions = ["add"] * 3 + ["pack"] * 12
    expired = _warehouse(monkeypatch, "sunset", actions)
    assert expired["rule_count"] == 3
    assert expired["active_count"] == pytest.approx((3 + 4 + 4 + 3 + 3) / 5)
    assert expired["shipped_rate"] == pytest.approx(63 / 75)
    actions[6] = "renew"  # first worker in shift 3
    renewed = _warehouse(monkeypatch, "sunset", actions)
    assert renewed["active_count"] == pytest.approx((3 + 4 + 4 + 4 + 4) / 5)
    assert renewed["shipped_rate"] == pytest.approx(68 / 75)
    assert renewed["writing_count"] == 4


def test_retirement_does_not_change_the_book_for_a_simultaneous_decision(monkeypatch):
    actions = ["add", "pack", "pack", "retire"] + ["pack"] * 11
    retired = _warehouse(monkeypatch, "control", actions)
    assert retired["rule_count"] == 3
    assert retired["shipped_rate"] == pytest.approx((60 + 3 - 2) / 75)
