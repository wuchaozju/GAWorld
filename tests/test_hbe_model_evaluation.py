"""Hand-authored oracles detect generator omissions and private-home leaks."""

from gaworld.human_behavior import model_evaluation


def test_candidate_oracles_and_blocked_model_value(tmp_path):
    result = model_evaluation.offline(tmp_path / "evaluation")
    assert result["candidate_coverage_passed"]
    assert result["model_value_status"] == "blocked"
    assert not result["recommend_llm"]
    assert all(row["heuristic"]["legal"] for row in result["cases"])
    assert all(row["heuristic"]["goal_met"] for row in result["cases"])
    closing = next(row for row in result["cases"] if row["case"] == "closing_work")
    assert closing["heuristic"]["duration_s"] == 60


def test_independent_oracles_detect_a_missing_candidate(tmp_path, monkeypatch):
    from gaworld.human_behavior import routing

    original = routing.candidates
    monkeypatch.setattr(
        routing, "candidates", lambda obs: [row for row in original(obs) if row["activity_code"] != "meal"]
    )
    result = model_evaluation.offline(tmp_path / "evaluation")
    assert not result["candidate_coverage_passed"]
    assert any("meal:home0" in row["missing"] for row in result["cases"])
