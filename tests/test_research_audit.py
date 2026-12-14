"""The deterministic half of the critique: fourteen checks, code-decided."""

import json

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


def test_a01_does_not_claim_a_repeat_for_an_unmeasured_hypothesis():
    scores = evaluation(hypotheses=[{"id": "H2", "verdict": "unmeasured", "seeds_with_data": 0}])
    detail = by_id(audit.run_checks(context(evaluation=scores)), "A01")["detail"]
    assert "H2" in detail and "不足两次" in detail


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


# ---------------------------------------------------------------------------
# The second layer: a model that may only annotate the checks
# ---------------------------------------------------------------------------


def test_model_objections_are_audited_by_the_code():
    ctx = context()
    checks = audit.run_checks(ctx)
    answer = {
        "objections": [
            {
                "anchor": {"kind": "check", "id": "A01"},
                "severity": "fatal",
                "objection": "换个模型结论可能就不成立",
                "why_it_matters": "结论依赖模型选择",
                "improvement": "用第二个模型重跑同一协议",
            },
            {
                "anchor": {"kind": "check", "id": "A99"},
                "severity": "fatal",
                "objection": "指向一个不存在的检查",
                "why_it_matters": "…",
                "improvement": "…",
            },
        ],
        "not_checked": ["没查交互效应"],
    }
    result = audit.critique(ctx, checks, lambda prompt: json.dumps(answer))
    first, second = result["objections"]
    assert first["grounded"] is True
    # A01 is detected and the code rates it major, so "fatal" is capped.
    assert first["severity"] == "major"
    assert second["grounded"] is False
    assert second["status"] == "unresolved"


def test_a_number_anchor_that_quotes_the_wrong_value_is_contradicted():
    ctx = context()
    checks = audit.run_checks(ctx)
    answer = {
        "objections": [
            {
                "anchor": {"kind": "number", "ref": "H1.mean", "value": -9.9},
                "severity": "major",
                "objection": "效应其实很小",
                "why_it_matters": "…",
                "improvement": "…",
            }
        ],
        "not_checked": [],
    }
    result = audit.critique(ctx, checks, lambda prompt: json.dumps(answer))
    objection = result["objections"][0]
    assert objection["status"] == "contradicted"


def test_a_healthy_study_has_no_deadbeat_objections():
    ctx = context()
    checks = audit.run_checks(ctx)
    result = audit.critique(ctx, checks, lambda prompt: '{"objections": [], "not_checked": []}')
    assert result["objections"] == []
    # The honesty field is mandatory: an answer that declares no blind spot
    # says so, rather than reading as "there are none".
    assert result["not_checked"] == ["（模型未说明盲区）"]


def test_an_objection_to_a_check_the_code_found_stable_is_capped_at_minor():
    ctx = context()
    checks = audit.run_checks(ctx)
    answer = {
        "objections": [
            {
                "anchor": {"kind": "check", "id": "A04"},
                "severity": "fatal",
                "objection": "这个区间还是太宽了",
                "why_it_matters": "…",
                "improvement": "…",
            }
        ],
        "not_checked": [],
    }
    # A04 is stable here (the interval excludes zero): the code looked and
    # found nothing, so the model may note a doubt but not call it serious.
    assert by_id(checks, "A04")["status"] == "stable"
    result = audit.critique(ctx, checks, lambda prompt: json.dumps(answer))
    objection = result["objections"][0]
    assert objection["status"] == "kept"
    assert objection["severity"] == "minor"
    assert "minor" in objection["note"]


def test_a_failing_reviewer_model_degrades_to_the_code_checks():
    ctx = context()
    checks = audit.run_checks(ctx)

    def boom(prompt):
        raise RuntimeError("no model today")

    result = audit.critique(ctx, checks, boom)
    assert result["objections"] == []
    assert result["audit_degraded"] is True
    assert result["warnings"]


def test_a_reviewer_that_answers_with_rubbish_degrades_too():
    ctx = context()
    checks = audit.run_checks(ctx)
    result = audit.critique(ctx, checks, lambda prompt: "not json at all")
    assert result["objections"] == []
    assert result["audit_degraded"] is True


def test_the_prompt_carries_the_checks_and_the_verdicts():
    ctx = context()
    checks = audit.run_checks(ctx)
    prompt = audit.build_prompt(ctx, checks)
    assert "A01" in prompt
    assert "H1" in prompt
    # The reviewer needs the code's numbers to argue about them.
    assert "-0.4" in prompt


# ---------------------------------------------------------------------------
# The verdict: the code grades, the model may only raise a problem
# ---------------------------------------------------------------------------


def test_the_verdict_is_the_codes_not_the_models():
    ctx = context()
    checks = audit.run_checks(ctx)
    assert audit.verdict_for(checks, {"objections": []})[0] == "major_revision"


def test_a_fatal_check_stops_publication():
    ctx = context(evaluation=evaluation(comparability={"mixed": True, "mixed_runtime": False}))
    checks = audit.run_checks(ctx)
    assert audit.verdict_for(checks, {"objections": []})[0] == "not_publishable"


def test_an_inconclusive_study_cannot_be_publishable():
    ctx = context(
        evaluation=evaluation(
            seeds=[42, 43],
            hypotheses=[
                {
                    "id": "H1",
                    "verdict": "inconclusive",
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
    checks = audit.run_checks(ctx)
    # The code's own checks find nothing here, so the gate that holds the
    # verdict back is the one that reads the hypotheses.
    assert by_id(checks, "A01")["status"] == "stable"
    verdict, _ = audit.verdict_for(checks, {"objections": []}, evaluation=ctx.evaluation)
    assert verdict != "publishable"


def test_a_clean_study_is_publishable():
    ctx = context(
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
    checks = audit.run_checks(ctx)
    assert audit.verdict_for(checks, {"objections": []})[0] == "publishable"


def test_the_audit_markdown_names_every_check():
    ctx = context()
    checks = audit.run_checks(ctx)
    text = audit.markdown(checks, {"objections": [], "not_checked": [], "audit_degraded": False})
    for check_id, _, _ in audit.CHECKS:
        assert check_id in text
    assert "发表判定" in text


def test_only_a_grounded_objection_moves_the_verdict():
    ctx = context(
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
    checks = audit.run_checks(ctx)
    assert audit.verdict_for(checks, {"objections": []}, evaluation=ctx.evaluation)[0] == "publishable"
    # An objection the code could not resolve does not count.
    unresolved = {
        "objections": [
            {"grounded": False, "status": "unresolved", "severity": "fatal", "objection": "没锚上"}
        ]
    }
    assert audit.verdict_for(checks, unresolved, evaluation=ctx.evaluation)[0] == "publishable"
    # Nor does one that contradicts what the code computed.
    contradicted = {
        "objections": [
            {"grounded": True, "status": "contradicted", "severity": "fatal", "objection": "与事实矛盾"}
        ]
    }
    assert audit.verdict_for(checks, contradicted, evaluation=ctx.evaluation)[0] == "publishable"
    # A grounded objection does count.
    kept = {
        "objections": [{"grounded": True, "status": "kept", "severity": "major", "objection": "指标可能不稳"}]
    }
    verdict, counts = audit.verdict_for(checks, kept, evaluation=ctx.evaluation)
    assert verdict == "major_revision"
    assert counts["major"] == 1
