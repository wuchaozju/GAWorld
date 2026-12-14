"""The dashboard can opt into effect reuse without changing any other run defaults."""

from gaworld.apps import settings_api, world_paths


def test_effect_cache_settings_are_opt_in_and_editable(tmp_path, monkeypatch):
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(world_paths, "DASHBOARD_CONFIG_PATH", str(tmp_path / "settings.json"))
    overview = settings_api.overview()
    defaults = overview["defaults"]["cognition_cache"]
    assert defaults == {
        "enabled": False,
        "event_effect": True,
        "policy_effect": True,
        "action_space": False,
        "location_bias": False,
        "max_entries": 50_000,
    }
    section = next(s for s in overview["sections"] if s["id"] == "simulation")
    assert "cognition_cache" in section["keys"]
    for path in ["cognition_cache", *(f"cognition_cache.{key}" for key in defaults)]:
        assert {"label", "label_en", "help", "help_en"} <= overview["docs"][path].keys()

    patch = {
        "enabled": True,
        "policy_effect": False,
        "action_space": True,
        "location_bias": True,
        "max_entries": 200,
    }
    saved = settings_api.save_config({"cognition_cache": patch})
    assert saved["tree"]["cognition_cache"] == defaults | patch
    assert saved["defaults"]["cognition_cache"] == defaults
    assert world_paths.dashboard_config() == {"cognition_cache": patch}
