"""The manuscript's numbers come from the study; the prose may not invent them."""

from gaworld.research import manuscript


def protocol():
    return {
        "title": "压力与睡眠",
        "kind": "parallel_worlds",
        "sim_days": 7,
        "execution_mode": "daily_brief",
        "purpose": "confirmatory",
        "sample": {"agent_ids": [1, 2]},
        "validity": {"seeds": [42, 43]},
        "conditions": [
            {"id": "base", "label": "基线", "role": "baseline", "events": [], "config": {}},
            {"id": "treat", "label": "处理", "role": "treatment", "events": [], "config": {}},
        ],
        "measures": [{"id": "stress"}],
        "hypotheses": [
            {
                "id": "H1",
                "statement": "处理组压力更低",
                "measure": "stress",
                "control": "base",
                "treatment": "treat",
                "direction": "decrease",
                "aggregation": "mean",
                "min_effect": 0.01,
            }
        ],
    }


def evaluation():
    return {
        "execution_mode": "daily_brief",
        "seeds": [42, 43],
        "hypotheses": [
            {
                "id": "H1",
                "verdict": "supported",
                "direction": "decrease",
                "mean_effect": -0.42,
                "seed_ci": [-0.7, -0.15],
                "seeds_with_data": 2,
                "direction_only": False,
                "measure_label": "压力",
                "effects": [{"seed": 42, "effect": -0.4}, {"seed": 43, "effect": -0.44}],
            }
        ],
        "summary": {"supported": 1},
        "comparability": {"mixed": False, "mixed_runtime": False, "epochs": {42: 1, 43: 1}},
    }


def test_slots_are_a_flat_view_of_the_evaluation():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)
    assert slots["H1.verdict"] == "supported"
    assert slots["H1.mean"] == -0.42
    assert slots["H1.seed_ci"] == [-0.7, -0.15]
    assert slots["H1.seeds_with_data"] == 2


def test_a_token_resolves_and_an_unknown_one_does_not():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)
    text, unknown = manuscript.resolve_tokens("效应为 {{H1.mean}}，另一个 {{H9.mean}}", slots)
    assert "-0.42" in text
    assert unknown == ["H9.mean"]


def test_a_bare_number_in_the_prose_is_flagged():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)
    text = manuscript.resolve_tokens("效应为 {{H1.mean}}，而样本量是 12 人", slots)
    unbound = manuscript.unbound_numbers(text, slots)
    assert "12" in unbound


def test_the_results_section_is_a_table_with_the_studys_numbers():
    sections = manuscript.code_sections(protocol(), evaluation(), None, None)
    results = sections["results"]
    assert "H1" in results
    assert "-0.42" in results
    assert "supported" in results


def test_the_method_section_says_it_is_a_simulation():
    sections = manuscript.code_sections(protocol(), evaluation(), None, None)
    assert "仿真" in sections["method"]


def test_the_model_only_writes_the_abstract_and_the_discussion():
    result = manuscript.build(
        protocol(),
        evaluation(),
        None,
        {"verdict": "publishable", "checks": [], "warnings": []},
        prose={"abstract": "本研究发现处理组压力更低（{{H1.mean}}）。", "discussion": "机制可能与作息有关。"},
    )
    text = result["markdown"]
    assert "## 2 方法" in text
    assert "## 3 结果" in text
    assert "## 5 局限" in text
    assert "## 6 结论" in text
    assert "-0.4200" in text


def test_an_unresolvable_token_falls_back_to_the_code_template():
    result = manuscript.build(
        protocol(),
        evaluation(),
        None,
        None,
        prose={"abstract": "效应 {{H9.mean}} 很大。", "discussion": "讨论。"},
    )
    text = result["markdown"]
    assert "{{H9.mean}}" not in text
    assert "本摘要由代码模板生成" in text


def test_a_bare_number_in_the_prose_is_listed_as_a_warning():
    result = manuscript.build(
        protocol(),
        evaluation(),
        None,
        None,
        prose={"abstract": "效应 {{H1.mean}}，样本 12 人。", "discussion": "讨论。"},
    )
    assert "12" in result["warnings"]["unbound_numbers"]


def test_a_not_publishable_study_cannot_be_exported_as_a_submission():
    result = manuscript.build(
        protocol(),
        evaluation(),
        None,
        {"verdict": "not_publishable", "checks": [], "warnings": []},
        prose={},
    )
    assert result["submission_ready"] is False
    assert "not_publishable" in result["markdown"]


def test_write_prose_returns_the_two_model_sections():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)
    prose = manuscript.write_prose(
        protocol(),
        evaluation(),
        slots,
        lambda prompt: '{"abstract": "摘要。", "discussion": "讨论。"}',
    )
    assert prose["abstract"] == "摘要。"
    assert prose["discussion"] == "讨论。"


def test_write_prose_survives_a_model_that_fails():
    slots = manuscript.build_slots(protocol(), evaluation(), None, None)

    def boom(prompt):
        raise RuntimeError("no model today")

    assert manuscript.write_prose(protocol(), evaluation(), slots, boom) == {}


def test_writer_sees_the_comparison_and_verdict_but_not_raw_data_or_numeric_results():
    design = protocol()
    design["sample"]["agent_ids"] = [7654321]
    design["conditions"][0]["config"] = {"private": "omit-me"}
    scores = evaluation()
    scores["hypotheses"][0]["verdict"] = "contradicted"
    slots = manuscript.build_slots(design, scores, None, None)
    prompt = manuscript.build_prompt(design, scores, slots)
    for expected in ("压力与睡眠", "处理组压力更低", "基线", '"verdict": "contradicted"', "{{H1.mean}}"):
        assert expected in prompt
    for excluded in ("7654321", "omit-me", "-0.42"):
        assert excluded not in prompt


def test_no_model_still_produces_a_study_specific_draft():
    design = protocol()
    design["sample"]["agent_ids"] = []
    scores = evaluation()
    scores["hypotheses"][0].update(verdict="contradicted", mean_effect=0.42, seed_ci=[0.15, 0.7])
    review = {
        "audit_degraded": True,
        "verdict": "major_revision",
        "warnings": ["审稿人模型调用失败：private-detail"],
        "checks": [{"status": "insufficient", "label": "重复次数"}],
        "severity_counts": {"major": 1},
    }
    result = manuscript.build(design, scores, None, review)
    sections = result["sections"]
    assert "由研究者补写" not in result["markdown"]
    assert "压力" in sections["introduction"] and "基线" in sections["introduction"]
    assert "全体" in sections["method"] and "0 位居民" not in sections["abstract"]
    assert "仅" in sections["method"] and "代码检查" in sections["method"]
    assert "与预测相反" in sections["conclusion"] and "与预测相反" in sections["abstract"]
    assert "压力" in sections["discussion"] and "高" in sections["discussion"]
    assert "private-detail" not in result["markdown"]
    assert "重复次数" in result["markdown"] and "重要问题 1 项" in result["markdown"]


def test_unsafe_prose_falls_back_independently_and_keeps_warnings():
    scores = evaluation()
    scores["hypotheses"][0].update(verdict="inconclusive", direction_only=True)
    result = manuscript.build(
        protocol(),
        scores,
        None,
        None,
        prose={"abstract": "本次研究有12345人。", "discussion": "差值为{{H1.mean}}，另有{{H9.mean}}。"},
    )
    assert "12345" not in result["markdown"]
    assert "{{" not in result["markdown"]
    assert "证据不足" in result["sections"]["abstract"]
    assert "方向" in result["sections"]["discussion"]
    assert "-0.4200" not in result["markdown"]
    assert result["warnings"]["unresolved_tokens"] == ["H1.mean", "H9.mean"]
    assert result["warnings"]["unbound_numbers"] == ["12345"]


def test_missing_measurements_and_valid_model_sections_remain_distinct():
    scores = evaluation()
    scores["hypotheses"][0].update(
        verdict="unmeasured",
        direction_only=True,
        mean_effect=None,
        seed_ci=None,
        seeds_with_data=0,
        effects=[],
    )
    result = manuscript.build(protocol(), scores, None, None, prose={"discussion": "请检查缺失的测量。"})
    assert "缺少可比较的测量" in result["sections"]["conclusion"]
    assert "仅看方向" not in result["sections"]["results"]
    assert result["sections"]["discussion"] == "请检查缺失的测量。"


def test_direction_only_does_not_leak_magnitude_through_a_batch_slot():
    scores = evaluation()
    scores["hypotheses"][0]["direction_only"] = True
    comparison = {
        "groups": [{"hypothesis": "H1", "provider": "pilot", "city": "city", "mean": -0.42}],
        "contrasts": [{"kind": "city", "hypothesis": "H1", "left": "A", "right": "B", "difference": 1.8}],
    }
    prompt = manuscript.build_prompt(
        protocol(), scores, manuscript.build_slots(protocol(), scores, comparison, None)
    )
    for forbidden in (
        "{{H1.mean}}",
        "{{H1.effect[42]}}",
        "{{batch.pilot.city.H1.mean}}",
        "{{contrast.city.H1.A.B.difference}}",
    ):
        assert forbidden not in prompt
    assert "{{H1.seeds_with_data}}" in prompt
    results = manuscript.build(protocol(), scores, comparison, None)["sections"]["results"]
    assert "仅看方向" in results and "+1.8000" not in results
