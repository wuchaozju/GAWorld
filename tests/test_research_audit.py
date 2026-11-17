"""The deterministic half of the critique: fourteen checks, code-decided."""

from gaworld.research import audit


def evaluation(**over):
    base = {
        "execution_mode": "daily_brief",
        "seeds": [42],
        "hypotheses": [
            {
                "id": "H1",
                "verdict": "supported",
                "direction": "decrease",
                "mean_effect": -0.4,
                "seed_ci": [-0.6, -0.2],
                "seeds_with_data": 1,
                "direction_only": False,
                "effects": [{"seed": 42, "effect": -0.4}],
            }
        ],
        "summary": {"supported": 1},
        "comparability": {"mixed": False, "mixed_runtime": False, "epochs": {42: 1}},
    }
    base.update(over)
    return base


def protocol(**over):
    base = {
        "title": "T",
        "hypotheses": [{"id": "H1", "measure": "stress", "direction": "decrease"}],
        "conditions": [
            {"id": "base", "role": "baseline", "config": {}},
            {"id": "treat", "role": "treatment", "config": {}},
        ],
        "notes": "",
    }
    base.update(over)
    return base


def context(**over):
    base = {
        "scope": "study",
        "protocol": protocol(),
        "evaluation": evaluation(),
        "comparison": None,
        "batch": None,
        "interpretation": {},
    }
    base.update(over)
    return audit.Context(**base)


def by_id(result, check_id):
    return next(row for row in result["checks"] if row["id"] == check_id)


def test_a01_flags_a_single_seed():
    result = audit.run_checks(context())
    assert by_id(result, "A01")["status"] == "detected"
    assert by_id(result, "A01")["severity"] == "major"


def test_a01_is_stable_with_two_seeds():
    result = audit.run_checks(
        context(
            evaluation=evaluation(
                seeds=[42, 43],
                hypotheses=[
                    {
                        "id": "H1",
                        "verdict": "supported",
                        "direction": "decrease",
                        "mean_effect": -0.4,
                        "seed_ci": [-0.6, -0.2],
                        "seeds_with_data": 2,
                        "direction_only": False,
                        "effects": [{"seed": 42, "effect": -0.4}, {"seed": 43, "effect": -0.5}],
                    }
                ],
            )
        )
    )
    assert by_id(result, "A01")["status"] == "stable"


def test_a04_flags_an_interval_that_includes_zero():
    result = audit.run_checks(
        context(evaluation=evaluation(hypotheses=[{**evaluation()["hypotheses"][0], "seed_ci": [-0.6, 0.2]}]))
    )
    assert by_id(result, "A04")["status"] == "detected"


def test_a05_is_not_applicable_to_a_single_study():
    assert by_id(audit.run_checks(context()), "A05")["status"] == "not_applicable"


def test_a10_is_fatal_when_the_epoch_is_mixed():
    result = audit.run_checks(
        context(evaluation=evaluation(comparability={"mixed": True, "mixed_runtime": False}))
    )
    row = by_id(result, "A10")
    assert row["status"] == "detected"
    assert row["severity"] == "fatal"


def test_a14_flags_a_measure_the_treatment_writes_directly():
    data = protocol()
    data["conditions"][1]["config"] = {"stress": {"enabled": True}}
    result = audit.run_checks(context(protocol=data))
    assert by_id(result, "A14")["status"] == "detected"


def test_a02_is_not_applicable_without_an_interpretation():
    assert by_id(audit.run_checks(context()), "A02")["status"] == "not_applicable"


def test_a02_fires_on_an_ungrounded_finding():
    result = audit.run_checks(
        context(interpretation={"findings": [{"hypothesis": "H9", "grounded": False, "cites_size": False}]})
    )
    assert by_id(result, "A02")["status"] == "detected"


def test_checks_never_call_a_model(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("the deterministic layer must not call a model")

    monkeypatch.setattr(audit, "call_llm", boom, raising=False)
    audit.run_checks(context())
