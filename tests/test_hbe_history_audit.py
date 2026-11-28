"""Final totals cannot conceal a transient invalid execution history."""

from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.storage import Store


def test_history_rejects_temporary_money_creation_even_when_repaid(tmp_path):
    from gaworld.human_behavior.history import audit_history

    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21)) as store:
        original = store.get("account:household0")
        store.commit(
            "invent",
            "Test",
            0,
            {"account:household0": original | {"balance_minor": original["balance_minor"] + 1}},
        )
        store.commit("erase", "Test", 0, {"account:household0": original})
        errors = audit_history(store.events())
        assert errors[0]["code"] == "TRANSACTION_MONEY_CONSERVATION"


def test_history_rejects_teleport_even_if_agent_returns_home(tmp_path):
    from gaworld.human_behavior.history import audit_history

    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21)) as store:
        agent = store.get("agent:a0000")
        store.commit("teleport", "Test", 1, {"agent:a0000": agent | {"location_id": "work"}})
        store.commit("return", "Test", 2, {"agent:a0000": agent})
        assert any(e["code"] == "PHYSICAL_CONTINUITY" for e in audit_history(store.events()))
