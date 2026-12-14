"""Revoke access to one prepared bundle and remove its registered local material."""

import fcntl
import hashlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from .contracts import HBEError, canonical
from .p4_data import SPLITS, read_metadata
from .storage import fsync_directory


def _mark(path: Path, marker: dict) -> None:
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(canonical(marker) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
        fsync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


_DERIVED = {
    "fit": ("evaluation_gate.json", "protocol.json", "trials.json", "parameters.json", "fit.json"),
    "holdout": ("heldout.json",),
}


@contextmanager
def managed_output(dataset: Path, output: Path, kind: str, restricted: bool) -> Iterator[None]:
    """Keep restricted derivatives under an owned, revocable directory throughout publication."""
    if not restricted:
        yield
        return
    dataset, output = Path(dataset), Path(output)
    if (
        kind not in _DERIVED
        or output.resolve() != dataset.resolve() / f"private-{kind}"
        or output.is_symlink()
    ):
        raise HBEError("DATA_UNAUTHORIZED", "use the registered private output directory for this release")
    fd = os.open(dataset, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        manifest = read_metadata(dataset)
        receipt = output / ".managed.json"
        identity = {"dataset": manifest["manifest_checksum"], "kind": kind}
        if not output.exists():
            output.mkdir(mode=0o700)
            _mark(receipt, identity)
        else:
            if receipt.is_symlink() or not receipt.is_file() or json.loads(receipt.read_bytes()) != identity:
                raise HBEError("IDENTITY_MISMATCH", "private output has no matching ownership receipt")
            # Only this writer can retry its registered partial files. Preserve complete publications.
            _derived_inventory(dataset, manifest)
            final = output / ("fit.json" if kind == "fit" else "heldout.json")
            if final.exists() and json.loads(final.read_bytes()).get("valid") is not False:
                raise HBEError("DATA_INVALID", "private study already completed")
        yield
    finally:
        os.close(fd)


def _derived_names(kind: str) -> set[str]:
    return {
        f"private-{kind}/{name}"
        for name in [".managed.json", *_DERIVED[kind], *(f + ".tmp" for f in _DERIVED[kind])]
    }


def _derived_inventory(directory: Path, manifest: dict) -> dict[str, str]:
    files = {}
    for kind in _DERIVED:
        subdir = directory / f"private-{kind}"
        if subdir.is_symlink():
            raise HBEError("DATA_INVALID", "invalid private study directory")
        receipt = subdir / ".managed.json"
        if receipt.is_symlink():
            raise HBEError("DATA_INVALID", "invalid managed output receipt")
        if not receipt.is_file():
            continue
        if json.loads(receipt.read_bytes()) != {"dataset": manifest["manifest_checksum"], "kind": kind}:
            raise HBEError("IDENTITY_MISMATCH", "private study receipt differs")
        for name in sorted(_derived_names(kind)):
            child = directory / name
            if child.is_symlink():
                raise HBEError("DATA_INVALID", "invalid private study artifact")
            if child.is_file():
                files[name] = hashlib.sha256(child.read_bytes()).hexdigest()
    return files


def withdraw(directory: Path, source_checksum: str) -> dict:
    """The tombstone denies readers first and makes interrupted erasure retryable."""
    if directory.is_symlink():
        raise HBEError("DATA_INVALID", "withdrawal requires the local prepared directory")
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        path = directory / "withdrawn.json"
        if path.is_symlink():
            raise HBEError("DATA_INVALID", "invalid withdrawal receipt")
        if path.exists():
            marker = json.loads(path.read_bytes())
        else:
            manifest = read_metadata(directory)
            if manifest["source_checksum"] != source_checksum:
                raise HBEError("IDENTITY_MISMATCH", "withdrawal source checksum differs")
            files = {
                "registry.json": manifest["registry_checksum"],
                "quarantine.json": manifest["quarantine_sha256"],
                "manifest.json": hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest(),
            }
            for part in SPLITS:
                files[part + ".json"] = manifest["splits"][part]["sha256"]
                files[part + ".groups.json"] = manifest["splits"][part]["group_sha256"]
            files.update(_derived_inventory(directory, manifest))
            marker = {
                "scope": "local_prepared_bundle",
                "status": "withdrawing",
                "source_checksum": source_checksum,
                "manifest_checksum": manifest["manifest_checksum"],
                "files": files,
                "replay_available": False,
            }
            _mark(path, marker)
        if (
            not isinstance(marker, dict)
            or marker.get("scope") != "local_prepared_bundle"
            or marker.get("source_checksum") != source_checksum
        ):
            raise HBEError("IDENTITY_MISMATCH", "withdrawal receipt differs")
        if marker.get("status") == "withdrawn":
            return marker
        names = {
            "manifest.json",
            "registry.json",
            "quarantine.json",
            *(p + suffix for p in SPLITS for suffix in (".json", ".groups.json")),
        }
        if (
            marker.get("status") != "withdrawing"
            or not isinstance(marker.get("files"), dict)
            or not names <= set(marker["files"]) <= names | _derived_names("fit") | _derived_names("holdout")
        ):
            raise HBEError("DATA_INVALID", "invalid withdrawal inventory")
        for name, checksum in marker["files"].items():
            child = directory / name
            if child.is_symlink() or child.parent.is_symlink():
                raise HBEError("DATA_INVALID", "registered material replaced by symlink")
            if child.exists():
                if hashlib.sha256(child.read_bytes()).hexdigest() != checksum:
                    raise HBEError("IDENTITY_MISMATCH", "registered file changed after preparation")
                child.unlink()
        for kind in _DERIVED:
            subdir = directory / f"private-{kind}"
            if (
                f"private-{kind}/.managed.json" in marker["files"]
                and subdir.is_dir()
                and not any(subdir.iterdir())
            ):
                subdir.rmdir()
        marker["status"] = "withdrawn"
        _mark(path, marker)
        return marker
    finally:
        os.close(fd)
