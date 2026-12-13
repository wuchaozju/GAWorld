"""Only the assigned daily-life channel changes. No test reads a live world or asks a model."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from gaworld.creativity.experience_history import ARMS, WAVES, describe, simulate
from gaworld.creativity.experiment import read, save
from gaworld.creativity.history_study import expand, prepare, run, sample
from gaworld.creativity.position import answer_prompt


def population():
    # Two hubs, ten mid-degree residents in a clique, six with three ties each.
    graph = {i: {1, 2} - {i} for i in range(1, 19)}
    for i in (1, 2):
        graph[i].update(set(graph) - {i})
    for i in range(3, 13):
        graph[i].update(set(range(3, 13)) - {i})
    for i in range(13, 19, 2):
        graph[i].add(i + 1)
        graph[i + 1].add(i)
    people = []
    for i, contacts in graph.items():
        state = dict.fromkeys(
            ("stress", "emotion", "econ_security", "city_identity", "risk_preference", "voice_propensity"),
            0.5,
        )
        people.append(
            {
                "id": i,
                "age": 10 if i == 18 else 30,
                "gender": "女",
                "education": "本科",
                "job": "职员",
                "income_monthly": 5000,
                "employment": "employed",
                "state": state,
                "relationships": {
                    str(j): {"kind": "agent", "tie_origin": "elective", "closeness": 0.5} for j in contacts
                },
            }
        )
    return {
        "spec": {"seed": 8},
        "people": people,
        "neighbours": {str(i): sorted(v) for i, v in graph.items()},
    }


def test_monthly_paths_are_paired_isolated_and_repeatable(tmp_path, monkeypatch):
    pop = population()
    before = deepcopy(pop)
    monkeypatch.chdir(tmp_path)
    paths = simulate(pop, 7313, tmp_path)
    assert paths == simulate(pop, 7313, tmp_path)
    assert pop == before and not list(tmp_path.iterdir())
    assert len(paths) == 17 * 5
    selected = {row["arm"]: row["months"] for row in paths if row["agent_id"] == 1}
    assert set(selected) == set(ARMS)
    ordinary = selected["control"]
    assert len(ordinary) == 18 and [ordinary[k]["day"] for k in (0, 1, 11, 17)] == [31, 59, 365, 546]
    for arm, monthly in selected.items():
        for k, (observed, control) in enumerate(zip(monthly, ordinary, strict=True)):
            for same in ("topic", "need", "peer", "day"):
                assert observed[same] == control[same]
            assert all(
                0 <= observed[t] <= 1
                for t in [
                    "stress",
                    "emotion",
                    "econ_security",
                    "city_identity",
                    "disconnect",
                    "avoidance",
                    "mean_closeness",
                ]
            )
            if arm != "lonely" or k >= 12:
                assert observed["understood"] == control["understood"]
            if arm != "scarcity" or k >= 12:
                assert observed["budget"] == 100
            if arm != "exclusion":
                assert observed["applications"] == control["applications"]
                assert observed["rejected"] == control["rejected"]
            if arm != "culture" or k >= 12:
                assert observed["niche_hours"] == 0
    assert sum(m["niche_hours"] for m in selected["culture"]) == 24
    assert selected["culture"][11]["stress"] == ordinary[11]["stress"]
    assert selected["exclusion"][11]["applications"] < ordinary[11]["applications"]
    assert selected["exclusion"][17]["mean_closeness"] < ordinary[17]["mean_closeness"]
    assert (
        selected["lonely"][11]["disconnect"]
        > selected["lonely"][17]["disconnect"]
        > ordinary[17]["disconnect"]
    )
    assert selected["scarcity"][11]["reserve"] == 0 and selected["scarcity"][17]["reserve"] > 0
    assert selected["scarcity"][11]["shortfall"] > 0 == selected["scarcity"][12]["shortfall"]
    assert "第13到18月" in describe("居民", ordinary)


def test_frozen_inputs_never_see_future_or_group_label(tmp_path, monkeypatch):
    pop = tmp_path / "pop.json"
    save(pop, population())
    fake_provider(monkeypatch)
    plan, paths = prepare(pop, None, 68, 2, tmp_path)
    assert len(plan["origins"]) == 6 and len(plan["cases"]) == 60
    assert sorted(x["degree"] for x in plan["origins"]) == [3, 3, 11, 11, 17, 17]
    with pytest.raises(ValueError):
        sample(plan["origins"], 68, 3)
    for path in paths:
        path["months"][17]["memory"] = "future detail"
    for case in expand(plan, paths):
        prompt = answer_prompt(case)
        assert ("future detail" in prompt) == (case["month"] == 18)
        assert case["world"] not in prompt
        assert "下次不想报名" in prompt
        assert "第13到18月" not in prompt or case["month"] == 18


def fake_provider(monkeypatch):
    monkeypatch.setattr("gaworld.llm.providers.resolve_provider", lambda **kw: "mock")
    monkeypatch.setattr(
        "gaworld.llm.providers.available_providers",
        lambda: [{"name": "mock", "model": "offline", "type": "fake"}],
    )


def test_end_to_end_replay_and_tamper_check(tmp_path, monkeypatch):
    fake_provider(monkeypatch)
    path = tmp_path / "pop.json"
    save(path, population())

    def model(prompt, **kwargs):
        if kwargs["agent_id"] is not None:
            return json.dumps({"box": "做法甲", "event": "做法乙", "cabinet": []})
        assert "街区活动" not in prompt and "下次不想报名" not in prompt
        return json.dumps({key: [2, 3] for key in json.loads(prompt.splitlines()[-1])})

    monkeypatch.setattr("gaworld.llm.providers.call_llm", model)
    run(tmp_path, path, None, 23, 2, 2, False)
    rows = read(tmp_path / "rows.json")
    assert len(rows) == 60 and all(r["creativity"] == 2 for r in rows)
    assert {r["month"] for r in rows} == set(WAVES)
    monkeypatch.setattr("gaworld.llm.providers.call_llm", lambda *a, **kw: pytest.fail("live call"))
    run(tmp_path, path, None, 23, 2, 1, True)
    with pytest.raises(ValueError, match="协议"):
        run(tmp_path, path, None, 99, 2, 1, False)
    paths = read(tmp_path / "trajectories.json")
    paths[0]["months"][1]["stress"] = 0.999
    save(tmp_path / "trajectories.json", paths)
    with pytest.raises(ValueError, match="轨迹"):
        run(tmp_path, None, None, 23, 2, 1, True)
