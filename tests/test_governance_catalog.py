"""Check the contract shared by all governance families, including stored results."""

import json
import math
from collections import Counter
from pathlib import Path

import pytest

from gaworld.research import governance as gov
from gaworld.research.governance.references import REFERENCES, SOURCE


def test_catalog_groups_sources_units_and_localization():
    catalog = gov.catalog()
    assert len({s["key"] for s in catalog}) == 25
    assert Counter(s["family"] for s in catalog) == dict.fromkeys(
        ("collective", "cognition", "teams", "incentives", "institutions"), 5
    )
    assert set(REFERENCES) == {s["key"] for s in catalog if s["family"] != "collective"}
    folder = Path(__file__).resolve().parents[1] / "site/dashboard/locales"
    for code in ("en", "zh-CN"):
        locale = json.loads((folder / (code + ".json")).read_text())
        for spec in catalog:
            assert spec["source"].startswith("https://")
            assert (spec["source"] == SOURCE) == (spec["family"] == "collective")
            assert spec["arms"].keys() == spec["instructions"].keys()
            assert spec["guidance"].keys() == spec["arms"].keys() - {"control"}
            assert all(text.strip() for text in spec["guidance"].values())
            assert set(spec["neutral"]).isdisjoint(spec["lower"])
            assert not set(spec["neutral"]) - spec["metrics"].keys()
            assert next(iter(spec["metrics"])) not in spec["neutral"]
            assert spec["units"].keys() <= spec["metrics"].keys()
            assert set(spec["units"].values()) <= {"ratio", "number"}
            assert locale["gov.family_" + spec["family"]]
            prefix = "gov." + spec["key"] + "."
            for field in ("title", "question", "hypothesis", "setup", "offline", "theory", "check"):
                assert locale[prefix + field]
            for field in ("metrics", "arms", "instructions"):
                for key in spec[field]:
                    assert locale[prefix + field + "." + key]


@pytest.mark.parametrize("spec", gov.catalog(), ids=lambda s: s["key"])
def test_complete_paired_experiment_contract(spec):
    config = {"scenario": spec["key"], "interventions": list(spec["arms"])[1:], "team_size": 3, "trials": 10}
    result = gov.run(config)
    assert result["source"] == spec["source"]
    assert result["design"] == spec
    assert 0 < result["decisions"] <= 30 * spec["rounds"] * len(spec["arms"])
    for step in result["trials"]:
        assert set(step["metrics"]) == spec["arms"].keys()
        for metrics in step["metrics"].values():
            assert metrics.keys() == spec["metrics"].keys()
            for key, value in metrics.items():
                assert math.isfinite(value)
                if spec["units"].get(key, "ratio") == "ratio":
                    assert 0 <= value <= 1
    for arm in config["interventions"]:
        for key, row in result["summary"][arm].items():
            assert len(row["interval"]) == 2
            if key in spec["neutral"]:
                assert row["better"] is row["worse"] is None


def test_attribution_interaction_is_paired_and_needs_the_four_cells():
    config = {
        "scenario": "correlation",
        "interventions": ["independent", "copied", "attributed"],
        "trials": 10,
    }
    assert gov.run(config)["label_effects"] == {
        "metric": "weight",
        "independent": 0.0,
        "copied": -0.5,
        "interaction": -0.5,
        "interval": [-0.5, -0.5],
    }
    assert gov.run(dict(config, trials=9))["label_effects"]["interval"] is None
    assert not gov.run(dict(config, interventions=["copied", "attributed"]))["label_effects"]
