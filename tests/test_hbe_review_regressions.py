"""Reproductions of independently reviewed P1 integrity failures."""

import json

import pytest

from gaworld.human_behavior.contracts import HBEError, digest
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.storage import Store, replay


def test_household_reverse_membership(tmp_path):
    with Store.create(tmp_path / "db", build_fixture(2, 1, 21)) as s:
        household = s.get("household:household0")
        with pytest.raises(HBEError):
            s.commit(
                "remove-member", "Test", 0, {"household:household0": household | {"member_ids": ["a0000"]}}
            )


def test_missing_fields_are_not_empirical_and_employment_is_adapted(tmp_path):
    from gaworld.human_behavior.population import import_population

    path = tmp_path / "people.csv"
    path.write_text("id,employment\n31,失业\n")
    state, _ = import_population(path, days=1, seed=21)
    p = state["profile:31"]
    assert p["occupation_code"] == "home"
    for field in ("age_years", "personality", "education_code"):
        assert p["provenance_refs"]["/" + field] == "synthetic-v1"
        assert field in p["missing_reasons"]


def test_replay_rejects_mixed_run_id(tmp_path):
    with Store.create(tmp_path / "db", build_fixture(1, 1, 21)) as s:
        s.commit("noop", "Test", 0, {})
        events = list(s.events())
    events[1]["run_id"] = "other"
    events[1]["event_hash"] = digest({k: v for k, v in events[1].items() if k != "event_hash"})
    with pytest.raises(HBEError, match="CORRUPT_LOG"):
        replay(events)


def test_parameters_cannot_claim_unexecuted_values():
    from gaworld.human_behavior.inputs import validate_fixture
    from gaworld.human_behavior.parameters import parameter_record, sample_duration

    state = build_fixture(1, 1, 21)
    record = parameter_record()
    record["values"]["routine"]["duration_s"] = [17]
    record["checksum"] = digest(record["values"])
    state["parameter:hbe-synthetic-params-v1"] = record
    with pytest.raises(HBEError):
        validate_fixture(state)
    assert sample_duration(21, "a", 1)[0] in {900, 1800, 2700}


@pytest.mark.parametrize("payload", [{"intent": []}, {"intent": {}}, {"scheduler": []}])
def test_bad_envelope_is_stable_and_atomic(tmp_path, payload):
    with Store.create(tmp_path / "db", build_fixture(1, 1, 21)) as s:
        before = s.head()
        with pytest.raises(HBEError):
            s.commit("bad", "Test", 0, {}, payload=payload)
        assert s.head() == before


def test_ledger_records_account_closure(tmp_path):
    from gaworld.human_behavior.exports import write_exports

    state = {"account:a": {"balance_minor": 100, "reserved_minor": 0, "credit_limit_minor": 0}}
    with Store.create(tmp_path / "db", state) as s:
        s.commit("migrate", "Migration", 1, {"account:a": None, "account:b": state["account:a"]})
        write_exports(s, tmp_path, trajectory=False)
    rows = [json.loads(line) for line in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert sum(row["balance_delta_minor"] for row in rows if row["entry_kind"] != "opening") == 0
    assert rows[1]["account_id"] == "a" and rows[1]["balance_delta_minor"] == -100


def test_history_rejects_unauthorized_balanced_transfer(tmp_path):
    from gaworld.human_behavior.history import audit_history

    with Store.create(tmp_path / "db", build_fixture(1, 1, 21)) as s:
        h, e = s.get("account:household0"), s.get("account:external")
        s.commit(
            "gift",
            "Test",
            0,
            {
                "account:household0": h | {"balance_minor": h["balance_minor"] + 100},
                "account:external": e | {"balance_minor": e["balance_minor"] - 100},
            },
        )
        assert any(row["code"] == "UNAUTHORIZED_ACCOUNT_DELTA" for row in audit_history(s.events()))
