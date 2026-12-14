"""Atomic entity/queue/event commits. JSON exports are never the authority."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any

from .contracts import HBEError, canonical, digest, integer, validate_entity_fields
from .envelope import EVENT_SCHEMA_VERSION, event_metadata, validate_envelope
from .schemas import validate_references


def fsync_directory(directory: Path) -> None:
    if os.name == "posix":
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def atomic_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(canonical(value) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    fsync_directory(path.parent)


@lru_cache(maxsize=8192)
def _leaf(key: str, value_hash: str) -> int:
    return int(digest([key, value_hash]), 16)


def _root(hashes: dict[str, str]) -> str:
    value = 0
    for key, value_hash in hashes.items():
        value ^= _leaf(key, value_hash)
    return f"{value:064x}"


class Store:
    """Single-writer durable state; all reads are detached values."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._route_revision = 0
        self._read_snapshot = False
        if not self.path.is_file():
            raise HBEError("DATA_INVALID", f"missing store: {self.path}")
        self.db = sqlite3.connect(str(self.path), isolation_level=None, timeout=5)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA mmap_size=134217728")
        self.db.execute("PRAGMA cache_size=-32768")
        self.db.execute("PRAGMA wal_autocheckpoint=4096")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version != 3:
            self.close()
            raise HBEError("SCHEMA_UNSUPPORTED", f"store version {version}")

        self.run_id = self.db.execute("SELECT run_id FROM run_identity WHERE id=1").fetchone()[0]

    @classmethod
    def create(
        cls,
        path: str | Path,
        initial: dict[str, dict],
        *,
        run_id: str | None = None,
        dashboard_indexes: bool = False,
    ) -> Store:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation: never overwrite an existing run.
        with path.open("xb"):
            pass
        db = sqlite3.connect(str(path))
        db.executescript("""
            PRAGMA user_version=3;
            CREATE TABLE run_identity (id INTEGER PRIMARY KEY CHECK(id=1), run_id TEXT NOT NULL);
            CREATE TABLE entities (id TEXT PRIMARY KEY, value TEXT NOT NULL, hash TEXT NOT NULL);
            CREATE TABLE state_root (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL);
            INSERT INTO state_root VALUES(1, '0000000000000000000000000000000000000000000000000000000000000000');
            CREATE INDEX queue_order ON entities (
                json_extract(value,'$.time_s'), json_extract(value,'$.microstep'),
                json_extract(value,'$.phase'), json_extract(value,'$.sequence'), id
            ) WHERE substr(id,1,6)='queue:';
            CREATE INDEX queue_arbitration ON entities (
                json_extract(value,'$.time_s'), json_extract(value,'$.microstep'),
                json_extract(value,'$.urgency'), json_extract(value,'$.waiting_since_s'),
                json_extract(value,'$.sequence'), json_extract(value,'$.intent.agent_id'), id
            ) WHERE substr(id,1,6)='queue:' AND json_extract(value,'$.phase')=3;
            CREATE TABLE commits (idx INTEGER PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL,
                                  request_hash TEXT NOT NULL, event TEXT NOT NULL);
        """)
        if dashboard_indexes:
            db.executescript("""
            CREATE INDEX hbe_view_episodes ON entities (
                json_extract(value,'$.agent_id'),json_extract(value,'$.start_s'),id
            ) WHERE id GLOB 'episode:*' AND json_extract(value,'$.primary')=1;
            CREATE INDEX hbe_view_decisions ON commits (
                coalesce(json_extract(event,'$.payload.intent.agent_id'),json_extract(event,'$.payload.agent_id')),idx
            ) WHERE idempotency_key GLOB 'propose:*' OR idempotency_key GLOB 'start:*' OR idempotency_key GLOB 'reject:*';
            """)
        db.execute("INSERT INTO run_identity VALUES(1,?)", (run_id or digest(initial),))
        db.commit()
        db.close()
        store = cls(path)
        try:
            store.commit("initialize", "Initialized", 0, initial)
        except BaseException:
            store.close()
            raise
        return store

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def read_snapshot(self) -> Iterator[None]:
        """Share a coherent WAL read snapshot until the step's first durable write."""
        if self.db.in_transaction:
            yield
            return
        self.db.execute("BEGIN")
        self._read_snapshot = True
        try:
            yield
        finally:
            if self._read_snapshot:
                self.db.execute("ROLLBACK")
                self._read_snapshot = False

    def get(self, key: str) -> dict:
        row = self.db.execute("SELECT value FROM entities WHERE id=?", (key,)).fetchone()
        if row is None:
            raise HBEError("REFERENCE_MISSING", key)
        return json.loads(row[0])

    def contains(self, key: str) -> bool:
        return self.db.execute("SELECT 1 FROM entities WHERE id=?", (key,)).fetchone() is not None

    def snapshot(self, prefix: str = "") -> dict[str, dict]:
        return {
            key: json.loads(value)
            for key, value in self.db.execute(
                "SELECT id,value FROM entities WHERE id>=? AND id<? ORDER BY id", (prefix, prefix + "\uffff")
            )
        }

    def route_revision(self) -> tuple[int, int]:
        """Own committed edge writes plus commits by any other connection.

        The database remains authoritative. This token only invalidates an
        executor's immutable public-route projection; rollbacks do not advance it.
        """
        external_version = self.db.execute("PRAGMA data_version").fetchone()[0]
        return self._route_revision, external_version

    def entity_revisions(self, keys: Iterable[str]) -> dict[str, tuple[str, int]]:
        """Read entity hashes and versions in batches within the caller's transaction."""
        entity_ids = list(keys)
        prior_entities: dict[str, tuple[str, int]] = {}
        for offset in range(0, len(entity_ids), 500):
            batch = entity_ids[offset : offset + 500]
            placeholders = ",".join("?" for _ in batch)
            prior_entities.update(
                (entity, (value_hash, version))
                for entity, value_hash, version in self.db.execute(
                    f"SELECT id,hash,json_extract(value,'$.version') FROM entities WHERE id IN ({placeholders})",
                    batch,
                )
            )
        return prior_entities

    def receipt(self, key: str) -> dict | None:
        row = self.db.execute("SELECT event FROM commits WHERE idempotency_key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def commit(
        self,
        key: str,
        event_type: str,
        time_s: int,
        changes: Mapping[str, dict | None],
        *,
        expected: dict[str, int] | None = None,
        payload: dict | None = None,
        fault: Callable[[str], None] = lambda _: None,
    ) -> dict:
        integer(time_s, "sim_time_s")
        expected = expected or {}
        request_hash = digest([event_type, time_s, changes, expected, payload])
        if self._read_snapshot:
            # An external writer may have committed during our reads. Release
            # the snapshot and check every expected version under the writer lock.
            self.db.execute("ROLLBACK")
            self._read_snapshot = False
        self.db.execute("BEGIN IMMEDIATE")
        try:
            prior = self.db.execute(
                "SELECT request_hash,event FROM commits WHERE idempotency_key=?", (key,)
            ).fetchone()
            if prior:
                if prior[0] != request_hash:
                    raise HBEError("IDEMPOTENCY_CONFLICT", key)
                self.db.execute("ROLLBACK")
                return json.loads(prior[1])
            # Read the versions and hashes once under the writer lock, including
            # read-only preconditions. Chunking also supports large initial fixtures.
            prior_entities = self.entity_revisions(changes.keys() | expected.keys())
            for entity, version in expected.items():
                if prior_entities.get(entity, (None, 0))[1] != version:
                    raise HBEError("STALE_OBSERVATION", entity)
            before = self.db.execute("SELECT value FROM state_root WHERE id=1").fetchone()[0]
            root = int(before, 16)
            deltas = []
            for entity, proposed in sorted(changes.items()):
                row = prior_entities.get(entity)
                old_hash = row[0] if row else None
                if old_hash is not None:
                    root ^= _leaf(entity, old_hash)
                new_hash = None
                if proposed is None:
                    if old_hash is None:
                        raise HBEError("REFERENCE_MISSING", entity)
                    self.db.execute("DELETE FROM entities WHERE id=?", (entity,))
                    value = None
                else:
                    value = json.loads(canonical(proposed))
                    validate_entity_fields(entity, value)
                    value["schema_version"] = 1
                    value["version"] = row[1] + 1 if row else 1
                    encoded = canonical(value)
                    new_hash = hashlib.sha256(encoded.encode()).hexdigest()
                    root ^= _leaf(entity, new_hash)
                    self.db.execute(
                        "INSERT INTO entities VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET "
                        "value=excluded.value, hash=excluded.hash",
                        (entity, encoded, new_hash),
                    )
                deltas.append(
                    {"entity_id": entity, "before_hash": old_hash, "after_hash": new_hash, "value": value}
                )

            def exists(target: str) -> bool:
                if target in changes:
                    return changes[target] is not None
                return self.contains(target)

            validate_references(changes, exists, lambda: self.snapshot().items(), self.get)
            previous = self.db.execute(
                "SELECT idx,json_extract(event,'$.event_hash') FROM commits ORDER BY idx DESC LIMIT 1"
            ).fetchone()
            index, previous_hash = (previous[0] + 1, previous[1]) if previous else (1, None)
            event = {
                "schema_version": EVENT_SCHEMA_VERSION,
                **event_metadata(self.run_id, index, expected, payload or {}, dict(changes)),
                "previous_event_hash": previous_hash,
                "request_hash": request_hash,
                "transaction_id": f"tx-{index}",
                "commit_index": index,
                "event_id": f"e-{index}",
                "event_type": event_type,
                "sim_time_s": time_s,
                "idempotency_key": key,
                "payload": payload or {},
                "state_deltas": deltas,
                "before_state_hash": before,
                "after_state_hash": f"{root:064x}",
            }
            validate_envelope(event)
            event["event_hash"] = digest(event)
            self.db.execute("UPDATE state_root SET value=? WHERE id=1", (event["after_state_hash"],))
            self.db.execute(
                "INSERT INTO commits VALUES(?,?,?,?)", (index, key, request_hash, canonical(event))
            )
            fault("before_commit")
            self.db.execute("COMMIT")
            if any(entity.startswith("edge:") for entity in changes):
                self._route_revision += 1
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise
        fault("after_commit")
        return event

    def next_start(self, time_s: int, microstep: int) -> tuple[str, dict] | None:
        row = self.db.execute(
            """SELECT id,value FROM entities WHERE substr(id,1,6)='queue:'
               AND json_extract(value,'$.time_s')=? AND json_extract(value,'$.microstep')=?
               AND json_extract(value,'$.phase')=3
               ORDER BY json_extract(value,'$.urgency'), json_extract(value,'$.waiting_since_s'),
                        json_extract(value,'$.sequence'), json_extract(value,'$.intent.agent_id'), id
               LIMIT 1""",
            (time_s, microstep),
        ).fetchone()
        return (row[0], json.loads(row[1])) if row else None

    def next_event(self) -> tuple[str, dict] | None:
        row = self.db.execute("""SELECT id,value FROM entities WHERE substr(id,1,6)='queue:'
            ORDER BY json_extract(value,'$.time_s'),json_extract(value,'$.microstep'),
            json_extract(value,'$.phase'),json_extract(value,'$.sequence'),id LIMIT 1""").fetchone()
        return (row[0], json.loads(row[1])) if row else None

    def terminal_event(self, horizon: int) -> tuple[str, dict] | None:
        row = self.db.execute(
            """SELECT id,value FROM entities WHERE substr(id,1,6)='queue:'
            AND json_extract(value,'$.time_s')=? AND json_extract(value,'$.phase') IN (0,4)
            ORDER BY json_extract(value,'$.microstep'),json_extract(value,'$.phase'),
                     json_extract(value,'$.sequence'),id LIMIT 1""",
            (horizon,),
        ).fetchone()
        return (row[0], json.loads(row[1])) if row else None

    def events(self) -> Iterable[dict]:
        for _, event in self.event_records():
            yield event

    def event_records(self) -> Iterable[tuple[str, dict]]:
        """Yield the stored canonical document alongside its checked envelope."""
        for index, key, request_hash, row in self.db.execute(
            "SELECT idx,idempotency_key,request_hash,event FROM commits ORDER BY idx"
        ):
            event = json.loads(row)
            if (event.get("commit_index"), event.get("idempotency_key"), event.get("request_hash")) != (
                index,
                key,
                request_hash,
            ):
                raise HBEError("CORRUPT_LOG", f"commit index/receipt metadata {index}")
            if event.get("run_id") != self.run_id:
                raise HBEError("IDENTITY_MISMATCH", "event belongs to another run")
            yield row, event

    def commit_index(self) -> int:
        """Read the durable cursor without decoding a complete business event."""
        return self.db.execute("SELECT COALESCE(MAX(idx),0) FROM commits").fetchone()[0]

    def head(self) -> dict:
        row = self.db.execute("SELECT event FROM commits ORDER BY idx DESC LIMIT 1").fetchone()
        if row is None:
            raise HBEError("CORRUPT_LOG", "empty commit log")
        return json.loads(row[0])

    def verify(self) -> None:
        state = self.snapshot()
        hashes = dict(self.db.execute("SELECT id,hash FROM entities"))
        if any(digest(value) != hashes.get(key) for key, value in state.items()):
            raise HBEError("CORRUPT_LOG", "stored entity hash differs")
        stored_root = self.db.execute("SELECT value FROM state_root WHERE id=1").fetchone()
        if stored_root is None or stored_root[0] != _root(hashes):
            raise HBEError("CORRUPT_LOG", "stored state root differs")
        if replay(self.events()) != state:
            raise HBEError("CORRUPT_LOG", "state does not match committed events")

    def _clone_checkpoint(self, temporary: Path) -> bool:
        """Clone a fully checkpointed database while holding SQLite's writer lock."""
        if sys.platform != "darwin":
            return False
        import ctypes

        clonefile = getattr(ctypes.CDLL(None), "clonefile", None)
        if clonefile is None:
            return False
        revision = self.db.execute("PRAGMA data_version").fetchone()
        busy, frames, written = self.db.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        if busy or frames != written:
            return False
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if revision != self.db.execute("PRAGMA data_version").fetchone():
                return False
            # clonefile creates the destination exclusively and shares clean
            # blocks until either file changes. SQLite backup is the fallback.
            return clonefile(os.fsencode(self.path), os.fsencode(temporary), 0) == 0
        finally:
            self.db.execute("ROLLBACK")

    def checkpoint(
        self,
        destination: str | Path,
        *,
        fault: Callable[[str], None] = lambda _: None,
    ) -> None:
        destination = Path(destination)
        if destination.exists():
            raise HBEError("CONFIG_INVALID", "checkpoint already exists")
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        if not self._clone_checkpoint(temporary):
            with temporary.open("xb"):
                pass
            target = sqlite3.connect(str(temporary))
            try:
                self.db.backup(target)
            finally:
                target.close()
        with temporary.open("rb") as handle:
            os.fsync(handle.fileno())
        fault("before_checkpoint_replace")
        os.replace(temporary, destination)
        fsync_directory(destination.parent)
        fault("after_checkpoint_replace")


def replay(events: Iterable[dict]) -> dict[str, dict]:
    state: dict[str, dict] = {}
    hashes: dict[str, str] = {}
    root = 0
    previous_hash = None
    run_id = None
    for index, event in enumerate(events, 1):
        if event.get("schema_version") != EVENT_SCHEMA_VERSION or event.get("commit_index") != index:
            raise HBEError("CORRUPT_LOG", f"commit {index}")
        validate_envelope(event)
        if run_id is not None and event["run_id"] != run_id:
            raise HBEError("CORRUPT_LOG", "mixed run identities")
        run_id = event["run_id"]
        event_hash = digest({key: value for key, value in event.items() if key != "event_hash"})
        if event.get("event_hash") != event_hash or event.get("previous_event_hash") != previous_hash:
            raise HBEError("CORRUPT_LOG", f"event checksum {index}")
        previous_hash = event_hash
        if event["before_state_hash"] != f"{root:064x}":
            raise HBEError("CORRUPT_LOG", f"before commit {index}")
        for delta in event["state_deltas"]:
            key, value = delta["entity_id"], delta["value"]
            if hashes.get(key) != delta["before_hash"]:
                raise HBEError("CORRUPT_LOG", key)
            if key in hashes:
                root ^= _leaf(key, hashes[key])
            if value is None:
                state.pop(key, None)
                hashes.pop(key, None)
            else:
                validate_entity_fields(key, value)
                if digest(value) != delta["after_hash"]:
                    raise HBEError("CORRUPT_LOG", key)
                state[key] = value
                hashes[key] = delta["after_hash"]
                root ^= _leaf(key, hashes[key])
        validate_references(
            {delta["entity_id"]: delta["value"] for delta in event["state_deltas"]},
            state.__contains__,
            lambda: state.items(),
            state.__getitem__,
        )
        if event["after_state_hash"] != f"{root:064x}":
            raise HBEError("CORRUPT_LOG", f"after commit {index}")
    return state
