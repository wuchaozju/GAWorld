"""Public-sector form edits are checked together against the simulation's rules."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from gaworld.accounts.context import WORLD
from gaworld.apps import external_systems_api as api
from gaworld.apps import world_paths


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.delenv("GAWORLD_CONFIG_OVERRIDES", raising=False)
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    path = tmp_path / "dashboard_config.json"
    monkeypatch.setattr(world_paths, "DASHBOARD_CONFIG_PATH", str(path))
    path.write_text('{"seed": 12}', encoding="utf-8")
    token = WORLD.set(None)
    try:
        yield path
    finally:
        WORLD.reset(token)


def _post(section):
    return api.handle_post("/api/external-systems/config", {"config": {"public_sector": section}})


def _policies(**levers):
    return {"governments": {"welfare": {"policies": levers}}}


def test_scheduled_changes_are_saved_in_the_order_a_coarse_step_must_apply_them(config):
    first = {"day": 4, "government": "welfare"}
    last = {"day": 27, "government": "minimal", "note": "第二届"}
    body, status = _post({"schedule": [last, first], "government": "baseline"})
    assert status == 200 and body["saved"]
    assert json.loads(config.read_text())["public_sector"]["schedule"] == [first, last]
    _post({"schedule": []})
    assert world_paths.effective_config()["public_sector"]["schedule"] == []


@pytest.mark.parametrize(
    "schedule",
    [
        {},
        None,
        ["welfare"],
        [{"government": "welfare"}],
        [{"day": 3}],
        [{"day": 3, "government": "unknown"}],
        [{"day": 0, "government": "baseline"}],
        [{"day": -1, "government": "baseline"}],
        [{"day": 1.5, "government": "baseline"}],
        [{"day": True, "government": "baseline"}],
        [{"day": "NaN", "government": "baseline"}],
        [{"day": 4, "government": "baseline", "note": []}],
        [{"day": 2, "government": "welfare"}, {"day": 2, "government": "minimal"}],
    ],
)
def test_bad_schedule_rejects_the_whole_request(config, schedule):
    before = config.read_bytes()
    body, status = _post({"enabled": True, "schedule": schedule})
    assert status == 400 and body["error"]
    assert config.read_bytes() == before


def test_the_same_nullable_rules_apply_after_editing_a_number_or_pair(config):
    values = {"income_tax_exemption": 0, "medical_reimbursement": [0, 1], "min_hourly_wage": 500}
    for update in (values, dict.fromkeys(values)):
        body, status = _post(_policies(**update))
        assert status == 200 and body["dropped"] == []
        assert json.loads(config.read_text())["public_sector"] == _policies(**update)


def test_valid_campaign_promises_can_be_added_or_cleared(config):
    promise = {"lever": "pension_daily", "floor": 40, "eligible": "age>=65", "note": "养老金保底"}
    for promises in ([promise], []):
        section = {"governments": {"baseline": {"promises": promises}}}
        body, status = _post(section)
        assert status == 200 and body["saved"]
        assert json.loads(config.read_text())["public_sector"] == section


@pytest.mark.parametrize(
    "promise",
    [
        "missing",
        {"lever": "unknown", "floor": 50},
        {"lever": "pension_daily", "floor": "Infinity"},
        {"lever": "pension_daily", "floor": 20, "eligible": "no_one"},
        {"lever": "medical_reimbursement", "floor": 0.5},
    ],
)
def test_invalid_campaign_promises_are_rejected_before_an_election(config, promise):
    before = config.read_bytes()
    body, status = _post({"governments": {"welfare": {"promises": [promise]}}})
    assert status == 400 and body["error"]
    assert config.read_bytes() == before


@pytest.mark.parametrize("name", [False, 5, "    ", ["示例"]])
def test_invalid_government_names_cannot_be_created_or_saved(config, name):
    before = config.read_bytes()
    url = "/api/external-systems/public/governments"
    assert api.handle_post(url, {"id": "example", "name": name})[1] == 400
    assert _post({"governments": {"welfare": {"name": name}}})[1] == 400
    assert config.read_bytes() == before


@pytest.mark.parametrize(
    "section",
    [
        {"government": "unknown"},
        {"governments": {"unknown": {"name": "错别字"}}},
        {"governments": {"welfare": {"policies": None}}},
        {"enabled": 7},
        _policies(something_unknown=100),
        _policies(income_tax_rate_scale=2.1),
        _policies(social_insurance_rate_scale=None),
        _policies(pension_daily=-1),
        _policies(basic_income_daily="Infinity"),
        _policies(unemployment_benefit_daily=True),
        _policies(min_hourly_wage=501),
        _policies(income_tax_exemption={}),
        _policies(medical_reimbursement="0.5"),
        _policies(medical_reimbursement=[0.4]),
        _policies(medical_reimbursement=[0.6, 0.5]),
        _policies(medical_reimbursement=[0.8, float("nan")]),
        _policies(medical_reimbursement=[0, 1.1]),
        {"options": {"deficit_policy": "none"}},
        {"options": {"elections_mode": "none"}},
        {"options": {"opinion_source": []}},
        {"options": {"deficit_limit": -1}},
        {"options": {"deficit_limit": "Infinity"}},
        {"options": {"admin_cost_rate": 1.1}},
        {"options": {"execution_rate": True}},
        {"options": {"execution_rate": -0.1}},
        {"options": {"execution_delay_days": 1.5}},
        {"options": {"execution_delay_days": -1}},
    ],
)
def test_invalid_edits_do_not_partially_save_other_config(config, section):
    before = config.read_bytes()
    body, status = api.handle_post(
        "/api/external-systems/config", {"economy": {"enabled": True}, "public_sector": section}
    )
    assert status == 400 and body["error"]
    assert config.read_bytes() == before


def test_active_world_overrides_just_the_edited_fields(config):
    before = config.read_bytes()
    token = WORLD.set({"id": "w00000001"})
    try:
        path = Path(world_paths.config_path())
        world_paths.atomic_write_json(str(path), {"seed": 7})
        options = {
            "execution_rate": 1,
            "execution_delay_days": 0,
            "deficit_policy": "freeze",
            "deficit_limit": 1.5,
            "admin_cost_rate": 0.02,
            "elections_mode": "scheduled",
            "opinion_source": "deterministic",
        }
        section = {"options": options, **_policies(medical_reimbursement=None)}
        body, status = _post(section)
        assert status == 200 and body["dropped"] == []
        assert json.loads(path.read_text()) == {"seed": 7, "public_sector": section}
        assert config.read_bytes() == before
    finally:
        WORLD.reset(token)
