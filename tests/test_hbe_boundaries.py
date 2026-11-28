"""Midnight commits precede observations and survive phase-4 recovery."""

from gaworld.human_behavior.runtime import run
from gaworld.human_behavior.storage import Store


def test_midnight_settlement_reset_and_projection_are_exactly_once(tmp_path):
    directory = tmp_path / "run"
    run(directory, agents=2, days=2, seed=21)
    with Store(directory / "state.sqlite") as store:
        events = list(store.events())
        boundaries = [e for e in events if e["event_type"] == "DayBoundary"]
        assert [e["sim_time_s"] for e in boundaries] == [86400, 172800]
        for boundary in boundaries:
            now = boundary["sim_time_s"]
            for agent_id in ("a0000", "a0001"):
                intervals = [e for e in store.snapshot("episode:").values() if e["agent_id"] == agent_id]
                assert any(e["end_s"] == now for e in intervals)
                assert not any(e["start_s"] < now < e["end_s"] for e in intervals)
            assert boundary["payload"]["scheduler"]["phase"] == 0
            assert not any(
                e["event_type"] == "IntentProposed"
                and e["sim_time_s"] == now
                and e["commit_index"] < boundary["commit_index"]
                for e in events
            )
        assert store.get("meta:projection")["last_closed_day"] == 1
        assert store.get("meta:usage:a0000")["day_index"] == 2
        assert store.get("meta:usage:a0000")["decisions"] == 0
        assert len([e for e in events if e["event_type"] == "DailyProjection"]) == 2
