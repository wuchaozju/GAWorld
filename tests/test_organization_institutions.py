"""Ensure the queue, simulator and dashboard share the opt-in command contract."""

from gaworld.apps import organizations_api as api
from gaworld.organizations.institutions import COMMANDS, command_fields
from tests.test_organization_governance import boot


def test_dashboard_uses_active_simulation_contract(tmp_path, monkeypatch):
    svc = boot(tmp_path)
    monkeypatch.setattr(api.world_paths, "memory_base_dir", lambda: str(tmp_path / "memory"))
    monkeypatch.setattr(api.world_paths, "effective_config", lambda: svc.config)

    def catalog():
        result, code = api.handle_get("/api/organizations", {})
        assert code == 200
        return result["institution_commands"]

    try:
        assert catalog() == {}
        for mechanism in svc.institutions:
            svc.options[mechanism.name] = {"enabled": True}
        commands = catalog()
        assert commands.keys() == COMMANDS.keys() == svc.mechanisms.keys()
        for verb, spec in commands.items():
            assert spec["fields"] == command_fields(verb)
            assert spec["requires_governance"] == svc.mechanisms[verb].requires_governance
        assert "agent_id" not in commands["city_policy"]["fields"]
        svc.options["norms"]["feedback"] = False
        svc.options["diffusion"]["observe"] = False
        assert not {"praise", "remind", "learn"} & catalog().keys()
        for mechanism in svc.institutions:
            if mechanism.requires_governance:
                svc.options[mechanism.name]["enabled"] = False
        svc.options["governance"]["enabled"] = False
        assert "stand" not in catalog() and "practice" in catalog()
        svc.options["enabled"] = False
        assert catalog() == {}
    finally:
        svc.close()


def test_all_institution_fields_validate_and_reject_malformed_input():
    import pytest

    from gaworld.organizations.schemas import OrganizationValidationError, validate_command

    for verb in COMMANDS:
        payload = {"type": verb, "organization_id": "club"}
        specs = command_fields(verb)
        for key, spec in specs.items():
            payload[key] = spec.get("minimum", spec.get("enum", ["reference"])[0])
        assert validate_command(payload) == payload
        for key, spec in specs.items():
            with pytest.raises(OrganizationValidationError):
                validate_command({k: v for k, v in payload.items() if k != key})
            with pytest.raises(OrganizationValidationError):
                validate_command({**payload, key: True if spec["type"] == "integer" else "bad!value"})


def test_both_examples_work_against_shipped_defaults():
    import json
    from pathlib import Path

    from gaworld.apps import world_paths
    from gaworld.organizations.validation import validate_config
    from gaworld.settings.defaults import build_default_config

    directory = Path(__file__).resolve().parents[1] / "gaworld/organizations/examples"
    for name in ("equal_lottery", "need_skill"):
        config = build_default_config()
        assert not config["organizations"]["enabled"]
        assert all(not v["enabled"] for v in config["organizations"].values() if isinstance(v, dict))
        world_paths.deep_update(config, json.loads((directory / f"{name}.json").read_text()))
        assert not config["distributed"]["enabled"] and config["organizations"]["enabled"]
        validate_config(config)


def test_organization_preflight_reports_malformed_options_without_hiding_archive(tmp_path, monkeypatch):
    import pytest

    from gaworld.organizations.validation import validate_config

    svc = boot(tmp_path)
    monkeypatch.setattr(api.world_paths, "memory_base_dir", lambda: str(tmp_path / "memory"))
    monkeypatch.setattr(api.world_paths, "effective_config", lambda: svc.config)
    try:
        svc.store.put("reports", "r", {"organization_id": "elsewhere", "day": 1})
        for key, bad in (
            ("norms", {"feedback": "no"}),
            ("elections", {"term_days": 3, "voting_days": 3}),
            ("migration", {"cities": ["a", "a"]}),
            ("spillover", {"amount_cents": 0}),
            ("diffusion", {"visible_days": "7"}),
            ("agenda", {"ranking": "invalid"}),
        ):
            svc.options[key] = {"enabled": True, **bad}
            with pytest.raises(ValueError):
                validate_config({**svc.config, "stateful": False})
            data, status = api.handle_get("/api/organizations")
            assert status == 200 and data["launch_issue"] and "organizations" in data
            assert data["institution_commands"] == {}
            svc.options.pop(key)
    finally:
        svc.close()
