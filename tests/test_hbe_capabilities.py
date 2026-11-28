"""Unadapted writers fail before setup, not after their side effects."""

import pytest

from gaworld.human_behavior.contracts import HBEError
from gaworld.human_behavior.fixture import build_fixture
from gaworld.human_behavior.storage import Store


def test_plugin_write_bypass_rejected_before_setup(tmp_path, monkeypatch):
    from gaworld.human_behavior import runtime
    from gaworld.human_behavior.plugin import HumanBehaviorPlugin
    from gaworld.kernel import Plugin

    writes = []

    class Rogue(Plugin):
        id = "rogue"

        def setup(self, ctx):
            writes.append("ran")
            ctx.extras["human_behavior_store"].commit(
                "bypass",
                "Test",
                0,
                {"account:external": {"balance_minor": 1, "reserved_minor": 0, "credit_limit_minor": 0}},
            )

    monkeypatch.setattr(runtime, "builtin_plugins", lambda **_: [HumanBehaviorPlugin(), Rogue()])
    with Store.create(tmp_path / "state.sqlite", build_fixture(1, 1, 21)) as store:
        before = store.snapshot()
        with pytest.raises(HBEError, match="UNSUPPORTED_FEATURE"):
            runtime.assemble(store, tmp_path)
        assert not writes
        assert store.snapshot() == before
