import base64
import copy
import io
import json
import zipfile

import pytest

from gaworld.research import batch_export
from tests.test_research_batch_api import create
from tests.test_research_batch_api import env as batch_env

env = batch_env


def unpack(batch):
    exported = batch_export.export_zip(batch)
    archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(exported["data"])))
    manifest = json.loads(archive.read("experiment.json"))
    files = {
        name: base64.b64encode(archive.read(name)).decode()
        for name in archive.namelist()
        if name.startswith("inputs/")
    }
    return archive, {"bundle": manifest, "files": files}


def test_export_has_runnable_python_and_no_credentials(env):
    _, source, _ = env
    batch = create(source)
    archive, payload = unpack(batch)
    script = archive.read("run_experiment.py").decode()
    compile(script, "run_experiment.py", "exec")
    assert "gaworld.research.standalone" in script
    assert "GAWorldClient" not in script
    assert "gaworld_client.py" not in archive.namelist()
    assert {"README.md", "experiment.json", "run_experiment.py"} <= set(archive.namelist())
    assert "SECRET_A" not in str(payload) and "SECRET_B" not in str(payload)
    assert "/Users/" not in json.dumps(payload["bundle"])
    imported = batch_export.import_bundle(payload)
    assert imported["id"] != batch["id"]
    assert imported["protocol_hash"] == batch["protocol_hash"]
    assert imported["status"] == "draft"
    assert imported["inputs"][""]["sample_hash"] == batch["inputs"][""]["sample_hash"]


def test_import_rejects_tampering_path_injection_and_version_drift(env):
    _, source, _ = env
    _, payload = unpack(create(source))
    cases = []
    changed = copy.deepcopy(payload)
    changed["files"][next(iter(changed["files"]))] = base64.b64encode(b"bad").decode()
    cases.append(changed)
    changed = copy.deepcopy(payload)
    changed["bundle"]["inputs"][""]["parameters"]["plugins"] = ["evil.py"]
    cases.append(changed)
    changed = copy.deepcopy(payload)
    changed["bundle"]["epoch"] = -1
    cases.append(changed)
    changed = copy.deepcopy(payload)
    changed["bundle"]["inputs"][""]["assets"]["csv_path"]["name"] = "../../secret"
    cases.append(changed)
    for changed in cases:
        with pytest.raises(ValueError):
            batch_export.import_bundle(changed)


def test_export_rejects_changed_frozen_inputs(env):
    _, source, _ = env
    batch = create(source)
    from pathlib import Path

    Path(batch["inputs"][""]["assets"]["csv_path"]["path"]).write_text("tampered")
    with pytest.raises(ValueError):
        batch_export.export_zip(batch)


def test_import_refuses_a_schema_one_package(env):
    _, source, _ = env
    _, payload = unpack(create(source))
    payload["bundle"]["schema"] = 1
    with pytest.raises(ValueError, match="schema"):
        batch_export.import_bundle(payload)
