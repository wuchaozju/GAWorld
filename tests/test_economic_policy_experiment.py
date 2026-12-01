"""Paired policy accounting and the research workbench endpoint."""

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
    assert not run(monkeypatch, budget=599.99)[0]["within_budget"]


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
