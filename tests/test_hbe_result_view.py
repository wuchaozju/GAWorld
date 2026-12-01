"""Read-only HBE pages use committed intervals and preserve attempt ownership."""

import json
import sqlite3

import pytest

from gaworld.human_behavior.contracts import HBEError
from gaworld.human_behavior.result_view import read_view
from gaworld.human_behavior.runtime import run


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    folder = tmp_path_factory.mktemp("p5-result") / "result"
    run(
        folder,
        agents=4,
        days=2,
        seed=21,
        config={"needs": {"enabled": True}},
        identity={
            "run_id": "dashboard-example",
            "owner_id": 1,
            "world_id": "demo",
            "execution_context": "dashboard",
        },
    )
    return folder


def view(folder, agent=None, page=0):
    return read_view(folder, agent=agent, page=page, status="completed", config={})


def test_live_rows_match_official_facts_and_include_planned_and_actual(sample):
    actual = [json.loads(line) for line in (sample / "episodes.jsonl").read_text().splitlines()]
    selected = sorted(
        [e for e in actual if e["agent_id"] == "a0001"], key=lambda e: (e["start_s"], e["episode_id"])
    )
    pages = [view(sample, "a0001")]
    while pages[-1]["has_more"]:
        pages.append(view(sample, "a0001", len(pages)))
    flat = [e for page in pages for e in page["episodes"]]
    assert [(e["start_s"], e["end_s"], e["action_id"]) for e in flat] == [
        (e["start_s"], e["end_s"], e["action_id"]) for e in selected
    ]
    first = pages[0]
    assert first["progress"]["sim_time_s"] == first["progress"]["horizon_s"] == 172800
    assert first["progress"]["commit_index"] > 0 and len(first["agents"]) == 4
    assert first["needs"]["last_s"] == 172800 and first["model"]["provider"] == "none"
    assert first["validation"]["valid"] and first["validation"]["quality_passed"]
    assert all("candidates" not in i for p in pages for i in p["intentions"])
    intent = first["intentions"][0]
    assert intent["actual_start_s"] == 0 and intent["actual_end_s"] >= 1
    assert intent["activity"] == intent["actual_activity"] == flat[0]["activity"]
    assert "report" in first["downloads"] and first["performance"]["peak_rss_bytes"] > 0
    assert "state.sqlite" not in first["downloads"]


def test_partial_and_export_only_output(tmp_path):
    current = view(tmp_path / "result")
    assert current["episodes"] == [] and current["progress"]["sim_time_s"] is None
    assert current["validation"]["valid"] is None
    folder = tmp_path / "archive"
    folder.mkdir()
    (folder / "report.md").write_text("original report")
    (folder / "manifest.json").write_text('{"model":{"provider":"none"}}')
    archived = view(folder)
    assert archived["downloads"] == ["manifest", "report"] and archived["limitations"]
    assert archived["model"]["provider"] == "none" and archived["agent"] is None


def test_reject_invalid_and_absent_resident_and_unsafe_results_dir(sample, tmp_path):
    for resident in ("../private", "a000000001"):
        with pytest.raises(HBEError):
            view(sample, resident)
    for page in (-1, 10001, True):
        with pytest.raises(HBEError):
            view(sample, page=page)
    symlink = tmp_path / "alias"
    symlink.symlink_to(sample, target_is_directory=True)
    with pytest.raises(HBEError):
        view(symlink)


def test_old_sqlite_remains_readable_without_migration(sample, tmp_path):
    directory = tmp_path / "old"
    directory.mkdir()
    with (
        sqlite3.connect(f"file:{sample}/state.sqlite?mode=ro", uri=True) as source,
        sqlite3.connect(directory / "state.sqlite") as dest,
    ):
        source.backup(dest)
        dest.execute("DROP INDEX hbe_view_episodes")
        dest.execute("DROP INDEX hbe_view_decisions")
    assert view(directory, "a0000")["episodes"]
    with sqlite3.connect(f"file:{directory}/state.sqlite?mode=ro", uri=True) as source:
        assert not source.execute("SELECT name FROM sqlite_master WHERE name LIKE 'hbe_view_%'").fetchall()


def test_live_rejection_never_represents_elapsed_activity(tmp_path):
    from gaworld.human_behavior.contracts import ActionIntent
    from gaworld.human_behavior.fixture import build_fixture
    from gaworld.human_behavior.runtime import assemble
    from gaworld.human_behavior.scheduler import EventScheduler
    from gaworld.human_behavior.storage import Store

    initial = build_fixture(1, 1, 21)
    with Store.create(tmp_path / "state.sqlite", initial, dashboard_indexes=True) as store:
        ctx, executor = assemble(store, tmp_path)
        try:
            schedule = EventScheduler(executor, seed=21)

            # Cost is unaffordable, although the proposed duration and destination exist.
            def expensive(obs, seed):
                return ActionIntent("attempt", obs["agent_id"], "meal", "home0", 600, cost_minor=10**12)

            for _ in range(2):
                schedule.step(expensive)
            current = read_view(tmp_path, agent="a0000", page=0, status="running", config={})
            assert not current["episodes"] and current["progress"]["commit_index"] >= 3
            intention = current["intentions"][0]
            assert intention["outcome"] == "rejected" and intention["rejection_reasons"]
            assert intention["actual_activity"] is None and intention["actual_end_s"] is None
        finally:
            ctx.recorder.close()
