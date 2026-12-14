"""A matched bus experiment. Each transaction publishes both arms and their daily trip log."""

from __future__ import annotations

import json
import sqlite3
import zlib
from contextlib import closing
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import numpy as np

from gaworld.interview.runner import AskFn

from .interview import StaleInterview, paired_answers
from .population import MODES, Population, Scenario
from .readout import district_counts, district_view
from .store import read_checkpoint, write_checkpoint

# A resident lookup reads just one compressed block per day, even in a million-person city.
BLOCK_SIZE = 8192


def _trip(code: int, day: int) -> dict:
    if 1 <= code <= 3:
        return {"day": day, "commute": MODES[code - 1], "status": "attended"}
    if code == 4:
        return {"day": day, "commute": MODES[0], "status": "diverted"}
    return {"day": day, "commute": None, "status": {0: "off", 5: "missed"}[code]}


def _journeys(db: sqlite3.Connection, resident_index: int) -> list[dict]:
    block, index = divmod(resident_index, BLOCK_SIZE)
    rows = []
    for day, blob in db.execute("SELECT day,codes FROM trips WHERE block=? ORDER BY day", (block,)):
        value = zlib.decompress(blob)[index]
        rows.append({"day": day, "normal": _trip(value >> 4, day), "suspended": _trip(value & 15, day)})
    return rows


def _load(db: sqlite3.Connection, arm: str) -> Population:
    (blob,) = db.execute("SELECT snapshot FROM arms WHERE arm=?", (arm,)).fetchone()
    return read_checkpoint(BytesIO(blob))


def _save(db: sqlite3.Connection, arm: str, pop: Population) -> None:
    output = BytesIO()
    write_checkpoint(output, pop)
    db.execute("INSERT OR REPLACE INTO arms VALUES (?, ?)", (arm, output.getvalue()))


class PairedWorld:
    def __init__(self, directory: Path):
        self.path = directory.resolve() / "pair.sqlite"

    def advance(self, day: int, scenario: Scenario | None = None) -> int:
        """Move both arms to an absolute day; exceptions roll back checkpoints and observations together."""
        mode = "rwc" if scenario else "rw"
        with closing(sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True, timeout=120)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if scenario is not None:
                db.execute("CREATE TABLE arms (arm TEXT PRIMARY KEY, snapshot BLOB NOT NULL)")
                db.execute(
                    "CREATE TABLE trips (block INTEGER, day INTEGER, codes BLOB NOT NULL, PRIMARY KEY(block, day)) WITHOUT ROWID"
                )
                suspended = Population.create(scenario)
                normal = Population(
                    replace(scenario, closure_line=0), {k: v.copy() for k, v in suspended.columns.items()}
                )
            else:
                normal = _load(db, "normal")
                suspended = _load(db, "suspended")
                if day <= suspended.day:
                    return suspended.day
            normal_codes = np.empty(suspended.scenario.size, np.uint8)
            suspended_codes = np.empty_like(normal_codes)
            while suspended.day < day:
                normal.step(commute_codes=normal_codes)
                suspended.step(commute_codes=suspended_codes)
                packed = (normal_codes << 4) | suspended_codes
                db.executemany(
                    "INSERT INTO trips VALUES (?, ?, ?)",
                    (
                        (
                            start // BLOCK_SIZE,
                            suspended.day,
                            zlib.compress(packed[start : start + BLOCK_SIZE].tobytes(), 1),
                        )
                        for start in range(0, packed.size, BLOCK_SIZE)
                    ),
                )
            _save(db, "normal", normal)
            _save(db, "suspended", suspended)
            return suspended.day

    def view(self, district: int | None, offset: int, resident: int | None) -> dict:
        with closing(sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True, timeout=120)) as db, db:
            db.execute("BEGIN")
            suspended = _load(db, "suspended")
            result = district_view(suspended, district, offset, resident, include_unaffected=True)
            normal = _load(db, "normal")
            for row, control in zip(result["districts"], district_counts(normal), strict=True):
                row["normal"] = {k: control[k] for k in ("diverted", "missed")}
                row["suspended"] = {k: row[k] for k in row["normal"]}
                row["delta"] = {k: row[k] - control[k] for k in row["normal"]}
            result.update(paired=True, journeys=[])
            if resident is not None:
                result["journeys"] = _journeys(db, suspended.index(resident))
            # Older experiments have no interview table until their first interview.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='interviews'").fetchone():
                result["interviewed"] = [
                    f"bg:{n}"
                    for (n,) in db.execute(
                        "SELECT resident FROM interviews GROUP BY resident ORDER BY max(rowid) DESC"
                    )
                ]
                result["history"] = [
                    json.loads(record)
                    for (record,) in db.execute(
                        "SELECT record FROM interviews WHERE resident=? ORDER BY rowid", (resident,)
                    )
                ]
            return result

    def interview(
        self, number: int, *, ask: AskFn, source: str, question: str, expected_day: int, request_id: str
    ) -> dict:
        identity = {
            "request_id": request_id,
            "resident": number,
            "day": expected_day,
            "question": question,
            "source": source,
        }
        with closing(sqlite3.connect(f"{self.path.as_uri()}?mode=rw", uri=True, timeout=120)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS interviews (request_id TEXT PRIMARY KEY, resident INTEGER NOT NULL, record TEXT NOT NULL)"
            )
            prior = db.execute("SELECT record FROM interviews WHERE request_id=?", (request_id,)).fetchone()
            if prior:
                record = json.loads(prior[0])
                if any(record[key] != value for key, value in identity.items()):
                    raise StaleInterview("请求编号已用于另一轮采访。")
                return record
            suspended = _load(db, "suspended")
            if suspended.day != expected_day:
                raise StaleInterview("场景日期已变化，请刷新后重新采访。")
            scenario = suspended.scenario
            suspended_person = suspended.resident(number, tier="foreground")
            del suspended
            people = {
                "normal": _load(db, "normal").resident(number, tier="foreground"),
                "suspended": suspended_person,
            }
            journeys = _journeys(db, number - 1)
            answers = paired_answers(people, journeys, scenario, question, ask)
            record = {**identity, "answers": answers}
            db.execute(
                "INSERT INTO interviews VALUES (?, ?, ?)",
                (request_id, number, json.dumps(record, ensure_ascii=False)),
            )
            return record
