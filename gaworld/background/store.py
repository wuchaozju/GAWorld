"""One atomic, world-local checkpoint for columns, daily accounts and interview writebacks."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any, BinaryIO

import numpy as np

from gaworld.kernel.filelock import file_lock

from .population import Population, Scenario


def read_checkpoint(source: Path | BinaryIO) -> Population:
    with np.load(source, allow_pickle=False) as data:
        meta = json.loads(data["metadata"].item())
        if meta["version"] != 1:
            raise ValueError("unsupported background population checkpoint version")
        columns = {name: data[name] for name in data.files if name != "metadata"}
    return Population(
        Scenario(**meta["scenario"]), columns, meta["days"], meta["interviews"], meta.get("followups", {})
    )


def write_checkpoint(output: BinaryIO, pop: Population) -> None:
    metadata = json.dumps(
        {
            "version": 1,
            "scenario": asdict(pop.scenario),
            "days": pop.days,
            "interviews": pop.interviews,
            "followups": pop.followups,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    arrays: dict[str, Any] = {**pop.columns, "metadata": np.array(metadata.encode())}
    np.savez(output, **arrays)


class World:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.path = self.directory / "population.npz"
        self.lock = str(self.directory / "population.lock")

    def _load(self) -> Population:
        return read_checkpoint(self.path)

    def _save(self, pop: Population) -> None:
        fd, name = tempfile.mkstemp(dir=self.directory)
        path = Path(name)
        try:
            with os.fdopen(fd, "wb") as output:
                write_checkpoint(output, pop)
                output.flush()
                os.fsync(output.fileno())
            os.replace(path, self.path)
        finally:
            path.unlink(missing_ok=True)

    @contextmanager
    def read(self) -> Iterator[Population]:
        with file_lock(self.lock):
            yield self._load()

    @contextmanager
    def edit(self) -> Iterator[Population]:
        with self.read() as pop:
            yield pop
            self._save(pop)

    def advance(self, day: int, scenario: Scenario | None = None) -> dict:
        """Commit through an absolute day. A retried or overlapping period settles only missing days."""
        if day < 0:
            raise ValueError("day must be nonnegative")
        with file_lock(self.lock):
            existed = self.path.exists()
            if existed:
                pop = self._load()
                if scenario is not None and pop.scenario != scenario:
                    raise ValueError("scenario differs from stored world")
            else:
                if scenario is None:
                    raise FileNotFoundError(self.path)
                pop = Population.create(scenario)
            if not existed or pop.day < day:
                while pop.day < day:
                    pop.step()
                self._save(pop)
            return pop.days[day - 1] if day else {}

    def first_affected(self) -> int:
        with self.read() as pop:
            indices = np.flatnonzero(pop.columns["affected"])
            if not len(indices):
                raise ValueError("no affected resident on record")
            return int(indices[0]) + 1

    def resident(self, number: int) -> dict:
        with self.read() as pop:
            return pop.resident(number)

    def history(self, number: int) -> list[dict]:
        with self.read() as pop:
            resident_id = pop.resident(number)["id"]
            return [row for row in pop.interviews if row["foreground"]["id"] == resident_id]
