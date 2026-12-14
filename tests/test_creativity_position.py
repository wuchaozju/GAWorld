"""Network-position study uses a frozen graph, blind marking and offline replay."""

import json

import pytest

from gaworld.creativity import position
from gaworld.creativity.experiment import read, save


def town():
    # Two adults know all others. Three other adults and eleven children know only these two.
    people, graph = [], {}
    for i in range(1, 17):
        graph[str(i)] = [j for j in range(1, 17) if i != j and min(i, j) <= 2]
        people.append(
            {
                "id": i,
                "gender": "女" if i % 2 else "男",
                "age": 20 + i if i <= 5 else 12,
                "job": f"职业{i}",
                "employment": "employed",
                "education": "本科",
                "income_monthly": 5000,
                "state": dict.fromkeys(
                    ("stress", "risk_preference", "voice_propensity", "econ_security"), 0.5
                ),
                "relationships": {str(j): {"kind": "agent", "tie_origin": "elective"} for j in graph[str(i)]},
            }
        )
    return {"spec": {"seed": 3}, "people": people, "neighbours": graph}


def test_exchange_preserves_graph_and_person():
    cases, pairs = position.make_cases(town(), 42)
    assert (cases, pairs) == position.make_cases(town(), 42)
    assert len(cases) == 9 and len(pairs) == 2
    by_id = {(c["world"], c["agent_id"]): c for c in cases}
    assert {c["agent_id"] for c in cases} == set(range(1, 6))
    for low, high in pairs:
        for agent, other in ((low, high), (high, low)):
            before = by_id["original", agent]
            after = by_id["swap", agent]
            assert after["degree"] == by_id["original", other]["degree"] == len(after["contacts"])
            assert agent not in after["contacts"]
            assert before["profile"].splitlines()[0] == after["profile"].splitlines()[0]
            assert agent in by_id["swap", other]["contacts"]
            assert "边缘" not in position.answer_prompt(after)
            assert "swap" not in position.answer_prompt(after)


@pytest.mark.parametrize("fault", ["ghost", "missing", "mismatch", "asymmetric"])
def test_bad_graph_is_not_isolation(fault):
    pop = town()
    if fault == "ghost":
        pop["people"][0]["relationships"]["2"]["kind"] = "ghost"
    elif fault == "missing":
        del pop["neighbours"]["3"]
    else:
        pop["neighbours"]["3"].remove(1)
        if fault == "asymmetric":
            del pop["people"][2]["relationships"]["1"]
    with pytest.raises(ValueError):
        position.make_cases(pop, 42)


@pytest.mark.parametrize("value", ["{}", '{"W1":[false,2]}', '{"W1":[1]}', '{"W1":[2,5]}'])
def test_invalid_grade_is_not_an_uncreative_response(value):
    with pytest.raises(ValueError):
        position.parse_grades(value, 1)


def test_per_work_minimum_before_averaging():
    ratings = {(1, "box"): [4, 1], (2, "box"): [3, 4], (1, "event"): [0, 4], (2, "event"): [3, 3]}
    result = position.score({}, {"cabinet": None}, ratings)
    assert result["creativity"] == 1.75
    assert result["box"] == 2
    assert result["event"] == 1.5
    assert result["judge1"] == 0.5
    assert result["originality"] == 2.5
    assert result["usefulness"] == 3


def test_record_and_replay_offline(tmp_path, monkeypatch):
    pop = tmp_path / "town.json"
    save(pop, town())
    monkeypatch.setattr("gaworld.llm.providers.resolve_provider", lambda **kw: "mock")
    monkeypatch.setattr(
        "gaworld.llm.providers.available_providers",
        lambda: [{"name": "mock", "model": "offline", "type": "fake"}],
    )
    plan = position.protocol(pop, None, 123)
    calls = []

    def model(prompt, **kw):
        assert read(tmp_path / "protocol.json") == plan
        assert not kw["allow_fallback"]
        calls.append(prompt)
        if kw["agent_id"] is not None:
            return json.dumps({"box": "甲", "event": "乙" if kw["agent_id"] != 1 else None})
        assert "职业" not in prompt and "熟人" not in prompt and "agent_id" not in prompt
        papers = json.loads(prompt.splitlines()[-1])
        return json.dumps({k: [3, 2] if v == "甲" else [3, 4] for k, v in papers.items()})

    monkeypatch.setattr("gaworld.llm.providers.call_llm", model)
    position.run(tmp_path, plan, 2)
    assert len(calls) == 9 + 4
    rows = read(tmp_path / "rows.json")
    for row in rows:
        assert row["creativity"] == (1 if row["agent_id"] == 1 else 2.5)
    monkeypatch.setattr("gaworld.llm.providers.call_llm", lambda *a, **kw: pytest.fail("live call"))
    position.run(tmp_path, plan, 1, replay=True)
    with pytest.raises(ValueError, match="协议"):
        position.run(tmp_path, {**plan, "seed": 12}, 1)
    path = tmp_path / "response-1-original/call-1.json"
    save(path, {"prompt": "different", "answer": ""})
    with pytest.raises(ValueError, match="提示词"):
        position.run(tmp_path, plan, 1, replay=True)
