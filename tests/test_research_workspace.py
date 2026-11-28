"""The workspace is where the engine lives; the config root follows it."""

import json

import pytest


def test_resolve_workspace_prefers_the_environment_variable(tmp_path, monkeypatch):
    from gaworld import launcher

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "generative_city_sim.py").write_text("print('hi')\n", encoding="utf-8")
    monkeypatch.setenv("GAWORLD_WORKSPACE", str(workspace))
    assert launcher.resolve_workspace() == workspace.resolve()


def test_resolve_workspace_rejects_a_directory_without_the_engine(tmp_path, monkeypatch):
    from gaworld import launcher

    monkeypatch.setenv("GAWORLD_WORKSPACE", str(tmp_path))
    with pytest.raises(ValueError):
        launcher.resolve_workspace()


def test_effective_config_can_be_rooted_elsewhere(tmp_path, monkeypatch):
    from gaworld.apps import world_paths

    (tmp_path / "dashboard_config.json").write_text(
        json.dumps({"background": "rooted here"}), encoding="utf-8"
    )
    config = world_paths.effective_config(root=str(tmp_path))
    assert config["background"] == "rooted here"


def test_effective_config_without_a_root_is_unchanged():
    from gaworld.apps import world_paths

    assert world_paths.effective_config() == world_paths.effective_config(root=None)
