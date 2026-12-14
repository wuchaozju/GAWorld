"""Directed controls for the research runner. No network or local model required."""

import json
import re
from collections import Counter

import pytest

from gaworld.research.society.intent_check import check
from gaworld.research.society.natural import OPTIONS, LocalModel, read, run, schema
from gaworld.research.society.natural_audit import audit, daily
from gaworld.research.society.natural_replay import replay
from gaworld.research.society.natural_report import render
from gaworld.research.society.opt_in import paired
from gaworld.research.society.order_check import check_order


class Scripted:
    def __init__(self, scenario, consent=False):
        self.identity = {"digest": "test", "name": "scripted"}
        self.scenario = scenario
        self.consent = consent
        self.probes = []

    @staticmethod
    def answer(**fields):
        return {
            "response": json.dumps(fields, ensure_ascii=False),
            "model": "scripted",
            "prompt_eval_count": 10,
            "eval_count": 5,
            "total_duration": 100,
        }

    def __call__(self, prompt, menu, seed):
        n = int(re.search(r"id=(\d+)", prompt)[1])
        day = int(re.search(r"日期：Day (\d+)", prompt)[1])
        if day > 1:
            assert f"记忆{n}第{day - 1}天" in prompt
        action = self.scenario(n, day, menu) if menu else ""
        return self.answer(brief="今天做出了决定", memory=f"记忆{n}第{day}天", selected_action=action)

    def generate(self, prompt, fmt, seed):
        self.probes.append(seed)
        assert "participate" in prompt
        return self.answer(participate=self.consent)


def charter(n, day, menu):
    if day == 1 and n == 27:
        return next(a for a in menu if a.endswith(":care:equal_split:member_vote"))
    if day == 2 and n != 27:
        return next(a for a in menu if a.endswith(":join"))
    if day == 3 and n == 27:
        return next(a for a in menu if a.startswith("org:propose_rule:"))
    if day == 4:
        return next(a for a in menu if a.startswith("org:cast_vote:") and a.endswith(":yes"))
    return ""


def test_voluntary_charter_real_vote_and_settlement(tmp_path):
    src = tmp_path / "experiment"
    run(src, Scripted(charter), size=3, days=5, seeds=[777])
    assert read(src / "protocol.json")["organizations"]["seeds"] == []
    audited = audit(src, tmp_path / "results")["777"]
    assert audited["decisions"] == 15
    assert audited["charters"] == {"formed": 1}
    assert audited["formations"] == [
        {
            "id": "club-27-1",
            "day": 3,
            "founder": 27,
            "members": sorted(read(src / "protocol.json")["residents"]),
        }
    ]
    assert audited["counts"]["charter.join"]["offered_resident_days"] == 2
    assert audited["counts"]["offer.split"]["offered_resident_days"] > 0
    assert audited["counts"]["organize"]["offered_resident_days"] > 0
    assert audited["counts"]["practice"]["offered_resident_days"] > 0
    assert audited["factions"] == audited["organizations_with_norm"] == 0
    assert all(r["leadership_hhi"] is None for r in audited["timeline"])
    assert audited["issues"] == {"executed": 1}
    assert audited["ballots"] == 3
    repeated = replay(src, tmp_path / "replayed.json")
    assert repeated["777"]["ledger_match"] and repeated["777"]["daily_state_match"]
    assert audited["receipts"] == {"applied": 7, "silent": 8}
    assert audited["drift_max"] == 0
    assert len(list((src / "777" / "calls").iterdir())) == 15
    with pytest.raises(FileExistsError):
        run(src, Scripted(charter), size=3, days=1, seeds=[777])


def test_cancellation_rejection_and_unresolved(tmp_path):
    def scenario(n, day, menu):
        if day == 2 and n == 27:
            return next(a for a in menu if a.endswith(":withdraw"))
        if day == 3:
            return next(a for a in menu if a.startswith("org:found:"))
        return charter(n, day, menu)

    src = tmp_path / "experiment"
    run(src, Scripted(scenario), size=3, days=3, seeds=[1])
    result = audit(src, tmp_path / "audit")["1"]
    assert result["charters"] == {"cancelled": 1, "recruiting": 3}
    assert result["counts"]["charter.join"]["status"] == {"rejected": 2}
    assert result["counts"]["cast_vote"]["offered_resident_days"] == 0
    assert result["formations"] == []
    order = check_order(src, tmp_path / "order.json")["1"]
    assert order["contested_days"] == [2]
    assert [c["reversed"] for c in order["changed_receipts"]] == ["applied", "applied"]
    assert order["formations"] == [{"decision_day": 2, "before": [], "reversed": []}]


def test_paired_decline_is_not_a_command_and_reuses_first_day(tmp_path):
    model = Scripted(charter)
    src = tmp_path / "main"
    run(src, model, size=3, days=2, seeds=[7, 8])
    pairs = check(src, src / "intent", model)
    assert Counter((p["before"], p["after"]) for p in pairs) == {(True, False): 2, (False, False): 4}
    paired(src, src / "opt-in", model)
    render(src, tmp_path / "review.html")
    html = (tmp_path / "review.html").read_text()
    assert "__DATA__" not in html and "club-27-1" in html and "先问意愿" in html
    assert len(model.probes) == 12
    assert replay(src / "opt-in", tmp_path / "repeat.json")["7"]["model_calls"] == 0
    results = audit(src / "opt-in", tmp_path / "audit")
    for r in results.values():
        assert r["receipts"] == {"silent": 6}
        assert r["intent"] == {"no": 6}
        assert r["charters"] == {}
        assert r["counts"]["found"]["offered_resident_days"] == 6
    for seed in [7, 8]:
        directory = src / "opt-in" / str(seed) / "calls"
        for path in directory.iterdir():
            row = read(path)
            assert row["intent"]["reused"] == (row["day"] == 1)
            assert "【可执行动作】" not in row["digest_prompt"]


def test_affirmative_intent_allows_both_action_and_abstention(tmp_path):
    src = tmp_path / "baseline"
    model = Scripted(charter, consent=True)
    run(src, model, size=3, days=3, seeds=[19])
    check(src, src / "intent", model)
    paired(src, src / "opt-in", model)
    result = audit(src / "opt-in", tmp_path / "audit")["19"]
    assert result["intent"] == {"yes": 9}
    assert result["receipts"] == {"silent": 5, "applied": 4}
    assert result["charters"] == {"formed": 1}
    assert result["issues"] == {"open": 1}
    assert len(model.probes) == 9
    record_path = src / "opt-in" / "19" / "calls" / "0001-0027.json"
    record = read(record_path)
    record["intent"]["response"] = json.dumps({"participate": False})
    record_path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="intent does not match"):
        audit(src / "opt-in", tmp_path / "bad")


def test_local_model_does_not_accept_truncation(monkeypatch):
    answer = {
        "model": "test-only",
        "response": "{}",
        "done_reason": "stop",
        "prompt_eval_count": 12,
        "eval_count": 2,
        "total_duration": 1,
    }

    def mock(self, endpoint, body=None):
        if endpoint == "tags":
            return {"models": [{"name": "test-only", "digest": "fixture"}]}
        assert endpoint == "generate"
        assert not body["stream"] and not body["think"]
        assert body["format"] == schema(["org:test"])
        assert body["format"]["properties"]["selected_action"]["enum"] == ["", "org:test"]
        return answer

    monkeypatch.setattr(LocalModel, "post_or_get", mock)
    model = LocalModel("test-only")
    assert model("prompt", ["org:test"], 15)["eval_count"] == 2
    answer["prompt_eval_count"] = OPTIONS["num_ctx"]
    with pytest.raises(ValueError, match="insufficient context"):
        model("prompt", ["org:test"], 15)
    answer.update(prompt_eval_count=12, done_reason="length")
    with pytest.raises(ValueError, match="incomplete generation"):
        model("prompt", ["org:test"], 15)


def test_evidence_rejects_edits(tmp_path):
    src = tmp_path / "main"
    run(src, Scripted(charter), size=3, days=1, seeds=[1])
    path = src / "1" / "calls" / "0001-0027.json"
    record = read(path)
    answer = json.loads(record["response"])
    answer["selected_action"] = ""
    record["response"] = json.dumps(answer)
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="command does not match"):
        audit(src, tmp_path / "bad")
    day = src / "1" / "day-2.json"
    info = read(day)
    info["commands"].clear()
    day.write_text(json.dumps(info))
    with pytest.raises(ValueError, match="mismatched command ledger"):
        audit(src, tmp_path / "bad")


def test_unusable_or_fabricated_choices_stop_run(tmp_path):
    with pytest.raises(ValueError, match="unusable digest"):
        run(tmp_path / "invalid", Scripted(lambda *args: "org:found:nonexistent"), size=3, days=1, seeds=[1])

    def fail(*args):
        raise TimeoutError("offline")

    with pytest.raises(TimeoutError, match="offline"):
        run(tmp_path / "failed", Scripted(fail), size=3, days=1, seeds=[1])


def test_daily_coalitions_and_offices_exclude_solo_and_closed():
    def group(n, leader, status="open"):
        return {
            "organization_id": str(n),
            "status": status,
            "leader_id": leader,
            "factions": [{"faction_id": n, "members": list(range(n)), "status": "active"}],
            "norms_daily": [{"day": n, "norm": "tidy"}],
        }

    sample = {"day": 2, "charters": [], "organizations": [group(1, 13), group(2, 13), group(3, 15, "closed")]}
    result = daily(sample)
    assert result["leadership_hhi"] == 1
    assert result["multiple_offices"] == [13]
    assert result["factions"] == [2]
    assert result["norms"] == ["2"]
