"""P2 whole-run, resume and strict recorded-response integration."""

import json

from gaworld.human_behavior.comparison import compare
from gaworld.human_behavior.config import resolve
from gaworld.human_behavior.runtime import resume, run
from gaworld.human_behavior.storage import Store, replay


def test_none_run_and_resume_are_exact_and_network_free(tmp_path, monkeypatch):
    import socket

    def forbidden(*args, **kwargs):
        raise AssertionError("provider none network access")

    monkeypatch.setattr(socket, "socket", forbidden)
    config = resolve({"needs": {"enabled": True}, "decision": {"enabled": True}})
    first, second = tmp_path / "first", tmp_path / "second"
    run(first, agents=2, days=2, seed=21, config=config)
    resume(first, second)
    assert compare(str(first), str(second), "exact")["valid"]
    report = json.loads((first / "p2.json").read_text())
    assert report["valid"] and report["reserved_requests"] == 0
    with Store(first / "state.sqlite") as store:
        from gaworld.human_behavior.p2 import export

        separate = tmp_path / "separate"
        separate.mkdir()
        export(store, separate, config)
        assert json.loads((separate / "p2.json").read_text()) == report
        assert replay(store.events()) == store.snapshot()
        assert all(state["last_s"] == 172800 for state in store.snapshot("physiology:").values())


def test_recorded_reexecution_preserves_requests_choices_and_state_without_network(tmp_path, monkeypatch):
    from gaworld.human_behavior import model_transport
    from gaworld.human_behavior.p2 import reexecute

    identity = {
        "provider": "ollama",
        "model": "gemma3n:e4b",
        "digest": "test-digest",
        "server_version": "test",
        "status": "ready",
    }
    monkeypatch.setattr(model_transport, "inspect_model", lambda _: {"identity": identity})

    def dispatch(body, timeout):
        rows = json.loads(body["messages"][-1]["content"])["input"]["candidates"]
        row = next((row for row in rows if row["preferred"]), rows[0])
        return {
            "content": json.dumps(
                {
                    "candidate_id": row["candidate_id"],
                    "duration_s": row["duration_bounds_s"][0],
                    "reason_code": "ADAPTATION",
                }
            )
        }

    monkeypatch.setattr(model_transport, "dispatch", dispatch)
    config = resolve(
        {
            "needs": {"enabled": True},
            "decision": {"enabled": True, "threshold": 0.0},
            "llm": {"provider": "ollama", "record_responses": True},
        }
    )
    first, second = tmp_path / "first", tmp_path / "second"
    result = run(first, agents=2, days=2, seed=21, config=config)
    assert result["model_requests"] > 0

    def forbidden(*args, **kwargs):
        raise AssertionError("recorded reexecution cannot inspect or call model")

    monkeypatch.setattr(model_transport, "inspect_model", forbidden)
    monkeypatch.setattr(model_transport, "dispatch", forbidden)
    reexecute(first, second)
    assert compare(str(first), str(second), "exact")["valid"]
    assert json.loads((second / "p2.json").read_text())["network_requests"] == 0


def test_paired_value_requires_identical_worlds_and_reports_costs(tmp_path, monkeypatch):
    from copy import deepcopy

    import pytest

    from gaworld.human_behavior import model_transport
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.model_evaluation import paired

    identity = {
        "provider": "ollama",
        "model": "gemma3n:e4b",
        "digest": "fixture",
        "server_version": "fixture",
        "status": "blocked",
    }
    monkeypatch.setattr(model_transport, "inspect_model", lambda _: {"identity": identity})
    config = resolve({"needs": {"enabled": True}, "decision": {"enabled": True}})
    run(tmp_path / "heuristic", agents=1, days=1, seed=21, config=config)
    treatment = deepcopy(config)
    treatment["llm"]["provider"] = "ollama"
    run(tmp_path / "model", agents=1, days=1, seed=21, config=treatment)
    result = paired(tmp_path / "heuristic", tmp_path / "model")
    assert result["model_value_status"] == "blocked"
    assert result["model"]["cost_minor"] == result["heuristic"]["cost_minor"]
    assert result["model"]["delay_s"] == result["heuristic"]["delay_s"]
    assert not result["recommend_llm"]
    with pytest.raises(HBEError):
        paired(tmp_path / "model", tmp_path / "heuristic")
