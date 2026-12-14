"""Paired policy accounting and the research workbench endpoint."""

from unittest.mock import Mock

import pytest

from gaworld.apps import research_api
from gaworld.research import economic_policy as ep

PEOPLE = [
    {"id": 1, "employment": "employed", "monthly_income": 9000},
    {"id": 2, "employment": "unemployed", "monthly_income": 0},
    {"id": 3, "employment": "not_in_labor_force", "job": "已退休", "monthly_income": 1000},
    {"id": 4, "employment": "employed", "monthly_income": None},
]
CFG = {"economy": {"social_insurance": {"enabled": False}}}


def run(monkeypatch, config=CFG, **overrides):
    monkeypatch.setattr(ep, "economic_population", lambda city: PEOPLE)
    monkeypatch.setattr(ep, "base_config", lambda: config)
    payload = {"lever": "unemployment_benefit_daily", "value": 20, "budget": 600, **overrides}
    return research_api.handle_post("/api/research/policy/economic-test", payload)


def test_direct_transfer_and_budget_boundary(monkeypatch):
    report, status = run(monkeypatch)
    assert status == 200
    assert (report["included"], report["excluded"]) == (3, 1)
    assert report["delta"]["net_cost"] == report["delta"]["disposable"] == 600
    assert report["delta"]["transfers"] == 600
    assert (report["gained"], report["unchanged"], report["lost"]) == (1, 2, 0)
    assert report["within_budget"]
    assert report["recommended_value"] == 20
    assert len(report["options"]) == 1
    assert not run(monkeypatch, budget=599.99)[0]["within_budget"]


def test_options_share_baseline_and_keep_primary_report(monkeypatch):
    population = Mock(return_value=PEOPLE)
    config = Mock(return_value=CFG)
    arm = Mock(wraps=ep._arm)
    monkeypatch.setattr(ep, "economic_population", population)
    monkeypatch.setattr(ep, "base_config", config)
    monkeypatch.setattr(ep, "_arm", arm)
    report = ep.experiment(
        {
            "city": "sample",
            "lever": "unemployment_benefit_daily",
            "value": 20,
            "alternatives": [0, 10, 12.01, 12, 8],
            "budget": 360,
        }
    )
    population.assert_called_once_with("sample")
    config.assert_called_once_with()
    assert arm.call_count == 6  # baseline and five unique changes
    assert not report["within_budget"]
    assert report["recommended_value"] == 12
    options = report["options"]
    assert [r["value"] for r in options] == [20, 0, 10, 12.01, 12, 8]
    assert options[0] == {k: v for k, v in report.items() if k not in {"options", "recommended_value"}}
    assert [r["delta"]["disposable"] for r in options] == [600, 0, 300, 360.30, 360, 240]
    assert [r["within_budget"] for r in options] == [False, True, True, False, True, True]
    assert all(r["control"] == report["control"] for r in options)
    assert all((r["included"], r["excluded"]) == (3, 1) for r in options)
    assert options[1]["unchanged"] == 3
    assert options[4]["groups"] == [
        {"status": "employed", "n": 1, "mean_change": 0},
        {"status": "retired", "n": 1, "mean_change": 0},
        {"status": "unemployed", "n": 1, "mean_change": 360},
    ]


def test_tax_candidates_can_improve_at_zero_and_ties_use_input_order(monkeypatch):
    report, status = run(monkeypatch, lever="income_tax_rate_scale", value=1.2, alternatives=[0.8, 0])
    assert status == 200
    assert report["recommended_value"] == 0
    report, status = run(monkeypatch, lever="income_tax_exemption", value=11000, alternatives=[9500, 9000])
    assert status == 200
    assert report["recommended_value"] == 11000


def test_equal_gains_favor_fewer_losses_then_lower_cost(monkeypatch):
    def arm(economy, rules, residents):
        # Isolate the tie-breaks with synthetic outcomes, in cents.
        value = rules.get("unemployment_benefit_daily", 0)
        incomes, cost = {
            0: ([100, 100, 100], 0),
            1: ([99, 101, 110], 8),
            2: ([100, 100, 110], 10),
            3: ([100, 100, 110], 9),
        }[value]
        return {"disposable": sum(incomes), "tax": 0, "transfers": cost, "net_cost": cost}, incomes

    monkeypatch.setattr(ep, "_arm", arm)
    report, status = run(monkeypatch, value=1, alternatives=[2, 3])
    assert status == 200
    assert report["recommended_value"] == 3


def test_no_recommendation_without_affordable_gain(monkeypatch):
    report, status = run(monkeypatch, budget=299.99, alternatives=[0, 10])
    assert status == 200
    assert report["recommended_value"] is None
    report, status = run(monkeypatch, lever="income_tax_exemption", value=4500, alternatives=[0, 5000])
    assert status == 200
    assert all(r["within_budget"] for r in report["options"])
    assert report["recommended_value"] is None


def test_baseline_and_reduction(monkeypatch):
    cfg = {
        **CFG,
        "public_sector": {
            "enabled": True,
            "government": "g",
            "governments": {"g": {"policies": {"basic_income_daily": 10, "pension_daily": 4}}},
        },
    }
    report, _ = run(monkeypatch, cfg, lever="basic_income_daily", value=0, budget=0)
    assert report["baseline_value"] == 10
    assert report["control"]["transfers"] == 1020
    assert report["candidate"]["transfers"] == 120
    assert report["lost"] == 3
    assert report["delta"]["net_cost"] == -900
    assert report["recommended_value"] is None


def test_tax_and_paired_null(monkeypatch):
    report, _ = run(monkeypatch, lever="income_tax_exemption", value=6000)
    assert report["delta"]["tax"] == -30
    assert report["delta"]["disposable"] == report["delta"]["net_cost"] == 30
    report, _ = run(monkeypatch, lever="income_tax_exemption", value=5000)
    assert not any(report["delta"].values())
    assert report["unchanged"] == 3


@pytest.mark.parametrize(
    "overrides",
    [
        {"lever": "bogus"},
        {"value": -1},
        {"value": float("nan")},
        {"value": True},
        {"value": 10001},
        {"budget": None},
        {"budget": -1},
        {"budget": 0.001},
        {"alternatives": None},
        {"alternatives": "1,2"},
        {"alternatives": [1, 2, 3, 4, 5, 6, 7, 8]},
        {"alternatives": [1, 1.0]},
        {"alternatives": [20.0]},
        {"alternatives": [True]},
        {"alternatives": ["3"]},
        {"alternatives": [-0.01]},
        {"alternatives": [0.001]},
        {"alternatives": [float("inf")]},
        {"lever": "income_tax_rate_scale", "value": 0.5, "alternatives": [2.01]},
        {"city": "../private"},
    ],
)
def test_invalid_requests(monkeypatch, overrides):
    assert run(monkeypatch, **overrides)[1] == 400


def test_world_roster_and_legacy_profile_income(tmp_path, monkeypatch):
    from gaworld.interview import roster

    csv = tmp_path / "agents.csv"
    profiles = tmp_path / "profiles.md"
    csv.write_text("id,monthly_income,employment\n1,,employed\n2,0,unemployed\n3,,employed\n")
    profiles.write_text(
        "## Profile 01｜甲\n**教育与收入背景**：月收入约 9,000 元。\n"
        "## Profile 02｜乙\n**教育与收入背景**：月收入约 2,000 元。\n"
        "## Profile 03｜丙\n**教育与收入背景**：收入波动。\n"
    )
    monkeypatch.setattr(roster, "_recruitment_paths", lambda _: (csv, profiles))
    monkeypatch.setattr(ep, "base_config", lambda: CFG)
    report = ep.experiment({"lever": "basic_income_daily", "value": 1.01, "budget": 60.60})
    assert report["included"] == 2
    assert report["excluded"] == 1
    assert report["delta"]["transfers"] == 60.60
    assert report["within_budget"]
    assert report["control"]["disposable"] == 8925


def test_no_usable_residents(monkeypatch):
    monkeypatch.setattr(ep, "economic_population", lambda _: [])
    monkeypatch.setattr(ep, "base_config", lambda: CFG)
    body, code = research_api.handle_post(
        "/api/research/policy/economic-test", {"lever": "basic_income_daily", "budget": 0, "value": 10}
    )
    assert code == 400
    assert body["error"]
