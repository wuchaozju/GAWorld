"""Running a study to a verdict must not need a server."""

from gaworld.research import execution
from gaworld.research.protocol import Protocol
from tests.test_research_batches import protocol_data


def _protocol() -> Protocol:
    """The batch suite's payload, with the measure label a compiled
    protocol carries (the batch payload is a raw dict, the evaluator wants
    the normalised one)."""
    data = protocol_data()
    for measure in data["measures"]:
        measure.setdefault("label", measure["id"])
    return Protocol.from_dict(data)


def test_execute_study_runs_the_protocol_and_judges_it(monkeypatch):
    seen = {}

    def seed_runner(spec, seed, report):
        seen["seed"] = seed
        return {"root": "output/x", "id": "x", "status": "done", "world_status": {}, "report": {}}

    monkeypatch.setattr(execution, "run_protocol", lambda protocol, **kw: [seed_runner(None, 42, None)])
    result = execution.execute_study(
        _protocol(),
        seed_runner=seed_runner,
        active={},
    )
    assert "runs" in result and "evaluation" in result
    assert seen["seed"] == 42


def test_execute_study_passes_the_caller_stop_and_pause(monkeypatch):
    import threading

    stop = threading.Event()
    pause = threading.Event()
    captured = {}

    def fake_run(protocol, **kwargs):
        captured["stop"] = kwargs.get("stop")
        captured["pause"] = kwargs.get("pause")
        return []

    monkeypatch.setattr(execution, "run_protocol", fake_run)
    execution.execute_study(
        _protocol(),
        seed_runner=lambda *a, **k: {},
        active={"stop": stop, "pause": pause},
    )
    assert captured["stop"] is stop
    assert captured["pause"] is pause
