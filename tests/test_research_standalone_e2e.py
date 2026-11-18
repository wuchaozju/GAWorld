"""The whole round trip: export a package, run it with no server, read it back."""

import base64
import io
import zipfile

from gaworld.research import batch_export, standalone
from tests.test_research_batch_api import create
from tests.test_research_batch_api import env as batch_env

env = batch_env


def test_package_runs_in_process_and_produces_a_report(env, tmp_path, monkeypatch):
    root, source, _ = env
    exported = batch_export.export_zip(create(source))
    archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(exported["data"])))
    package = root / "package"
    archive.extractall(package)

    from gaworld.apps import research_api
    from gaworld.research import backends

    def fake_runner(spec, seed, report):
        return {
            "root": f"output/parallel_worlds/{spec.name}",
            "id": spec.name,
            "status": "done",
            # ``spec.worlds`` holds WorldSpec dataclasses, which are
            # unhashable — the status map is keyed by world id.
            "world_status": {world.id: "done" for world in spec.worlds},
            "report": {},
        }

    monkeypatch.setattr(backends, "default_seed_runner", lambda **kwargs: fake_runner)
    output = root / "results"
    record = standalone.run_package(
        package,
        output=output,
        repo_root=str(root),
        base_config=research_api._base_config(),
    )
    assert record["status"] == "done", record["cells"]
    assert (output / "batch.json").is_file()
    assert (output / "report.md").is_file()
    report = (output / "report.md").read_text(encoding="utf-8")
    assert "批次比较" in report


def test_check_only_reads_the_package_without_calling_a_model(env, tmp_path):
    """The check a researcher runs before paying for a single token."""
    root, source, _ = env
    exported = batch_export.export_zip(create(source))
    archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(exported["data"])))
    package = root / "package"
    archive.extractall(package)

    from gaworld.apps import research_api

    assert (
        standalone.check_package(
            package,
            repo_root=str(root),
            base_config=research_api._base_config(),
        )
        == 0
    )
