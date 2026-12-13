"""Exercise matched information sets, actual model votes and disclosure rules."""

import json
import re

import pytest

from gaworld.research.governance import cognition, teams
from gaworld.research.governance.model import Trial

EXPERIMENTS = {e.SPEC.key: e for e in cognition.SCENARIOS}


@pytest.mark.parametrize("n", [3, 6, 12])
@pytest.mark.parametrize("experiment", cognition.SCENARIOS + teams.SCENARIOS, ids=lambda x: x.SPEC.key)
def test_all_arms_support_bounded_model_replay(experiment, n):
    spec = experiment.SPEC
    assert len(spec.arms) >= 3 and spec.arms.keys() == spec.instructions.keys()
    for arm in spec.arms:
        trial = Trial(spec, arm, n, 4)
        offline = experiment.simulate(trial)
        assert list(offline) == list(spec.metrics)
        for key, value in offline.items():
            if spec.units.get(key) != "number":
                assert 0 <= value <= 1
        rows = [e for e in trial.events if e["agent"]]
        assert 0 < len(rows) <= n * spec.rounds
        actions = iter(rows)

        def replay(_prompt, actions=actions):
            return json.dumps({"action": next(actions)["action"]})

        model = Trial(spec, arm, n, 4, decide=replay)
        assert experiment.simulate(model) == offline
        assert model.events == trial.events


def _run(key, arm, replies=None):
    exp = EXPERIMENTS[key]
    actions = iter(replies or ())
    trial = Trial(
        exp.SPEC, arm, 3, 42, decide=(lambda _: json.dumps({"action": next(actions)})) if replies else None
    )
    result = exp.simulate(trial)
    return result, [e["observations"] for e in trial.events if e["agent"]]


def test_anonymous_tally_preserves_votes_and_private_evidence():
    _, ordinary = _run("groupthink", "control", ["a", "b", "a", "a", "a", "a"])
    _, anonymous = _run("groupthink", "anonymous", ["a", "b", "a", "a", "a", "a"])
    assert ordinary[:3] == anonymous[:3]
    for note, hidden in zip(ordinary[3:], anonymous[3:], strict=True):
        assert "首轮甲 2 票，乙 1 票" in hidden
        assert "主持人" in note and "主持人" not in hidden
        assert note.startswith(hidden)


def test_forced_disclosure_does_not_force_a_correct_vote():
    all_a, disclosed = _run("hidden_profile", "required", ["private"] * 3 + ["a"] * 3)
    all_b, _ = _run("hidden_profile", "required", ["private"] * 3 + ["b"] * 3)
    assert all_a["disclosed"] == all_b["disclosed"] == 1
    assert {all_a["team_accuracy"], all_b["team_accuracy"]} == {0, 1}
    assert all(p.count("号给") == 3 for p in disclosed[3:])
    control, masked = _run("hidden_profile", "control", ["public"] * 3 + ["a"] * 3)
    assert control["disclosed"] == 0
    assert all("已公开的独有记录为无" in p for p in masked[3:])


def test_provenance_factorial_preserves_every_message_and_hides_the_answer():
    baseline, independent = _run("correlation", "control")
    labeled, sources = _run("correlation", "independent")
    copied, hidden = _run("correlation", "copied")
    disclosed, linked = _run("correlation", "attributed")
    assert hidden == independent
    for prompts, n_sources in [(sources, 5), (linked, 3)]:
        assert len(set(re.findall("来源([A-E])", prompts[0]))) == n_sources
        assert re.sub("来源[A-E]", "", prompts[0]) == hidden[0]
        assert "参照概率" not in prompts[0]
    assert baseline == labeled
    assert copied["weight"] == baseline["weight"] == 0.75
    assert copied["excess"] == 0.5 and disclosed["excess"] == 0
    assert disclosed["weight"] == 0.25
    neutral, _ = _run("correlation", "copied", ["50"] * 3)
    assert neutral == {"weight": 0.5, "error": 0.25, "excess": 0}


def test_minority_appeal_exposes_invoice_after_first_ballot_only():
    control, silent = _run("minority", "control")
    _, voice = _run("minority", "voice")
    appeal, verified = _run("minority", "appeal")
    assert silent[:3] == voice[:3] == verified[:3]
    assert all("运费" not in p for p in silent)
    assert "运费" in voice[-1] and "运费单" not in voice[-1]
    assert "运费单" in verified[-1]
    assert control["loss_count"] > appeal["loss_count"] == 0
    low = "a" if "三位外部评审推荐甲" in verified[0] else "b"
    ignored, _ = _run("minority", "appeal", [low] * 6)
    assert ignored["adoption"] == 0 and ignored["loss_count"] == control["loss_count"]


def test_polarization_pairs_using_first_ballots_not_hidden_outcome():
    ballots = ["1", "2", "5", "3", "3", "3"]
    result, similar = _run("polarization", "similar", ballots)
    _, different = _run("polarization", "different", ballots)
    assert similar[:3] == different[:3]
    assert "对方预测 2 档" in similar[3]
    assert "对方预测 5 档" in different[3]
    assert all("实际需求为" not in p for p in similar)
    assert result["initial"] == 2 / 3 and result["extreme"] == 0
