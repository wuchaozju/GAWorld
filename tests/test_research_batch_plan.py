"""A batch cell's protocol and config are plan logic, not HTTP logic."""

import hashlib

import pytest

from gaworld.research import batch_inputs, batch_plan
from tests.test_research_batches import protocol_data


def record():
    from gaworld.research import batches

    return batches.new(protocol_data(), {"providers": ["a"], "cities": [""], "repeats": 2})


def test_cell_protocol_binds_provider_seed_and_frozen_sample():
    data = record()
    data["inputs"][""] = {
        "city": "",
        "agent_ids": [1, 2],
        "assets": {"csv_path": {"sha256": "abc"}},
        "parameters": {},
        "sample_hash": "h",
        "nonportable_hash": "n",
    }
    protocol = batch_plan.cell_protocol(data, data["cells"][0])
    assert protocol.sim_provider == "a"
    assert protocol.validity["seeds"] == [data["cells"][0]["seed"]]
    assert protocol.sample["agent_ids"] == [1, 2]
    assert protocol.sample["seed_identity"]["sha256"] == "abc"


def test_cell_config_refuses_a_model_whose_fingerprint_moved():
    data = record()
    data["inputs"][""] = {
        "city": "",
        "agent_ids": [1],
        "assets": {"csv_path": {"sha256": "abc", "path": "ignored"}},
        "parameters": {},
        "sample_hash": "h",
        "nonportable_hash": "n",
    }
    data["models"] = {"a": {"type": "openai", "model": "m"}}
    data["model_fingerprints"] = {"a": "stale"}
    base = {"llm": {"providers": {"a": {"type": "openai", "model": "m"}}}}
    with pytest.raises(ValueError):
        batch_plan.cell_config(data, data["cells"][0], base_config=base)


def test_cell_config_refuses_a_moved_fingerprint_when_the_inputs_still_match(tmp_path):
    """The model guard is its own check: matching inputs must not excuse it."""
    data = record()
    csv_path = tmp_path / "agents.csv"
    csv_path.write_text("agent_id,name\n1,A\n", encoding="utf-8")
    base = {"llm": {"providers": {"a": {"type": "openai", "model": "m"}}}}
    data["inputs"][""] = {
        "city": "",
        "agent_ids": [1],
        "assets": {
            "csv_path": {
                "sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
                "path": str(csv_path),
            }
        },
        "parameters": {},
        "sample_hash": "h",
        "nonportable_hash": batch_inputs.nonportable_hash(base),
    }
    data["models"] = {"a": {"type": "openai", "model": "m"}}
    data["model_fingerprints"] = {"a": "stale"}
    with pytest.raises(ValueError, match="模型配置已变化"):
        batch_plan.cell_config(data, data["cells"][0], base_config=base)
