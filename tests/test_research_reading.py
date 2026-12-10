"""Reader summaries use recorded evidence, including its limits."""

import pytest

from gaworld.research import reading
from gaworld.research.report import render_study_markdown


def test_plan_summary_explains_selected_comparison_without_inventing_cost():
    plan = {
        "research_questions": ["Does support reduce stress?"],
        "designs": [
            {
                "name": "Core",
                "population": "20 residents",
                "timeline": "5 days",
                "conditions": [
                    {"name": "Control", "manipulation": "none"},
                    {"name": "Support", "manipulation": "grant"},
                ],
                "measures": [{"name": "Stress", "operationalization": "mean state"}],
            },
            {"name": "Extension", "population": "40 residents", "timeline": "10 days"},
        ],
        "recommended_design": 0,
    }
    brief = reading.plan_summary(plan)
    assert "20 residents" in str(brief)
    assert "Control" in str(brief) and "Support" in str(brief)
    assert "40 residents" in str(reading.plan_summary(plan, 1))
    assert "未提供" in str(brief)


def test_results_explain_verdict_and_direction_only_limit():
    study = {
        "protocol": {"hypotheses": [{"id": "H1", "statement": "Support lowers stress"}]},
        "evaluation": {
            "hypotheses": [
                {
                    "id": "H1",
                    "statement": "Support lowers stress",
                    "verdict": "inconclusive",
                    "direction_only": True,
                    "mean_effect": -0.2,
                    "reasons": ["只有一个种子"],
                }
            ],
            "quality": {"issues": []},
        },
    }
    brief = reading.study_summary(study)
    assert brief["findings"][0]["verdict"] == "inconclusive"
    assert "只有一个种子" in brief["findings"][0]["evidence"]
    assert "大小" in brief["findings"][0]["limit"]
    assert "真实" in brief["notice"]


def test_missing_results_are_not_described_as_a_null_effect():
    for stage in ["protocol", "running", "error"]:
        brief = reading.study_summary({"stage": stage, "error": "interrupted"})
        assert brief["findings"] == []
        assert "无效" not in brief["lead"]
        assert brief["next"]


def test_english_summary_and_markdown_share_reading_order():
    brief = reading.study_summary(
        {
            "language": "en",
            "stage": "evaluated",
            "evaluation": {
                "hypotheses": [{"id": "H1", "verdict": "supported", "reasons": ["paired evidence"]}]
            },
        }
    )
    markdown = reading.markdown(brief)
    assert markdown.startswith("## At a glance")
    assert "Supported in this simulation" in markdown
    assert "paired evidence" in markdown
    assert "real people" in markdown


def scored_study(**changes):
    row = {
        "id": "H1",
        "statement": "补贴降低压力",
        "measure": "stress",
        "measure_label": "压力",
        "measure_grade": "b",
        "direction": "decrease",
        "treatment": "grant",
        "control": "base",
        "aggregation": "final",
        "verdict": "supported",
        "min_effect": 0.02,
        "mean_effect": -0.12,
        "effects": [
            {"seed": 42, "effect": -0.1, "treatment_value": 0.4, "control_value": 0.5},
            {"seed": 43, "effect": -0.14, "treatment_value": 0.36, "control_value": 0.5},
            {"seed": 44, "effect": None},
        ],
        "seeds_with_data": 2,
        "seed_ci": [-0.37, 0.13],
        **changes,
    }
    return {
        "stage": "evaluated",
        "protocol": {
            "conditions": [{"id": "grant", "label": "发放补贴"}, {"id": "base", "label": "原有政策"}],
            "validity": {"seeds": [42, 43, 44]},
        },
        "evaluation": {"hypotheses": [row]},
    }


def test_reader_can_trace_one_verdict_and_its_uncertainty_in_the_download():
    study = scored_study()
    brief = reading.study_summary(study)
    finding = brief["findings"][0]
    assert finding["verdict"] == "supported"  # the cross-seed CI is informative, not a new verdict rule
    assert all(word in finding["comparison"] for word in ("发放补贴", "原有政策", "压力", "末次"))
    observed = " ".join(finding["observations"])
    assert all(word in observed for word in ("低", "0.12", "0.38", "0.5", "2", "3"))
    uncertainty = " ".join(finding["uncertainty"])
    assert all(word in uncertainty for word in ("95%", "-0.37", "0.13", "包含 0"))
    report = render_study_markdown(study)
    for sentence in [finding["comparison"], *finding["observations"], *finding["uncertainty"]]:
        assert sentence in report


def test_single_seed_paired_interval_is_not_a_cross_seed_interval():
    study = scored_study(
        effects=[
            {
                "seed": 42,
                "effect": 0,
                "paired": {"ci_low": -0.08, "ci_high": 0.03, "n": 12, "q_value": 0.4},
            }
        ],
        mean_effect=0,
        seeds_with_data=1,
        seed_ci=None,
        verdict="inconclusive",
    )
    finding = reading.study_summary(study)["findings"][0]
    text = " ".join(finding["uncertainty"])
    assert all(word in text for word in ("1 次", "12", "居民", "-0.08", "0.03"))
    assert "差值为 0" in " ".join(finding["observations"])


@pytest.mark.parametrize("extra", [{"direction_only": True}, {"measure_grade": "?"}, {"measure_grade": "c"}])
def test_direction_only_reports_sign_and_repeatability_without_effect_size(extra):
    finding = reading.study_summary(scored_study(**extra))["findings"][0]
    shown = " ".join(finding["observations"] + finding["uncertainty"])
    assert "低" in shown and "包含 0" in shown and "方向" in finding["limit"]
    assert "0.12" not in shown and "-0.37" not in shown


def test_incomparable_runs_do_not_get_an_interpretable_pooled_interval():
    study = scored_study(verdict="inconclusive")
    study["evaluation"]["comparability"] = {"mixed_runtime": True}
    finding = reading.study_summary(study)["findings"][0]
    shown = " ".join(finding["observations"] + finding["uncertainty"])
    assert "模型" in shown and "-0.37" not in shown and "0.12" not in shown


def test_english_reading_explains_a_contradiction_and_missing_placebo():
    study = scored_study(direction="increase", verdict="contradicted", seed_ci=[-0.24, -0.01], noise=None)
    study["language"] = "en"
    finding = reading.study_summary(study)["findings"][0]
    assert finding["text"] == "Opposite to the prediction"
    assert "Treatment (发放补贴) vs. control (原有政策)" in finding["comparison"]
    assert "0 of 2" in " ".join(finding["observations"])
    assert "lies below zero" in finding["uncertainty"][0]
    assert any("No placebo" in note for note in finding["uncertainty"])


def test_missing_one_group_value_does_not_create_group_means():
    study = scored_study()
    del study["evaluation"]["hypotheses"][0]["effects"][1]["control_value"]
    observation = reading.study_summary(study)["findings"][0]["observations"][0]
    assert "0.12" in observation and "0.38" not in observation


def test_unmeasured_and_legacy_missing_values_stay_distinct_from_measured_zero():
    finding = reading.study_summary(
        scored_study(verdict="unmeasured", effects=[], seeds_with_data=0, mean_effect=None, seed_ci=None)
    )["findings"][0]
    assert "缺少" in " ".join(finding["uncertainty"])
    assert "差值为 0" not in " ".join(finding["observations"])
    legacy = {"id": "H1", "verdict": "inconclusive", "reasons": ["older record"]}
    study = {"language": "en", "evaluation": {"hypotheses": [legacy]}}
    finding = reading.study_summary(study)["findings"][0]
    assert "not recorded" in " ".join(finding["uncertainty"]).lower()
    assert "0 runs" not in str(finding)


@pytest.mark.parametrize(
    ("changes", "seeds", "kind"),
    [
        ({"seeds_with_data": 1, "effects": [{"seed": 42, "effect": -0.1}]}, [42], "repeat"),
        ({}, [42, 43, 44], "data"),
        ({"verdict": "unmeasured", "effects": [], "seeds_with_data": 0}, [42], "data"),
        ({"effects": [{"seed": 42, "effect": -0.2}, {"seed": 43, "effect": 0.05}]}, [42, 43], "repeat"),
        (
            {"effects": [{"seed": 42, "effect": -0.1}, {"seed": 43, "effect": -0.14}], "min_effect": 0.2},
            [42, 43],
            "design",
        ),
    ],
)
def test_insufficient_evidence_has_a_specific_next_action(changes, seeds, kind):
    study = scored_study(**{"verdict": "inconclusive", **changes})
    study["protocol"]["validity"]["seeds"] = seeds
    study["protocol"]["hypotheses"] = [{"id": "H1", "statement": "补贴降低压力"}]
    finding = reading.study_summary(study)["findings"][0]
    action = finding.get("follow_up") or {}
    assert action.get("kind") == kind
    assert action["reason"] in render_study_markdown(study)
    assert action["label"]


def test_resolved_verdict_has_no_follow_up_and_legacy_defaults_to_data():
    assert not reading.study_summary(scored_study())["findings"][0].get("follow_up")
    legacy = {"language": "en", "evaluation": {"hypotheses": [{"id": "H2", "verdict": "inconclusive"}]}}
    action = reading.study_summary(legacy)["findings"][0].get("follow_up") or {}
    assert action.get("kind") == "data" and "data" in action["label"].lower()


def test_quality_recommendation_scoped_to_the_comparison_and_seed_limit():
    study = scored_study(verdict="inconclusive")
    h = study["evaluation"]["hypotheses"][0]
    study["protocol"]["hypotheses"] = [{"id": "H1"}]
    h.update(effects=h["effects"][:2])
    study["protocol"]["validity"]["seeds"] = [42, 43]
    quality = {
        "issues": [
            {"condition": "other", "issue": "world failed"},
            {"measure": "emotion", "issue": "constant measure"},
            {"issue": "指标 情绪（emotion）一个数都没有"},
            {"seed": 42, "condition": "grant", "scope": "survey", "issue": "这个世界没有问卷结果"},
        ]
    }
    study["evaluation"]["quality"] = quality

    def advice():
        return reading.study_summary(study)["findings"][0]["follow_up"]

    assert advice()["kind"] == "repeat"
    relevant = {"measure": "stress", "issue": "stress did not vary"}
    quality["issues"].append(relevant)
    assert advice()["issues"] == [relevant]
    quality["issues"] = []
    study["evaluation"]["comparability"] = {"mixed_runtime": True}
    assert advice()["kind"] == "data"
    study["evaluation"]["comparability"] = {}
    study["protocol"]["validity"]["seeds"] = list(range(5))
    h.update(seeds_with_data=5, effects=[{"seed": n, "effect": 0.1} for n in range(5)])
    assert advice()["kind"] == "design"
    study["protocol"]["purpose"] = "exploratory"
    assert "探索" in advice()["reason"]
