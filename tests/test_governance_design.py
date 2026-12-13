"""Design admission, paired inference and fail-closed model decisions."""

import json
from unittest.mock import Mock

import pytest

from gaworld.research import governance as gov

BASE = {"scenario": "cascade", "interventions": ["board"], "seed": 15}


@pytest.mark.parametrize(
    "fields",
    [
        {"scenario": []},
        {"mode": "guess"},
        {"interventions": []},
        {"interventions": ["board", "board"]},
        {"interventions": ["raw", "owner"]},
        {"interventions": [None]},
        {"interventions": "raw"},
        {"team_size": 2},
        {"team_size": 13},
        {"team_size": 4.0},
        {"seed": -1},
        {"seed": 2**31},
        {"trials": True},
        {"trials": "10"},
        {"trials": 0},
        {"trials": 101},
        {"mode": "llm", "provider": ["invalid"]},
        {"mode": "llm", "interventions": ["custom"], "custom_rule": "  "},
        {"mode": "llm", "interventions": ["custom"], "custom_rule": "x" * 401},
    ],
)
def test_reject_ambiguous_or_out_of_range_design(fields):
    with pytest.raises(ValueError):
        gov.validate({**BASE, **fields})


def test_mode_switch_never_silently_replaces_the_decision_maker():
    decide = Mock()
    with pytest.raises(ValueError):
        gov.run(BASE, decide=decide)
    with pytest.raises(ValueError):
        gov.run({**BASE, "mode": "llm"})
    decide.assert_not_called()


def test_budget_includes_control_and_all_rounds_before_the_first_decision():
    config = {
        "scenario": "coordination",
        "mode": "llm",
        "team_size": 5,
        "trials": 4,
        "interventions": ["owner", "backup"],
        "max_decisions": 1,  # client estimates cannot override the actual design
    }
    decide = Mock(return_value='{"action":"wait"}')
    with pytest.raises(ValueError):
        gov.run({**config, "trials": 5}, decide=decide)
    decide.assert_not_called()
    progress = []
    result = gov.run(config, decide=decide, progress=lambda fraction, _: progress.append(fraction))
    assert result["config"]["max_decisions"] == gov.MAX_CALLS == 5 * 4 * 4 * 3
    assert result["decisions"] == decide.call_count == gov.MAX_CALLS
    assert progress == [i / gov.MAX_CALLS for i in range(1, gov.MAX_CALLS + 1)]


def test_more_arms_change_order_but_not_the_paired_environment_or_control():
    design = {**BASE, "trials": 12, "interventions": ["raw", "board"]}
    full = gov.run(design)
    partial = gov.run({**design, "interventions": ["board"]})
    assert full == gov.run(design)
    assert full["config"]["max_decisions"] == 0
    assert full["decisions"] == 6 * 12 * 3
    assert len({tuple(t["order"]) for t in full["trials"]}) > 1
    for arm in ("control", "board"):
        assert full["summary"][arm] == partial["summary"][arm]
    for i, (whole, subset) in enumerate(zip(full["trials"], partial["trials"], strict=True)):
        assert whole["seed"] == subset["seed"] == BASE["seed"] + i
        assert sorted(whole["order"]) == ["board", "control", "raw"]
        assert len({values["signal_accuracy"] for values in whole["metrics"].values()}) == 1
        assert bool(whole["traces"]) == (i < gov.TRACE_TRIALS)
        for arm in ("control", "board"):
            assert whole["metrics"][arm] == subset["metrics"][arm]
            assert whole["traces"].get(arm) == subset["traces"].get(arm)


def test_seed_wrap_keeps_each_trial_replayable_as_an_independent_design():
    last = 2**31 - 1
    trials = gov.run({**BASE, "seed": last, "trials": 3})["trials"]
    assert [trial["seed"] for trial in trials] == [last, 0, 1]
    for trial in trials:
        replay = gov.run({**BASE, "seed": trial["seed"], "trials": 1})
        assert replay["trials"] == [trial]


def test_bootstrap_resamples_matched_differences_and_counts_ties_neither_way(monkeypatch):
    def fixed_outcomes(trial):
        i = trial.seed - BASE["seed"]
        # Both arms vary by seed but their difference is constant. An
        # unpaired bootstrap would spuriously produce a nonzero width.
        treated = trial.arm != "control"
        return {
            "accuracy": (i % 2) / 2 + 0.25 * treated,
            "late_accuracy": 0,
            "override": [0, 0.5, 0.5, 1, 0][i % 5] if treated else 0.5,
            "signal_accuracy": 0.5,
        }

    monkeypatch.setattr(gov.cascade, "simulate", fixed_outcomes)
    nine = gov.run({**BASE, "trials": 9})["summary"]
    assert nine["board"]["accuracy"]["interval"] is None
    ten = gov.run({**BASE, "trials": 10})["summary"]
    assert ten["control"]["accuracy"] == {"mean": 0.25}
    assert ten["board"]["accuracy"] == {
        "mean": 0.5,
        "delta": 0.25,
        "better": 10,
        "worse": 0,
        "interval": [0.25, 0.25],
    }
    lower = ten["board"]["override"]
    assert (lower["better"], lower["worse"]) == (4, 2)
    assert lower["delta"] == pytest.approx(-0.1)
    assert lower["interval"][0] < lower["delta"] < lower["interval"][1]


@pytest.mark.parametrize("invalid", ["", "not JSON", "{}", '{"action":[]}', '{"action":"not_an_option"}'])
def test_invalid_model_decision_aborts_the_entire_comparison(invalid):
    decide = Mock(side_effect=['{"action":"a"}', invalid])
    progress = Mock()
    with pytest.raises(ValueError, match="有效动作"):
        gov.run({**BASE, "mode": "llm"}, decide=decide, progress=progress)
    assert decide.call_count == 2
    progress.assert_called_once()


def test_custom_convention_changes_only_its_own_prompt_and_preserves_control_visibility():
    rule = "核实私有单据后再作答"
    config = {**BASE, "mode": "llm", "interventions": ["custom", "raw"], "custom_rule": rule}
    decide = Mock(return_value=json.dumps({"action": "a", "reason": "x" * 300}))
    before = gov.catalog()
    result = gov.run(config, decide=decide)
    assert gov.catalog() == before
    assert result["design"]["instructions"]["custom"] == rule
    trial = result["trials"][0]
    assert trial["metrics"]["custom"] == trial["metrics"]["control"]
    traces = trial["traces"]
    assert rule not in json.dumps([traces["control"], traces["raw"]], ensure_ascii=False)
    for control, custom in zip(traces["control"], traces["custom"], strict=True):
        if not control["agent"]:
            assert control == custom
            continue
        assert custom["observations"].startswith(control["observations"])
        assert rule in custom["observations"]
        assert len(custom["reason"]) == 240
