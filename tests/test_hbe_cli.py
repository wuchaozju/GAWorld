"""The published launcher must invoke real HBE commands."""

import subprocess


def test_doctor_reports_scope_and_rejects_bad_config(tmp_path):
    from gaworld.human_behavior.cli import main

    assert main(["doctor", "--provider", "none"]) == 0
    config = tmp_path / "bad.json"
    config.write_text('{"llm": []}')
    assert main(["doctor", "--config", str(config)]) == 2


def test_cli_run_replay_compare_and_launcher(tmp_path):
    from gaworld.human_behavior.cli import main

    config = tmp_path / "config.json"
    config.write_text('{"simulation":{"agents":1,"days":1,"seed":5}}')
    assert main(["run", "--config", str(config), "--output", str(tmp_path / "run")]) == 0
    assert main(["replay", "--run", str(tmp_path / "run"), "--output", str(tmp_path / "replay")]) == 0
    assert (
        main(
            [
                "compare",
                "--left",
                str(tmp_path / "run"),
                "--right",
                str(tmp_path / "replay"),
                "--mode",
                "exact",
            ]
        )
        == 0
    )
    result = subprocess.run(["./tools/hbe", "doctor", "--provider", "none"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert '"implementation_status":"p1"' in result.stdout


def test_compare_rejects_incompatible_modes_versions_and_missing_manifest(tmp_path):
    import json
    import shutil

    from gaworld.human_behavior.cli import main

    left, right = tmp_path / "left", tmp_path / "right"
    assert main(["run", "--agents", "1", "--days", "1", "--output", str(left)]) == 0
    shutil.copytree(left, right)
    command = ["compare", "--left", str(left), "--right", str(right)]
    original = json.loads((right / "manifest.json").read_text())
    for key, value in (
        ("engine_mode", "legacy"),
        ("mechanism_version", "future"),
        ("code_fingerprint", "another"),
        ("config_hash", "different"),
        ("input_hash", "different"),
    ):
        (right / "manifest.json").write_text(json.dumps(original | {key: value}))
        assert main(command) == 4
    (right / "manifest.json").unlink()
    assert main(command) == 4


def test_dashboard_service_does_not_import_offline_runtime():
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.modules['resource'] = None; from gaworld.human_behavior import service; assert 'gaworld.human_behavior.runtime' not in sys.modules",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_replay_manifest_only_advertises_materialized_files(tmp_path):
    import json

    from gaworld.human_behavior.cli import main

    source, target = tmp_path / "source", tmp_path / "replay"
    assert main(["run", "--agents", "1", "--days", "1", "--output", str(source)]) == 0
    assert main(["replay", "--run", str(source), "--output", str(target)]) == 0
    manifest = json.loads((target / "manifest.json").read_text())
    assert manifest["status"] == "replayed"
    assert all((target / name).is_file() for name in manifest["artifacts"].values())
