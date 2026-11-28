from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "site" / "dashboard"
CITYMAP = ROOT / "site" / "citymap"
LOCALE_PATH = DASHBOARD / "locales" / "zh-CN.json"
EN_LOCALE_PATH = DASHBOARD / "locales" / "en.json"

MAP_LEGEND_KEYS = [
    "map.legend.title",
    "map.legend.color",
    "map.legend.by_state",
    "map.legend.by_agent",
    "map.legend.trail",
    "map.legend.trail_all",
    "map.legend.trail_selected",
    "map.legend.residents",
    "map.legend.roads",
    "map.legend.road_arterial",
    "map.legend.road_collector",
    "map.legend.road_local",
    "map.legend.road_bridge",
    "map.state.transit",
    "map.state.home",
    "map.state.work",
    "map.state.out",
]


def test_map_legend_node_suite():
    result = subprocess.run(
        ["node", "--test", str(DASHBOARD / "map-legend.test.js")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_both_locales_explain_every_map_colour():
    for path in (LOCALE_PATH, EN_LOCALE_PATH):
        data = json.loads(path.read_text(encoding="utf-8"))
        for key in MAP_LEGEND_KEYS:
            assert key in data, f"{path.name} is missing {key}"
            assert data[key].strip(), f"{path.name} has an empty {key}"


def test_the_renderer_draws_a_legend_and_named_states():
    source = (DASHBOARD / "citymap-view.js").read_text(encoding="utf-8")

    # The legend is built by the renderer, so every surface that shows the
    # map gets the same reading of the same colours.
    assert "cmv-legend" in source
    assert "AGENT_STATES" in source
    assert "agentStateOf" in source
    assert "setColorMode" in source
    assert "setTrailScope" in source
    # The state label reaches the resident's name pill.
    assert "stateLabelOf" in source


def test_the_standalone_viewer_uses_the_same_state_palette():
    source = (CITYMAP / "app.src.js").read_text(encoding="utf-8")
    html = (CITYMAP / "index.html").read_text(encoding="utf-8")

    for label in ("在途", "居家", "在岗", "外出"):
        assert label in source, f"the standalone viewer is missing the {label} state"
    assert "legend-state-items" in html
    assert "agent-color-mode" in html
    # The built, self-contained viewer carries the same legend.
    viewer = (CITYMAP / "viewer.html").read_text(encoding="utf-8")
    assert "legend-state-items" in viewer
    assert "agent-color-mode" in viewer
