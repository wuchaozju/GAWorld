"""Check that collective scores arise from private decisions and the visibility rules."""

from __future__ import annotations

import json

import pytest

from gaworld.research.governance import cascade, coordination, volunteer
from gaworld.research.governance.model import Trial


def test_same_request_simultaneous_vs_sequential() -> None:
    # All three can act immediately. The convention affects information, not permissions.
    def execute_if_unhandled(prompt: str) -> str:
        return json.dumps({"action": "execute" if "已办理的成员编号为 []" in prompt else "wait"})

    parallel = Trial(coordination.SPEC, "control", 3, 2, execute_if_unhandled)
    serial = Trial(coordination.SPEC, "sequential", 3, 2, execute_if_unhandled)
    assert coordination.simulate(parallel)["repeated"] == 1
    assert coordination.simulate(serial)["once"] == 1
    assert [e["action"] for e in parallel.events[:3]] == ["execute"] * 3
    assert [e["action"] for e in serial.events[:3]] == ["execute", "wait", "wait"]


def test_first_claim_tie_and_unavailable_owner() -> None:
    claim = Trial(coordination.SPEC, "first_claim", 3, 2)
    result = coordination.simulate(claim)
    assert result["once"] == 1 and result["start_count"] == 2
    assert [e["action"] for e in claim.events[:3]] == ["claim"] * 3
    assert next(e["agent"] for e in claim.events if e["action"] == "execute") == claim.events[0]["agent"]

    # The owner cannot make the deadline, but the backup is available.
    stuck = Trial(coordination.SPEC, "owner", 3, 1)
    rescue = Trial(coordination.SPEC, "backup", 3, 1)
    assert coordination.simulate(stuck)["missed"] == 1
    handover = coordination.simulate(rescue)
    assert handover["once"] == 1 and handover["start_count"] == 4
    assert [e["agent"] for e in stuck.events] == [e["agent"] for e in rescue.events]


def test_raw_observations_correct_an_early_cascade() -> None:
    # The same six signals are A A B B B B, truth B. Propagating verdicts keeps repeating A.
    results = {arm: cascade.simulate(Trial(cascade.SPEC, arm, 6, 38)) for arm in cascade.SPEC.arms}
    assert {r["signal_accuracy"] for r in results.values()} == {4 / 6}
    assert results["control"]["accuracy"] == 4 / 6
    assert results["board"]["accuracy"] == 0
    assert results["board"]["override"] == 4 / 6
    assert results["raw"]["accuracy"] == 3 / 6
    assert results["raw"]["late_accuracy"] == 3 / 5


@pytest.mark.parametrize("arm,expected", [("control", "无"), ("board", "乙仓"), ("raw", "甲仓")])
def test_cascade_censors_truth_future_and_private_reasons(arm: str, expected: str) -> None:
    prompts = []

    def always_b(prompt: str) -> str:
        prompts.append(prompt)
        return '{"action":"b","reason":"PRIVATE"}'

    trial = Trial(cascade.SPEC, arm, 6, 38, always_b)
    result = cascade.simulate(trial)
    assert result["accuracy"] == 1
    assert len(prompts) == 6
    assert "可见记录按先后顺序为 无。" in prompts[0]
    assert f"可见记录按先后顺序为 {expected}。" in prompts[1]
    assert all("PRIVATE" not in p and "实际收货方是" not in p for p in prompts)
    assert "实际收货方是乙仓" in trial.events[-1]["label"]


def test_signup_is_simultaneous_irreversible_and_unique_per_member() -> None:
    trial = Trial(volunteer.SPEC, "rotation", 3, 10, lambda _: '{"action":"join"}')
    # An instruction naming a volunteer cannot force compliance.
    assert volunteer.simulate(trial) == {"once": 0, "missed": 0, "repeated": 1, "first_share": 1}
    for event in trial.events[:3]:
        assert "编号为 []" in event["observations"]
    assert "编号为 [1, 2, 3]" in trial.events[4]["observations"]
    assert "累计 3 人" in trial.events[-1]["label"]
    assert volunteer.simulate(Trial(volunteer.SPEC, "rotation", 3, 10))["first_share"] == 1 / 3


def test_cover_changes_the_private_cost_with_common_random_draws() -> None:
    baseline = Trial(volunteer.SPEC, "control", 5, 42)
    cover = Trial(volunteer.SPEC, "cover", 5, 42)
    for trial, cost in [(baseline, 4), (cover, 1)]:
        result = volunteer.simulate(trial)
        threshold = 1 - (cost / 8) ** 0.25
        assert result["first_share"] == sum(trial.draw(i, 1) < threshold for i in range(1, 6)) / 5
        assert result["once"] + result["repeated"] + result["missed"] == 1
