"""The scale gate must keep measured pilots distinct from the full horizon."""

import json


def test_cli_measures_then_blocks_full_scale_on_the_target_volume(tmp_path, monkeypatch):
    from gaworld.human_behavior import scale
    from gaworld.human_behavior.cli import main

    monkeypatch.setattr(scale, "PILOTS", ((4, 1),))
    monkeypatch.setattr(scale, "available_bytes", lambda _path: 2 * 1024**3)
    settings = {key: {"enabled": True} for key in ("social", "learning", "needs", "decision", "subsidy")}
    config = tmp_path / "settings.json"
    config.write_text(json.dumps(settings))
    directory = tmp_path / "scale"
    assert (
        main(
            ["bench", "--suite", "scale", "--config", str(config), "--seed", "21", "--output", str(directory)]
        )
        != 0
    )
    report = json.loads((directory / "scale.json").read_text())
    assert report["status"] == "blocked_disk"
    assert not report["valid"]
    pilot, target = report["runs"]
    assert (pilot["agents"], pilot["days"], pilot["status"]) == (4, 1, "completed")
    assert pilot["events"] > 0 and pilot["rss_bytes"] > 0 and pilot["decisions"] > 0
    assert pilot["model_requests"] == pilot["socket_attempts"] == 0
    assert (target["agents"], target["days"], target["launched"]) == (1000, 30, False)
    assert target["estimated_required_free_bytes"] > target["available_before_bytes"]
    assert "elapsed_s" not in target
    assert not (directory / "1000x30").exists()


def test_footprint_includes_pending_checkpoint_and_export_overlap():
    from gaworld.human_behavior.scale import projected_free_bytes

    pilot = {
        "agents": 2,
        "days": 1,
        "db_bytes": 100,
        "noncheckpoint_nondb_bytes": 50,
        "sampled_peak_bytes": 300,
    }
    assert projected_free_bytes([pilot], 10, 2) == 1024**3 + 5625


def test_target_process_failure_keeps_partial_pilot_evidence(tmp_path, monkeypatch):
    from gaworld.human_behavior import scale
    from gaworld.human_behavior.contracts import HBEError

    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({key: {"enabled": True} for key in ("social", "learning", "needs", "decision", "subsidy")})
    )
    monkeypatch.setattr(scale, "PILOTS", ((12, 1),))
    monkeypatch.setattr(scale, "available_bytes", lambda _path: 2**50)

    def subprocess_outcome(directory, row, settings, report):
        assert settings["simulation"]["seed"] == report["seed"]
        if (row["agents"], row["days"]) == (1000, 30):
            row["launched"] = True
            raise HBEError("BENCHMARK_CHILD_FAILED", "injected process failure")
        row.update(status="completed", db_bytes=1, noncheckpoint_nondb_bytes=2, sampled_peak_bytes=3)

    monkeypatch.setattr(scale, "_measure", subprocess_outcome)
    directory = tmp_path / "scale"
    result = scale.run_scale(directory, seed=21, config_path=config)
    assert result == json.loads((directory / "scale.json").read_text())
    assert [r["status"] for r in result["runs"]] == ["completed", "failed"]
    assert not result["valid"] and result["status"] == "failed"


def test_scale_refuses_open_model_or_disabled_p3_modules(tmp_path):
    import pytest

    from gaworld.human_behavior import scale
    from gaworld.human_behavior.contracts import HBEError

    cfg = tmp_path / "off.json"
    cfg.write_text("{}")
    with pytest.raises(HBEError, match="CONFIG_INVALID"):
        scale.run_scale(tmp_path / "out", seed=21, config_path=cfg)
    assert not (tmp_path / "out").exists()
