"""Organization-page switches must reach the same world as the next simulation."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from gaworld.accounts.context import WORLD
from gaworld.apps import dashboard_server as dashboard
from gaworld.apps import runs, world_paths
from gaworld.education.plugin import EducationPlugin
from gaworld.kernel import build_kernel
from gaworld.media.plugin import MediaPlugin
from gaworld.settings import overrides
from gaworld.settings.defaults import build_default_config


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    path = tmp_path / "dashboard_config.json"
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(world_paths, "DASHBOARD_CONFIG_PATH", str(path))
    monkeypatch.setattr(overrides, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("GAWORLD_IGNORE_LOCAL_CONFIG", "0")
    monkeypatch.delenv("GAWORLD_CONFIG_OVERRIDES", raising=False)
    path.write_text('{"education":{"aid_budget_cents":50},"media":{"auto_digest":{"enabled":false}}}')
    token = WORLD.set(None)
    try:
        yield path
    finally:
        WORLD.reset(token)


@pytest.mark.parametrize("personal", [False, True])
def test_saved_switches_match_plugin_registration(config_file, personal, monkeypatch):
    initial = config_file.read_bytes()
    if personal:
        WORLD.set({"id": "w00000001"})
        world_paths.atomic_write_json(world_paths.config_path(), {"education": {"aid_source": "government"}})
    previous = dashboard._config_summary()
    assert previous["education"] == {"enabled": False}
    assert previous["media"] == {"enabled": True}
    dashboard._save_config_patch({"education": {"enabled": True}})
    saved = dashboard._save_config_patch({"media": {"enabled": False}})
    assert saved["education"] == {"enabled": True}
    assert saved["media"] == {"enabled": False}
    if personal:
        assert config_file.read_bytes() == initial
        assert json.loads(Path(world_paths.config_path()).read_text()) == {
            "education": {"enabled": True, "aid_source": "government"},
            "media": {"enabled": False},
        }
    cfg = world_paths.effective_config()
    env = runs.simulation_env(cluster_overrides={})
    if personal:
        monkeypatch.setenv("GAWORLD_CONFIG_OVERRIDES", env["GAWORLD_CONFIG_OVERRIDES"])
    child = overrides.apply_runtime_overrides(build_default_config())
    for name in ("education", "media"):
        assert child[name] == cfg[name]
    assert child["education"]["aid_budget_cents"] == 50
    assert child["media"]["auto_digest"]["enabled"] is False
    child["records"] = {"output_dir": str(config_file.parent / "records")}
    sim = build_kernel(child, load_entry_points=False)
    EducationPlugin().setup(sim)
    MediaPlugin().setup(sim)
    assert "education.change" in sim.controller.intervention_names()
    assert "media.publish" not in sim.controller.intervention_names()


@pytest.mark.parametrize("section", ["education", "media"])
@pytest.mark.parametrize(
    "block", [None, {}, True, {"enabled": 1}, {"enabled": "false"}, {"enabled": True, "other": {}}]
)
def test_reject_unsupported_edits_before_writing(config_file, section, block):
    before = config_file.read_bytes()
    with pytest.raises(ValueError, match=section):
        dashboard._save_config_patch({"sim_days": 3, section: block})
    assert config_file.read_bytes() == before


def test_environment_override_cannot_be_silently_ignored(config_file, monkeypatch):
    monkeypatch.setenv("GAWORLD_CONFIG_OVERRIDES", '{"media":{"enabled":false}}')
    before = config_file.read_bytes()
    assert dashboard._config_summary()["media"] == {"enabled": False}
    with pytest.raises(ValueError, match="media"):
        dashboard._save_config_patch({"media": {"enabled": True}})
    assert config_file.read_bytes() == before


def test_concurrent_switches_keep_both_settings(config_file, monkeypatch):
    ready = Barrier(2, timeout=5)
    validate = dashboard._sanitize_config_patch

    def simultaneous_requests(payload):
        patch = validate(payload)
        ready.wait()
        return patch

    monkeypatch.setattr(dashboard, "_sanitize_config_patch", simultaneous_requests)
    requests = [{"education": {"enabled": True}}, {"media": {"enabled": False}}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(dashboard._save_config_patch, requests))
    saved = json.loads(config_file.read_text())
    assert saved["education"] == {"enabled": True, "aid_budget_cents": 50}
    assert saved["media"] == {"enabled": False, "auto_digest": {"enabled": False}}
