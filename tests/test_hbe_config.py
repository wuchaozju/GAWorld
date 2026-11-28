"""Configuration errors fail before creating a run or loading plugins."""

import pytest


@pytest.mark.parametrize(
    "config",
    [
        {"needs": {"enabled": "false"}},
        {"llm": {"provider": "none", "typo": 1}},
        {"simulation": {"days": True}},
        {"simulation": {"timezone": "UTC"}},
        {"human_behavior": {"enabled": True, "engine_version": "unknown"}},
    ],
)
def test_invalid_config_rejected(config):
    from gaworld.human_behavior.config import resolve
    from gaworld.human_behavior.contracts import HBEError

    with pytest.raises(HBEError):
        resolve(config)


def test_legacy_launch_rejects_unadapted_hbe_instead_of_silently_running_old_engine():
    from gaworld.plugins import validate_runtime_config

    with pytest.raises(ValueError, match="UNSUPPORTED_FEATURE"):
        validate_runtime_config({"human_behavior": {"enabled": True}})


def test_nonfinite_disabled_parameter_is_rejected_before_creating_output(tmp_path):
    from gaworld.human_behavior.contracts import HBEError
    from gaworld.human_behavior.runtime import run

    target = tmp_path / "run"
    with pytest.raises(HBEError, match="CONFIG_INVALID"):
        run(target, config={"needs": {"threshold_enter": float("nan")}})
    assert not target.exists()
