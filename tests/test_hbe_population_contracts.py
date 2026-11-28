"""P1 input adaptation preserves source identity and shared ownership."""

from decimal import Decimal

import pytest

from gaworld.human_behavior.contracts import HBEError
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.storage import Store


def test_synthetic_households_profiles_and_provenance_are_consistent(tmp_path):
    state = build_fixture(100, 30, 21)
    with Store.create(tmp_path / "state.sqlite", state) as store:
        profiles = store.snapshot("profile:")
        households = store.snapshot("household:")
        assert len(profiles) == 100 and len(households) == 50
        assert any(p["occupation_code"] == "retired" for p in profiles.values())
        for home in households.values():
            assert len(set(home["member_ids"])) == len(home["member_ids"])
            for agent_id in home["member_ids"]:
                assert profiles[f"profile:{agent_id}"]["household_id"] == home["household_id"]
            assert store.contains(f"account:{home['shared_account_id']}")
        assert store.snapshot("provenance:") and store.snapshot("parameter:")


def test_legacy_csv_adapter_is_readonly_and_preserves_persona(tmp_path):
    from gaworld.human_behavior.population import import_population

    source = tmp_path / "agents.csv"
    source.write_text(
        "id,name,age,balance,big5,memory\n31,甲,36,100.005,原人格,旧记忆\n42,乙,67,-2.005,另一人格,另一记忆\n"
    )
    before = source.read_bytes()
    state, audit = import_population(source, days=2, seed=21)
    assert source.read_bytes() == before
    assert state["agent:31"]["source_agent_id"] == "31"
    assert state["profile:31"]["legacy_snapshot"]["big5"] == "原人格"
    assert state["profile:31"]["legacy_snapshot"]["memory"] == "旧记忆"
    assert audit["money"][0]["rounded_minor"] == 10001
    assert Decimal(audit["money"][0]["rounding_delta"]) == Decimal("0.005")
    assert audit["money"][1]["rounded_minor"] == -201
    # Each imported person has a separate household until explicit household data says otherwise.
    assert state["agent:31"]["account_id"] != state["agent:42"]["account_id"]
    with Store.create(tmp_path / "state.sqlite", state):
        pass


def test_household_mismatch_rolls_back_atomically(tmp_path):
    with Store.create(tmp_path / "state.sqlite", build_fixture(4, 2, 21)) as store:
        before = store.snapshot()
        wrong = store.get("agent:a0000") | {"household_id": "household1"}
        with pytest.raises(HBEError):
            store.commit("bad-family", "Test", 0, {"agent:a0000": wrong})
        assert store.snapshot() == before


def test_duration_prior_and_sparse_fallback_are_reproducible():
    from collections import Counter

    from gaworld.human_behavior.parameters import sample_duration

    first = [sample_duration(21, "a", i, "unseen-context") for i in range(6000)]
    assert first == [sample_duration(21, "a", i, "unseen-context") for i in range(6000)]
    assert all(context == "default" for _, context in first)
    counts = Counter(value for value, _ in first)
    assert set(counts) == {900, 1800, 2700}
    assert all(1800 <= count <= 2200 for count in counts.values())
