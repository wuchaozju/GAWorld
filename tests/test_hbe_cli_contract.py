"""Published P1 commands exercise real fixtures, YAML and pytest."""

import json

from gaworld.human_behavior.cli import main


def test_fixture_build_yaml_run_and_artifact_mapping(tmp_path):
    fixture, output = tmp_path / "fixture", tmp_path / "run"
    assert (
        main(
            [
                "fixtures",
                "build",
                "--scenario",
                "commute_disruption",
                "--agents",
                "2",
                "--days",
                "2",
                "--seed",
                "21",
                "--out",
                str(fixture),
            ]
        )
        == 0
    )
    config = tmp_path / "config.yaml"
    config.write_text("simulation:\n  agents: 2\n  days: 2\n  seed: 21\nllm:\n  provider: none\n")
    assert main(["run", "--config", str(config), "--fixture-dir", str(fixture), "--output", str(output)]) == 0
    assert (output / "config.resolved.yaml").exists()
    assert (
        json.loads((output / "manifest.json").read_text())["input_hash"]
        == json.loads((fixture / "input_manifest.json").read_text())["hash"]
    )


def test_config_environment_and_cli_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv("GAWORLD_HBE_SEED", "33")
    config = tmp_path / "config.json"
    config.write_text('{"simulation":{"agents":1,"days":1,"seed":11}}')
    assert main(["run", "--config", str(config), "--seed", "44", "--output", str(tmp_path / "run")]) == 0
    assert json.loads((tmp_path / "run/config.resolved.json").read_text())["simulation"]["seed"] == 44


def test_duplicate_yaml_keys_rejected_before_output(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("simulation:\n  seed: 1\n  seed: 2\n")
    assert main(["run", "--config", str(config), "--output", str(tmp_path / "run")]) == 2
    assert not (tmp_path / "run").exists()


def test_ollama_suite_uses_only_requested_model_and_keeps_budget(tmp_path, monkeypatch):
    from gaworld.human_behavior import model_cli

    seen = []

    def unavailable(config, path):
        seen.append(config["llm"])
        return {"valid": False, "model_requests": 0}

    monkeypatch.setattr(model_cli, "probe", unavailable)
    assert (
        main(["test", "--suite", "ollama", "--model", "gemma4:e4b", "--output", str(tmp_path / "custom")])
        != 0
    )
    assert seen[-1]["model"] == "gemma4:e4b"
    assert seen[-1]["max_requests_per_run"] == 18
    assert main(["test", "--suite", "ollama", "--output", str(tmp_path / "original")]) != 0
    assert seen[-1]["model"] == "gemma3n:e4b"
    assert main(["test", "--suite", "unit", "--model", "unused", "--output", str(tmp_path / "invalid")]) != 0
    assert not (tmp_path / "invalid").exists()


def test_ollama_smoke_rejects_failed_child_before_reading_partial_outputs(tmp_path, monkeypatch):
    from gaworld.human_behavior import model_cli

    monkeypatch.setattr(model_cli, "probe", lambda config, directory: {"valid": True, "model_requests": 1})

    class FailedChild:
        returncode = 5

        def __init__(self, command, **kwargs):
            run = tmp_path / "study" / "run"
            run.mkdir()
            (run / "p2.json").write_text('{"valid": true}')

        def wait(self, timeout):
            return self.returncode

    monkeypatch.setattr(model_cli.subprocess, "Popen", FailedChild)
    result = model_cli.smoke(tmp_path / "study", model="gemma4:e4b")
    assert result["status"] == "failed" and result["exit_code"] == 5 and not result["valid"]
