"""Information timing, access rights and actual choices in team learning trials."""

import json

import pytest

from gaworld.research.governance import teams
from gaworld.research.governance.model import Trial

EXPERIMENTS = {e.SPEC.key: e for e in teams.SCENARIOS}


def _run(key, arm, decide=None, seed=0):
    exp = EXPERIMENTS[key]
    trial = Trial(exp.SPEC, arm, 3, seed, decide=decide)
    result = exp.simulate(trial)
    return result, [e for e in trial.events if e["agent"]]


def test_two_rotated_positions_are_recoverable_only_if_the_reply_is_used():
    specialist, _ = _run("transactive_memory", "specialists")
    updated, rows = _run("transactive_memory", "directory")
    assert specialist["hit"] == 1 / 3
    assert updated["hit"] == updated["used"] == 1
    actions = iter(
        [row["action"] for row in rows[:3]] + ["b" if row["action"] == "a" else "a" for row in rows[3:]]
    )
    ignored, _ = _run("transactive_memory", "directory", lambda _: json.dumps({"action": next(actions)}))
    assert ignored == {"hit": 1, "used": 0, "accuracy": 0}


def test_safety_retires_reported_sites_and_counts_both_types_of_errors():
    silent, waiting = _run("safety", "control", lambda _: '{"action":"wait"}')
    all_in, reporting = _run("safety", "anonymous", lambda _: '{"action":"report"}')
    assert silent == {"early": 0, "missed": 1, "false_alarm": 0, "repair_count": 4}
    assert all_in == {"early": 1, "missed": 0, "false_alarm": 1, "repair_count": 1}
    assert len(reporting) == 3 and len(waiting) == 9
    readings = [e["observations"].split("本站检测记录为")[-1] for e in waiting[:3]]
    assert readings == [e["observations"].split("本站检测记录为")[-1] for e in reporting]


def test_anonymous_reporting_hides_identity_from_peers_only_after_round_boundary():
    def report_once(arm):
        actions = iter(["report"] + ["wait"] * 6)
        _, rows = _run("safety", arm, lambda _: json.dumps({"action": next(actions)}))
        assert rows[0]["agent"] == 1 and rows[0]["action"] == "report"
        assert all("共收到" not in e["observations"] for e in rows[:3])
        assert all("共收到 1 份" in e["observations"] for e in rows[3:])
        return rows[3]["observations"]

    assert "成员编号为 [1]" in report_once("control")
    assert "成员编号" not in report_once("anonymous")


def test_exploration_policy_enforces_access_and_simultaneous_rounds():
    mature, _ = _run("exploration", "control")
    assert mature == {"return_count": 25, "innovation_count": 0, "cost_count": 0}
    with pytest.raises(ValueError, match="有效动作"):
        _run("exploration", "control", lambda _: '{"action":"C"}')
    _, quota = _run("exploration", "quota")
    assert len({e["observations"] for e in quota[:3]}) == 1
    assert sum(e["action"] not in {"A", "B"} for e in quota[:3]) == 1
    assert quota[0]["action"] in quota[3]["observations"].split("已知收益为")[-1]
    conservative, _ = _run("exploration", "adaptive", lambda _: '{"action":"B"}')
    assert conservative == mature


def test_intermittent_board_freezes_at_the_midpoint():
    def boards(arm):
        actions = iter(["1", "2", "3", "4", "5", "6", "7", "8", "9", "1", "1", "1"])
        _, rows = _run("intermittent", arm, lambda _: json.dumps({"action": next(actions)}))
        return [e["observations"].split("共享记录为 ")[-1] for e in rows]

    periodic = boards("periodic")
    continuous = boards("control")
    private = boards("independent")
    assert all(item == "{}。" for item in private)
    assert periodic[:6] == private[:6]
    assert periodic[6:9] == continuous[6:9]
    assert periodic[6:9] == periodic[9:12] != continuous[9:12]
    assert len(set(continuous[:3])) == 1


def test_double_loop_hides_changed_standard_until_feedback_and_enforces_review_delay():
    # Seed 0 draws an eight-point requirement. Only the lower-volume methods qualify.
    strict, rows = _run("double_loop", "control")
    immediate, review = _run("double_loop", "review")
    delayed, _ = _run("double_loop", "delayed")
    assert all("抽检至少" not in e["observations"] for e in rows[:9])
    assert "抽检至少 8 分" in rows[9]["observations"]
    assert strict["repeat"] == 1 and delayed["repeat"] == 0.5 and immediate["repeat"] == 0
    assert [r["delay_count"] for r in (strict, immediate, delayed)] == [4, 2, 3]
    assert review[9]["action"] == "C" and immediate["output_count"] < strict["output_count"]
    actions = iter(["A"] * 9 + ["C"] * 6)
    with pytest.raises(ValueError, match="有效动作"):
        _run("double_loop", "delayed", lambda _: json.dumps({"action": next(actions)}))
