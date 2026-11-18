"""The protocol-level preflight must answer the same with or without a server."""

import pytest

from gaworld.research.protocol import Protocol
from tests.test_research_batches import protocol_data


def config_for(tmp_path):
    (tmp_path / "agents.csv").write_text("agent_id,name\n1,A\n2,B\n", encoding="utf-8")
    return {
        "csv_path": str(tmp_path / "agents.csv"),
        "agent_ids": [1],
        "llm": {"providers": {"a": {"type": "openai", "model": "test-a", "api_key": "SECRET_A"}}},
    }


def test_preflight_runs_with_no_server_and_reports_a_budget(tmp_path):
    from gaworld.research import preflight as pf

    check = pf.preflight(
        Protocol.from_dict(protocol_data()),
        base_config=config_for(tmp_path),
        repo_root=str(tmp_path),
    )
    assert check["ok"], check["errors"]
    assert check["budget"]["estimated_calls"] > 0
    assert check["policy"]["call_budget"] > 0


def test_dashboard_preflight_delegates_to_the_module(tmp_path, monkeypatch):
    from gaworld.apps import research_api
    from gaworld.research import preflight as pf

    config = config_for(tmp_path)
    monkeypatch.setattr(research_api, "_base_config", lambda: config)
    monkeypatch.setattr(research_api, "_repo_root", lambda: str(tmp_path))
    through_api = research_api._preflight(Protocol.from_dict(protocol_data()))
    direct = pf.preflight(Protocol.from_dict(protocol_data()), base_config=config, repo_root=str(tmp_path))
    assert through_api["policy"] == direct["policy"]
    assert through_api["budget"] == direct["budget"]


def test_runtime_compatibility_rejects_a_condition_that_replaces_the_population(tmp_path):
    from gaworld.research import preflight as pf

    data = protocol_data()
    data["conditions"][1]["config"] = {"agent_ids": [9]}
    with pytest.raises(ValueError):
        pf.check_runtime_compatibility(Protocol.from_dict(data), config_for(tmp_path), str(tmp_path))
