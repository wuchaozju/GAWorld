import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from gaworld.background.interview import interview
from gaworld.background.population import Population, Scenario
from gaworld.background.store import World
from gaworld.kernel import build_kernel
from gaworld.plugins import builtin_plugins
from gaworld.sim.period import DayBoundary, emit_day_end


def test_matched_worlds_and_district_accounting():
    closed = Population.create(Scenario(3000, 42))
    open_world = Population.create(Scenario(3000, 42, closure_line=0))
    for day in range(1, 31):
        row = closed.step()
        control = open_world.step()
        assert sum(row["daytime_population"]) == 3000
        assert row["attended"] + row["missed"] == control["attended"]
        assert row["affected"] == row["missed"] + row["diverted"]
        assert sum(row["missed_by_home"]) == row["missed"]
        assert sum(row["boardings"]) == sum(control["boardings"]) - row["missed"]
        if 8 <= day <= 12:
            assert row["affected"] > 0
            assert row["boardings"][0] == 0
            assert row["boardings"][1] == control["boardings"][1] + row["diverted"]
        else:
            assert row == control


def test_interview_roundtrip_and_failed_response(tmp_path):
    world = World(tmp_path)
    world.advance(8, Scenario(3000, 42))
    person = world.first_affected()
    before = world.resident(person)
    assert before["tier"] == "background"

    def ask(respondent, question, prompt, images):
        assert respondent.ref == before["id"]
        assert "前台" in prompt and before["id"] in prompt
        if question.kind == "choice":
            return json.dumps({"choice": "骑车"})
        return "我记得停运。"

    with pytest.raises(ValueError):
        interview(world, person, ask=lambda *args: "", source="test")
    assert world.resident(person) == before
    record = interview(world, person, ask=ask, source="test")
    assert record["foreground"]["tier"] == "foreground"
    assert record["foreground"]["affected_days"] == before["affected_days"]
    restored = World(tmp_path)
    assert restored.resident(person)["commute"] == "骑车"
    assert restored.resident(person)["tier"] == "background"
    restored.advance(30)
    assert restored.resident(person)["affected_days"] == before["affected_days"]
    assert restored.resident(person)["cycling_days"] > 0
    assert restored.history(person) == [record]
    with pytest.raises(ValueError):
        world.advance(31, Scenario(4000, 42))


def test_plugin_coarse_replay_and_concurrent_retry(tmp_path):
    plugin = next(p for p in builtin_plugins() if p.id == "background_population")
    ctx = build_kernel({"memory_dir": str(tmp_path)}, load_entry_points=False)
    plugin.setup(ctx)
    emit_day_end(ctx.bus, DayBoundary(1, 2, True, True))
    assert not list(tmp_path.iterdir())
    ctx.config["background_population"] = {"enabled": True, "size": 300}
    plugin.setup(ctx)
    boundary = DayBoundary(1, 10, True, True)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: emit_day_end(ctx.bus, boundary), range(2)))
    world = World(tmp_path / "background_population")
    with world.read() as pop:
        assert len(pop.days) == pop.day == 10
        expected = Population.create(Scenario(300))
        for _ in range(10):
            expected.step()
        np.testing.assert_array_equal(pop.columns["attendance"], expected.columns["attendance"])
        assert pop.days == expected.days


def test_scenario_report_persists_the_foreground_round(tmp_path):
    from gaworld.background.experiment import run_scenario

    def ask(respondent, question, prompt, images):
        return '{"choice":"骑车"}' if question.kind == "choice" else "我经历了停运。"

    report = run_scenario(tmp_path / "run", Scenario(1200), ask=ask, source="test")
    assert report["days"] == 30
    assert report["closure_totals"]["affected"] > 0
    assert report["resident_at_end"]["cycling_days"] > 0
    assert report["checkpoint_bytes"] > 0
    assert json.loads((tmp_path / "run/report.json").read_text()) == report
    with pytest.raises(FileExistsError):
        run_scenario(tmp_path / "run", Scenario(1200), ask=ask, source="test")


def test_offline_cli_and_interrupted_checkpoint(tmp_path, monkeypatch, capsys):
    from gaworld.background.__main__ import main

    path = str(tmp_path / "open")
    main(["init", path, "--size", "123", "--closure-line", "0"])
    main(["advance", path, "--day", "9"])
    main(["resident", path, "--id", "1"])
    assert '"tier": "background"' in capsys.readouterr().out
    world = World(tmp_path / "open")
    before = world.resident(1)
    assert before["day"] == 9

    def fail(src, dst):
        raise OSError("full disk")

    monkeypatch.setattr("gaworld.background.store.os.replace", fail)
    with pytest.raises(OSError, match="full disk"):
        world.advance(10)
    assert world.resident(1) == before
