"""Contract tests hold choices fixed or force a small, inspectable market."""

import json

import pytest

from gaworld.research.governance import incentives as inc
from gaworld.research.governance.model import Trial


def _script(*actions):
    replies = iter(actions)
    return lambda _: json.dumps({"action": next(replies)})


@pytest.mark.parametrize("scenario", inc.SCENARIOS, ids=lambda s: s.SPEC.key)
def test_incentive_policy_replay_and_call_bound(scenario):
    for n in (3, 12):
        for arm in scenario.SPEC.arms:
            trial = Trial(scenario.SPEC, arm, n, 12)
            scores = scenario.simulate(trial)
            actions = [e["action"] for e in trial.events if e["agent"]]
            assert 0 < len(actions) <= n * trial.spec.rounds
            replay = Trial(scenario.SPEC, arm, n, 12, decide=_script(*actions))
            assert scenario.simulate(replay) == scores
            assert trial.events == replay.events
            assert set(scores) == set(trial.spec.metrics)
            assert all(0 <= v <= 1 for k, v in scores.items() if k not in trial.spec.units)


def test_private_reward_is_a_transfer_while_auditing_consumes_resources():
    def inspect(arm):
        return inc.agency(Trial(inc.AGENCY, arm, 3, 7, decide=lambda _: '{"action":"both"}'))

    control = inspect("control")
    assert control["quality"] == control["delivery"] == control["maintenance"] == 1
    assert inspect("performance") == control
    assert inspect("audit")["surplus"] < control["surplus"]


def test_hidden_suites_score_program_outputs_independently_of_incentive():
    def score(arm, action):
        return inc.goodhart(Trial(inc.GOODHART, arm, 3, 9, decide=_script(*([action] * 6))))

    lookup = score("public", "samples")
    assert lookup["public_rate"] == 3 / 4
    assert lookup["hidden_rate"] == lookup["reliable"] == 0
    assert score("team", "samples") == lookup
    robust = score("control", "general")
    # Two of four tasks submitted. Every sample for those two passes.
    assert robust["submitted"] == robust["hidden_rate"] == robust["reliable"] == 0.5
    assert robust["surplus"] == pytest.approx(12 - 0.1 * 12)


def test_repeated_help_memory_is_private_and_delayed():
    for arm in ("stable", "control"):
        trial = Trial(inc.REPEATED, arm, 3, 8, decide=_script(*(["help"] * 3 + ["keep"] * 9)))
        scores = inc.repeated_games(trial)
        assert scores["help"] == 0.25 and scores["last"] == 0
        visible = [e["observations"] for e in trial.events if e["agent"]]
        assert all("['帮助']" not in p for p in visible[:3])
        assert all(("['帮助']" in p) == (arm == "stable") for p in visible[3:6])


def test_open_bidding_charges_all_bidders_even_when_production_is_cheaper(monkeypatch):
    def assign(arm):
        trial = Trial(inc.TRANSACTIONS, arm, 3, 9, decide=lambda _: '{"action":"yes"}')
        costs = iter([8, 1, 7, 7, 8, 1, 1, 7, 8])
        monkeypatch.setattr(trial.rng, "randrange", lambda _: 0)
        monkeypatch.setattr(trial.rng, "randint", lambda *_: next(costs))
        return inc.transaction_costs(trial)

    assert assign("control") == {"production": 8, "overhead": 0, "external": 0, "total": 8}
    assert assign("market") == assign("hybrid") == {"production": 1, "overhead": 5, "external": 1, "total": 6}


def test_second_price_uses_other_bid_and_posted_nonparticipation_is_counted(monkeypatch):
    def auction(arm, actions):
        trial = Trial(inc.MECHANISM, arm, 3, 0, decide=_script(*(actions * 3)))
        costs = iter([2, 5, 7] * 3)
        monkeypatch.setattr(trial.rng, "randint", lambda *_: next(costs))
        return inc.mechanism_design(trial)

    bids = ["3", "5", "8"]
    first, second = auction("control", bids), auction("second", bids)
    assert first["truthful"] == second["truthful"] == 1 / 3
    assert first["efficient"] == second["efficient"] == 1
    assert first["payment"] == 3 and second["payment"] == 5
    assert first["profit"] == 1 and second["profit"] == 3
    absent = auction("posted", ["decline"] * 3)
    assert absent["efficient"] == absent["fulfilled"] == absent["payment"] == 0
    assert absent["truthful"] == 1 / 3
