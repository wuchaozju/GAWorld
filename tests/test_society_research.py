"""Local research tools must be auditable against completed simulation records."""

import json

from tests.test_organization_elections import advance
from tests.test_organization_governance import boot, propose, queue, seed, vote


def test_tracer_from_completed_day_to_receipt(tmp_path):
    from gaworld.research.society.__main__ import main

    svc = boot(tmp_path)
    seed(svc)
    propose(svc)
    svc.process_day(1)
    vote(svc, 1)
    vote(svc, 2)
    advance(svc, 1)
    queue(svc, "apply_aid", agent_id=2, amount_cents=200)
    advance(svc, 2)
    svc.finish_day(3)
    root = svc.output_dir / "generations" / svc.generation_id
    output = tmp_path / "trace.json"
    svc.close()
    assert main(["trace", str(root), "--organization", "care", "--day", "3", "--out", str(output)]) == 0
    result = json.loads(output.read_text())
    assert result["evidence"] == "record_linkage"
    assert result["change"]["aid_paid_cents"] == 200
    chain = result["decisions"][0]
    assert chain["agent_id"] == 2 and chain["version"] == 2
    assert chain["proposal_id"] == "p1" and chain["voters"] == [1, 2]
    assert chain["receipt"]["paid_cents"] == 200
    assert result["gaps"] == []
    snapshot = root / "day-3" / "snapshot.json"
    state = json.loads(snapshot.read_text())
    state["organizations"][0]["transactions"] = []
    snapshot.write_text(json.dumps(state))
    assert (
        main(
            ["trace", str(root), "--organization", "care", "--day", "3", "--out", str(tmp_path / "gap.json")]
        )
        == 0
    )
    assert "receipt" in str(json.loads((tmp_path / "gap.json").read_text())["gaps"])


def test_frozen_two_stage_assignment_and_network_analysis(tmp_path):
    from gaworld.research.society.__main__ import main
    from tests.test_organization_finance import total

    svc = boot(tmp_path, ids=range(1, 33), spillover={"enabled": True, "seed": 7, "amount_cents": 100})
    for n, agent in svc.agents.items():
        agent.update(district=f"d{(n - 1) // 4}", social_neighbors=[n % 32 + 1], age=21 if n % 2 else 66)
        agent.setdefault("ext", {})["family"] = {"household_id": f"h{(n - 1) // 2}"}
    before = total(svc.context)
    svc.process_day(1)
    frozen = svc.store.rows("spillover")
    assert len(frozen) == 32
    assert sum(r["assigned"] for r in frozen) == 8
    assert sum(r["received_cents"] for r in frozen) == 800
    assert total(svc.context) == before
    svc.agents[1]["social_neighbors"] = []
    advance(svc, 1)
    svc.finish_day(2)
    assert svc.store.rows("spillover") == frozen
    assert frozen[0]["friends"] == [2]
    budget = svc.output_dir / "spillover.json"
    svc.close()
    out = tmp_path / "effects.json"
    assert main(["spillover", str(budget), "--out", str(out)]) == 0
    report = json.loads(out.read_text())
    assert report["clusters"] == 8
    assert set(report["contrasts"]) == {"direct", "friend", "household", "neighborhood"}
    assert report["contrasts"]["neighborhood"]["clusters"] == 8
    assert report["contrasts"]["neighborhood"]["interval"] is not None
    assert report["overlap"] > 0
    assert report["missing"] == 0


def test_institutional_replay_verifies_split_merge_and_changes(tmp_path):
    from gaworld.research.society.__main__ import main
    from tests import test_organization_agreements as agreements

    svc = agreements.start(tmp_path)
    split = agreements.propose(svc, "split", target="branch", proposer=2, name="支会")
    for n in (1, 3):
        agreements.sign(svc, split, n)
    agreements.advance(svc)
    queue(svc, "offer", "branch", agent_id=2, operation="merge", target_id="union", command_id="merge")
    agreements.advance(svc)
    for n in (3, 4, 5):
        queue(svc, "sign", "branch", agent_id=n, agreement_id="merge", choice="accept")
    agreements.advance(svc)
    queue(svc, "handover", "union", leader_id=5)
    queue(svc, "set_rule", "union", rule="need_first")
    agreements.advance(svc)
    svc.finish_day(svc.day)
    root = svc.output_dir / "generations" / svc.generation_id
    svc.close()
    result = tmp_path / "replay.json"
    assert main(["evolution", str(root), "--out", str(result)]) == 0
    replay = json.loads(result.read_text())
    assert replay["gaps"] == []
    assert [e["operation"] for e in replay["lineage"]] == ["split", "merge"]
    assert all(e["verified"] for e in replay["lineage"])
    assert {"created", "leader", "rule", "closed"} <= {e["type"] for e in replay["timeline"]}
    assert len(replay["days"]) == 6


def test_detection_requires_persistent_change_and_observations(tmp_path):
    from gaworld.research.society.__main__ import main
    from gaworld.research.society.emergence import detect

    svc = boot(tmp_path, norms={"enabled": True})
    seed(svc)
    svc.process_day(1)
    for n in (1, 2, 3):
        queue(svc, "practice", agent_id=n, choice="tidy", command_id=f"tidy{n}")
    advance(svc, 1)
    queue(svc, "praise", agent_id=4, event_id="tidy1")
    advance(svc, 2)
    advance(svc, 3)
    svc.finish_day(4)
    root = svc.output_dir / "generations" / svc.generation_id
    svc.close()
    output = tmp_path / "emergence.json"
    assert main(["emergence", str(root), "--baseline-days", "2", "--out", str(output)]) == 0
    result = json.loads(output.read_text())
    assert set(result["signals"]) == {"stratification", "polarization", "leadership", "cooperation", "norms"}
    assert result["signals"]["norms"]["status"] == "detected"
    assert result["signals"]["stratification"]["status"] == "missing"
    assert detect([0, 0, 0, 0], 2, 0.2)["status"] == "no_signal"
    assert detect([0, 0, 1, 0], 2, 0.2)["status"] == "no_signal"
    assert detect([0, 0, 1, None], 2, 0.2)["status"] == "missing"
    assert detect([0, 0, 1, 1], 2, 0.2)["status"] == "detected"


def test_signal_inputs_distinguish_missing_from_observed_zero_and_deduplicate():
    from gaworld.research.society.emergence import indicators

    orgs = [{"organization_id": name, "leader_id": 1, "status": "open"} for name in ("a", "b")]
    snapshot = {"organizations": orgs, "day": 2}
    values = indicators(snapshot, None)
    assert values == {
        "stratification": None,
        "leadership": 1,
        "polarization": None,
        "cooperation": None,
        "norms": None,
    }
    snapshot["agreements_observed"] = True
    assert indicators(snapshot, None)["cooperation"] == 0
    orgs[0]["proposals"] = [
        {"policy": {"mode": "member_vote"}, "tally": {"yes": 1, "no": 3}, "decision_outcome": "rejected"},
        {"policy": {"mode": "leader"}, "tally": {"yes": 1, "no": 0}, "decision_outcome": "approved"},
    ]
    for org in orgs:
        org["agreements"] = [
            {"organization_id": "a", "target_id": "b", "operation": "share", "status": "executed"}
        ]
        org["norms_daily"] = [{"day": 1, "norm": "tidy"}, {"day": 2, "norm": None}]
    orgs[1]["leader_id"] = 2
    mobility = {
        "pairs": [
            {"child_id": child, "eligible": True, "child_assets_cents": value}
            for child, value in [(1, -50), (1, -50), (2, 100)]
        ]
    }
    assert indicators(snapshot, mobility) == {
        "stratification": 0.5,
        "leadership": 0.5,
        "polarization": 0.75,
        "cooperation": 1,
        "norms": 0,
    }


def test_offline_reports_reject_mixed_generations_and_keep_prior_outputs(tmp_path):
    from gaworld.research.society.__main__ import main

    svc = boot(tmp_path)
    seed(svc)
    svc.process_day(1)
    advance(svc, 1)
    svc.finish_day(2)
    root = svc.output_dir / "generations" / svc.generation_id
    svc.close()
    destination = tmp_path / "timeline.json"
    args = ["evolution", str(root), "--out", str(destination)]
    assert main(args) == 0
    prior = destination.read_bytes()
    assert main(args) == 2
    assert destination.read_bytes() == prior
    second = root / "day-2" / "snapshot.json"
    original = json.loads(second.read_text())
    for key, value in (
        ("generation_id", "elsewhere"),
        ("recovery_required", True),
        ("last_processed_day", 1),
    ):
        second.write_text(json.dumps({**original, key: value}))
        target = tmp_path / (key + ".json")
        assert main([*args[:-1], str(target)]) == 2
        assert not target.exists()
