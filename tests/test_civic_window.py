from copy import deepcopy
from types import SimpleNamespace

from gaworld.apps.parallel_worlds_api import PRESETS
from gaworld.kernel import Plugin
from gaworld.parallel.runner import analyze_experiment, prepare_experiment
from gaworld.parallel.spec import normalize_experiment


def test_window_experiment_pairs_every_applicant_and_survives_restart(tmp_path):
    preset = next((p for p in PRESETS if p["id"] == "civic_window"), None)
    assert preset, "The paired service experiment must be available in the workbench"
    from gaworld.public_sector.civic_window import CivicWindowPlugin

    spec = normalize_experiment({**preset, "seed": 42, "sim_days": 3})
    source = tmp_path / "seed.csv"
    source.write_text("id,name\n1,Example\n")
    manifest = prepare_experiment(spec, str(tmp_path), base_config={"csv_path": str(source)})
    roster = [{"id": n, "name": f"居民 {n}"} for n in range(1, 31)]
    for branch in spec.worlds:
        directory = tmp_path / manifest["worlds"][branch.id]["dir"] / "records"
        handlers = {}
        ctx = SimpleNamespace(
            config={**branch.config, "random_seed": 42},
            bus=SimpleNamespace(on=lambda key, fn, handlers=handlers, **_: handlers.update({key: fn})),
            recorder=SimpleNamespace(base_dir=directory),
        )
        for day in [1, 2, 2, 3]:
            plugin = CivicWindowPlugin()
            assert isinstance(plugin, Plugin)
            plugin.setup(ctx)
            hook = {"day": day, "period_days": 1, "agents": list(reversed(roster))}
            handlers["on_day_start"](hook)
            handlers["on_day_end"](hook)
    result = analyze_experiment(str(tmp_path), manifest)["civic_window"]
    assert result["paired"]
    a, b, split = result["worlds"]
    assert split["periods"] == [[480, 720], [960, 1200]]
    assert a["need"] == b["need"] == 30
    assert a["completed"] != b["completed"]
    for world in [a, b, split]:
        rows = world["residents"]
        assert world["completed"] == sum(r["status"] == "completed" for r in rows)
        assert world["total_minutes"] == sum(r["minutes"] for r in rows)
        assert {r["id"] for r in rows} == set(range(1, 31))
        assert all(sum(e["kind"] == "completed" for e in r["events"]) <= 1 for r in rows)
    assert any(x["status"] != y["status"] for x, y in zip(a["residents"], b["residents"], strict=True))
    assert any(r["status"] == "not_arrived" for w in (a, b) for r in w["residents"])
    assert analyze_experiment(str(tmp_path), manifest)["civic_window"] == result


def test_queue_deadline_and_capacity():
    from gaworld.public_sector.civic_window import serve_day

    person = {
        "id": 1,
        "name": "A",
        "shift": "flex",
        "free": 540,
        "until": 1200,
        "trip": 10,
        "patience": 5,
        "status": "not_arrived",
        "minutes": 0,
        "visits": 0,
        "events": [],
    }
    rows = [deepcopy(person) | {"id": i} for i in range(2)]
    serve_day(rows, day=1, opening=540, seed=0)
    assert sorted(r["status"] for r in rows) == ["completed", "left_queue"]
    left = next(r for r in rows if r["status"] == "left_queue")
    assert left["minutes"] == 25
    assert left["visits"] == 1


def test_frozen_world_roster_and_partial_results(tmp_path):
    import json

    import pytest

    from gaworld.apps.parallel_worlds_api import _has_data
    from gaworld.parallel.civic_worker import run

    preset = next(p for p in PRESETS if p["id"] == "civic_window")
    source = tmp_path / "seed.csv"
    source.write_text("id,name\n7,甲\n8,乙\n9,丙\n", encoding="utf-8-sig")
    spec = normalize_experiment({**preset, "agent_ids": [7, 9]})
    manifest = prepare_experiment(spec, str(tmp_path), base_config={"csv_path": str(source)})
    root = tmp_path / manifest["root"]
    frozen = root / "applicants.json"
    assert [x["id"] for x in json.loads(frozen.read_text())] == [7, 9]
    source.write_text("id,name\n7,新名字\n")
    a, b, c = [tmp_path / w["dir"] for w in manifest["worlds"].values()]
    run(frozen, c, 42, 8, 3, [[8, 12], [16, 20]])
    run(frozen, a, 42, 9, 3)
    assert not _has_data(str(tmp_path), manifest)
    assert not analyze_experiment(str(tmp_path), manifest)["civic_window"]["paired"]
    run(frozen, b, 42, 9, 1)
    assert not analyze_experiment(str(tmp_path), manifest)["civic_window"]["paired"]
    run(frozen, b, 42, 9, 3)
    study = analyze_experiment(str(tmp_path), manifest)["civic_window"]
    assert study["paired"] and _has_data(str(tmp_path), manifest)
    assert study["worlds"][0]["residents"] == study["worlds"][1]["residents"]
    for bad in ({"sim_days": 4}, {"worlds": [preset["worlds"][0], {"label": "缺窗口配置"}]}):
        with pytest.raises(ValueError):
            normalize_experiment({**preset, **bad})


def test_split_hours_and_midday_closure():
    import pytest

    from gaworld.public_sector.civic_window import opening_periods, serve_day

    periods = opening_periods({"opening_hours": [[8, 12], [16, 20]]})
    for hours in ([[8, 13], [12, 15]], [[8, 12], [17, 20]], [[16, 20], [8, 12]], []):
        with pytest.raises(ValueError):
            opening_periods({"opening_hours": hours})

    def applicant(i, free):
        return {
            "id": i,
            "free": free,
            "until": 21 * 60,
            "trip": 10,
            "patience": 45,
            "minutes": 0,
            "visits": 0,
            "status": "not_arrived",
            "events": [],
        }

    rows = [applicant(1, 690), applicant(2, 690), applicant(3, 695)]
    serve_day(rows, day=1, periods=periods, seed=42)
    assert {r["status"] for r in rows[:2]} == {"completed", "left_queue"}
    assert [e["minute"] for e in rows[2]["events"] if e["kind"] == "accepted"] == [960]
    assert all(r["visits"] == 1 for r in rows)
    assert all(
        any(start <= e["minute"] <= end - 20 for start, end in periods)
        for r in rows
        for e in r["events"]
        if e["kind"] == "accepted"
    )


def test_balance_is_a_within_seed_minimum_and_missing_shift_is_excluded():
    from gaworld.parallel.civic_window import compare_seeds

    def report(seed, day, evening):
        arm = {
            "id": "split",
            "label": "分段",
            "opening": 480,
            "periods": [[480, 720], [960, 1200]],
            "days": 3,
            "residents": [{"id": 1, "name": "甲"}],
            "rate": 0.5,
            "shifts": {"day": {"rate": day}, "evening": {"rate": evening}},
        }
        return {"seed": seed, "civic_window": {"paired": True, "worlds": [arm]}}

    runs = [report(42, 1, 0.5), report(43, 0.5, 1), report(44, None, 1)]
    group = compare_seeds(runs[0]["civic_window"], runs)
    assert group["seeds"] == [42, 43]
    assert group["excluded"] == [44]
    [avg] = group["averages"]
    assert avg["day"] == avg["evening"] == 0.75
    assert avg["floor"] == 0.5


def test_evening_rebooking_uses_one_counter_and_requires_another_feasible_round_trip():
    from gaworld.public_sector.civic_window import serve_day

    def person(i, free, until):
        return {
            "id": i,
            "free": free,
            "until": until,
            "trip": 10,
            "patience": 5,
            "minutes": 0,
            "visits": 0,
            "status": "not_arrived",
            "events": [],
        }

    rows = [person(1, 630, 1140), person(2, 631, 1140), person(3, 632, 720), person(4, 1010, 1260)]
    control = deepcopy(rows)
    periods = [[480, 780], [1020, 1200]]
    serve_day(control, day=1, seed=71, periods=periods)
    serve_day(rows, day=1, seed=71, periods=periods, evening_rebooking=True)
    assert [r["status"] for r in control] == ["completed", "left_queue", "left_queue", "completed"]
    assert [r["status"] for r in rows] == ["completed", "completed", "left_queue", "left_queue"]
    assert [r["visits"] for r in rows] == [1, 2, 1, 1]
    assert rows[1]["minutes"] == 65
    assert [e["minute"] for e in rows[1]["events"] if e["kind"] == "accepted"] == [1020]
    assert [e["minute"] for e in rows[1]["events"]] == sorted(e["minute"] for e in rows[1]["events"])


def test_daily_rebooking_limit_resets_and_survives_worker_restart(tmp_path):
    import json
    from collections import Counter

    import pytest

    from gaworld.parallel.civic_worker import run
    from gaworld.public_sector.civic_window import FILENAME, opening_periods

    roster = tmp_path / "residents.json"
    roster.write_text(json.dumps([{"id": i} for i in range(1, 55)]))
    periods = [[8, 13], [17, 20]]
    run(roster, tmp_path / "limited", 48, 8, 1, periods, True, 1)
    run(roster, tmp_path / "limited", 48, 8, 3, periods, True, 1)
    study = json.loads((tmp_path / "limited" / "records" / FILENAME).read_text())
    bookings = Counter(e["day"] for r in study["residents"] for e in r["events"] if e["kind"] == "rebooked")
    assert study["daily_rebooking_limit"] == 1
    assert bookings == {1: 1, 2: 1, 3: 1}
    with pytest.raises(ValueError, match="改约上限"):
        run(roster, tmp_path / "limited", 48, 8, 3, periods, True, 2)
    for invalid in (-1, True, 0.5):
        with pytest.raises(ValueError, match="改约上限"):
            opening_periods(
                {"opening_hours": periods, "evening_rebooking": True, "daily_rebooking_limit": invalid}
            )
