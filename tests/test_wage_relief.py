import json
from copy import deepcopy

import pytest

from gaworld.apps import parallel_worlds_api as api
from gaworld.legal.wage_relief import FILENAME, run
from gaworld.parallel.runner import analyze_experiment, prepare_experiment, write_report
from gaworld.parallel.spec import normalize_experiment


def preset():
    return deepcopy(next(p for p in api.PRESETS if p["id"] == "wage_relief"))


def test_only_treatment_is_notice_link():
    for patch in (
        {"wage_relief": {"direct_link": False}},
        {"wage_relief": {"direct_link": 1}},
        {"wage_relief": {"direct_link": True, "capacity": 9}},
    ):
        spec = preset()
        spec["worlds"][1]["config"] = patch
        with pytest.raises(ValueError):
            normalize_experiment(spec)
    invalid = preset()
    invalid["worlds"][0]["events"] = [{"day": 2, "name": "new funding"}]
    with pytest.raises(ValueError):
        normalize_experiment(invalid)


def test_wage_pairs_use_actual_credits_and_followup_includes_nonfilers(tmp_path):
    source = tmp_path / "people.csv"
    source.write_text("id,name\n" + "".join(f"{i},Resident {i}\n" for i in range(1, 25)))
    spec = normalize_experiment(preset())
    manifest = prepare_experiment(spec, str(tmp_path), base_config={"csv_path": str(source)})
    root = tmp_path / manifest["root"]
    roster = root / "applicants.json"
    source.write_text("id,name\n1,New name\n")
    for i, world in enumerate(spec.worlds):
        directory = tmp_path / manifest["worlds"][world.id]["dir"]
        run(roster, directory, spec.seed, spec.sim_days, world.config["wage_relief"]["direct_link"])
        assert api._has_data(str(tmp_path), manifest) == bool(i)
    report = analyze_experiment(str(tmp_path), manifest)
    assert report["wage_relief"]["paired"]
    a, b = report["wage_relief"]["worlds"]
    assert b["metrics"]["submitted"] > a["metrics"]["submitted"] > 0
    assert a["metrics"]["no_credit"] > 0
    assert any(r["submitted"] is None and r["recovered_cents"] for r in a["residents"])
    for x, y in zip(a["residents"], b["residents"], strict=True):
        assert y["notice"] == x["notice"] | {"direct_link": True}
        assert x["notice"]["directory"]
        assert (x["id"], x["original_cents"], x["recovered_cents"], x["first_credit"]) == (
            y["id"],
            y["original_cents"],
            y["recovered_cents"],
            y["first_credit"],
        )
        credits = [e for e in x["events"] if e["kind"] == "credited"]
        assert len(credits) == len({e["receipt_id"] for e in credits})
        assert sum(e["cents"] for e in credits) == x["original_cents"] - x["remaining_cents"]
    assert a["metrics"]["recovered_cents"] == b["metrics"]["recovered_cents"]
    assert b["metrics"]["queue_wait"] > a["metrics"]["queue_wait"]
    assert any(d["pending"] for d in b["queue"])
    assert all(d["accepted"] <= b["capacity"] for d in b["queue"])
    write_report(str(tmp_path), manifest, report)
    assert (root / "wage_outcomes.csv").exists()

    file = directory / "records" / FILENAME
    data = json.loads(file.read_text())
    data["frozen"][0]["due_cents"] += 100
    file.write_text(json.dumps(data))
    assert not analyze_experiment(str(tmp_path), manifest)["wage_relief"]["paired"]


def test_cutoff_before_funding_leaves_wait_to_payment_unobserved(tmp_path):
    roster = tmp_path / "residents.json"
    roster.write_text(json.dumps([{"id": i, "name": str(i)} for i in range(1, 7)]))
    run(roster, tmp_path, 42, 1, True)
    data = json.loads((tmp_path / "records" / FILENAME).read_text())
    assert data["metrics"]["wait_to_credit"] is None
    assert data["metrics"]["recovered_cents"] == 0
    assert data["metrics"]["no_credit"] == data["metrics"]["cohort"] == 6


def test_accepted_priority_uses_same_cash_and_only_currently_accepted_debts(tmp_path):
    config = deepcopy(next(p for p in api.PRESETS if p["id"] == "wage_priority"))
    invalid = deepcopy(config)
    invalid["worlds"][0]["config"]["wage_relief"]["direct_link"] = False
    with pytest.raises(ValueError):
        normalize_experiment(invalid)
    source = tmp_path / "people.csv"
    source.write_text("id,name\n" + "".join(f"{i},Resident {i}\n" for i in range(1, 25)))
    spec = normalize_experiment(config)
    manifest = prepare_experiment(spec, str(tmp_path), base_config={"csv_path": str(source)})
    root = tmp_path / manifest["root"]
    for world in spec.worlds:
        directory = tmp_path / manifest["worlds"][world.id]["dir"]
        run(
            root / "applicants.json",
            directory,
            spec.seed,
            14,
            True,
            world.config["wage_relief"]["accepted_first"],
        )
    study = analyze_experiment(str(tmp_path), manifest)["wage_relief"]
    assert study["paired"]
    ordinary, priority = study["worlds"]

    def credits(world, day):
        return {
            r["id"]: sum(e["cents"] for e in r["events"] if e["day"] == day and e["kind"] == "credited")
            for r in world["residents"]
        }

    for day in range(1, 15):
        payments = credits(priority, day)
        assert sum(payments.values()) == sum(credits(ordinary, day).values())
        # When ordinary claims receive anything, every already accepted debt must be cleared.
        if any(
            payments[r["id"]] and (r["accepted"] is None or r["accepted"] > day)
            for r in priority["residents"]
        ):
            assert all(
                r["fully_paid"] is not None and r["fully_paid"] <= day
                for r in priority["residents"]
                if r["accepted"] is not None and r["accepted"] <= day
            )
    m = study["priority_metrics"]
    assert m["both_filed"]["first_credit"]["priority_only"] > 0
    assert m["neither_filed"]["ordinary_cents"] > m["neither_filed"]["priority_cents"]
    assert (
        sum(m[k] for k in ("ordinary_only_filed", "priority_only_filed"))
        + sum(m[k]["count"] for k in ("both_filed", "neither_filed"))
        == 24
    )


def test_paired_waits_keep_one_sided_payments_at_cutoff():
    from gaworld.parallel.wage_relief import priority_metrics

    def pair(a, b):
        return {
            "days": 14,
            "ordinary_submitted": 1,
            "priority_submitted": 1,
            "ordinary_first_credit": a,
            "priority_first_credit": b,
            "ordinary_fully_paid": None,
            "priority_fully_paid": None,
            "ordinary_recovered_cents": 0,
            "priority_recovered_cents": 0,
        }

    stats = priority_metrics([pair(12, 7), pair(None, 12), pair(7, None), pair(None, None)])
    first = stats["both_filed"]["first_credit"]
    assert first["mean_days_earlier"] == 5
    assert first["mean_wait_days_saved_by_cutoff"] == 0
    assert first["priority_only"] == first["ordinary_only"] == first["neither"] == 1
    assert stats["neither_filed"]["first_credit"]["mean_days_earlier"] is None
