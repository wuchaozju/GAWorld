"""Per-attempt proposal inbox. Only the HBE executor commits world state."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from .contracts import HBEError, canonical, digest
from .fixture import rng
from .parameters import ROUTINE, sample_duration

VERSION = "hbe-mobile-routine-v1"
BATCH = 16
DB_NAME = "mobile.sqlite"


def bundle_digest():
    bundle = Path(__file__).resolve().parents[2] / "site/mobile/compute-worker.js"
    return hashlib.sha256(bundle.read_bytes()).hexdigest() if bundle.is_file() else None


def project(obs, seed, when):
    """Whitelist the inputs read by routine.propose; preserve its keyed RNG streams."""
    agent = obs["self"]
    aid = obs["agent_id"]
    return {
        "version": VERSION,
        "now": when,
        "agent": {
            key: agent[key] for key in ("home_id", "location_id", "wake_s", "occupation", "care_obligation")
        },
        "workdays": list(agent.get("work_weekdays", ROUTINE["work_weekdays"])),
        "rules": ROUTINE,
        "flex": rng(seed, aid, "activity", when).choice(ROUTINE["flexible_activities"]),
        "flex_seconds": sample_duration(seed, aid, when)[0],
        "routes": [
            {
                "id": key[5:],
                **{k: edge[k] for k in ("to_id", "open", "fare_minor", "duration_s", "version")},
                "score": obs.get("learned_scores", {}).get("route:" + key[5:], 0),
            }
            for key, edge in obs["routes"].items()
            if edge["from_id"] == agent["location_id"] and edge["to_id"] in {agent["home_id"], "work"}
        ],
    }


def _hash(token):
    if not isinstance(token, str) or len(token) > 128:
        raise HBEError("FORBIDDEN", "invalid device credential")
    return hashlib.sha256(token.encode()).hexdigest()


class Desk:
    """Short SQLite transactions serialize leases, revocation and result selection."""

    def __init__(self, path, *, timeout=2.0):
        self.db = sqlite3.connect(
            (Path(path) / DB_NAME).resolve().as_uri() + "?mode=rw",
            uri=True,
            isolation_level=None,
            timeout=timeout,
        )
        self.db.row_factory = sqlite3.Row
        self.mode = self.db.execute("SELECT mode FROM settings").fetchone()[0]

    @classmethod
    def create(cls, directory, mode):
        if mode not in ("shadow", "trusted"):
            raise HBEError("CONFIG_INVALID", "unknown mobile computation mode")
        path = Path(directory) / DB_NAME
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE settings(mode TEXT NOT NULL);
                CREATE TABLE devices(id TEXT PRIMARY KEY, secret TEXT UNIQUE, agents TEXT NOT NULL, expires REAL NOT NULL, invite TEXT UNIQUE, invite_until REAL, redemption TEXT UNIQUE);
                CREATE TABLE tasks(id TEXT PRIMARY KEY, agent TEXT NOT NULL, revision TEXT NOT NULL, packet TEXT,
                    state TEXT NOT NULL, device TEXT, lease INTEGER NOT NULL DEFAULT 0, until REAL, result TEXT,
                    receipt TEXT, verdict TEXT);
                CREATE INDEX task_queue ON tasks(state,agent);
                CREATE INDEX task_stats ON tasks(device,state);
            """)
            db.execute("INSERT INTO settings VALUES (?)", (mode,))
        return cls(directory)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()

    @contextmanager
    def write(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def grant(self, agents):
        token, device = secrets.token_urlsafe(32), secrets.token_hex(8)
        self.db.execute(
            "INSERT INTO devices(id,secret,agents,expires) VALUES (?,?,?,?)",
            (device, _hash(token), canonical(agents), time.time() + 4 * 3600),
        )
        return {"token": token, "device": device}

    def invite(self, agents):
        code, device = secrets.token_urlsafe(16), secrets.token_hex(8)
        self.db.execute(
            "INSERT INTO devices(id,agents,expires,invite,invite_until) VALUES (?,?,0,?,?)",
            (device, canonical(agents), _hash(code), time.time() + 600),
        )
        return {"device": device, "code": code}

    def exchange(self, code, retry_key=None):
        redemption = None
        if retry_key is not None:
            if not isinstance(retry_key, str) or not re.fullmatch(r"[0-9a-f]{64}", retry_key):
                raise HBEError("CONFIG_INVALID", "invalid device retry key")
            redemption = digest(["exchange", _hash(code), retry_key])
        token = digest(["device", redemption, retry_key]) if redemption else secrets.token_urlsafe(32)
        with self.write():
            if redemption:
                used = self.db.execute(
                    "SELECT id FROM devices WHERE redemption=? AND expires>?", (redemption, time.time())
                ).fetchone()
                if used:
                    return {"device": used["id"], "token": token}
            row = self.db.execute(
                "SELECT id FROM devices WHERE invite=? AND invite_until>?", (_hash(code), time.time())
            ).fetchone()
            if not row:
                raise HBEError("FORBIDDEN", "device invitation expired or used")
            self.db.execute(
                "UPDATE devices SET secret=?,expires=?,invite=NULL,invite_until=NULL,redemption=? WHERE id=?",
                (_hash(token), time.time() + 4 * 3600, redemption, row["id"]),
            )
            return {"device": row["id"], "token": token}

    def revoke(self, device):
        with self.write():
            self.db.execute(
                "UPDATE devices SET expires=0,invite=NULL,invite_until=NULL WHERE id=?", (device,)
            )
            self.db.execute(
                """UPDATE tasks SET state='ready',device=NULL,result=NULL,lease=lease+1
                WHERE device=? AND state IN ('leased','received')""",
                (device,),
            )

    def device(self, token):
        row = self.db.execute(
            "SELECT * FROM devices WHERE secret=? AND expires>?", (_hash(token), time.time())
        ).fetchone()
        if row is None:
            raise HBEError("FORBIDDEN", "device authorization expired or revoked")
        return row

    def publish(self, items):
        rows = [(key, aid, digest(packet), canonical(packet)) for aid, key, packet in items]
        with self.write():
            self.db.executemany(
                """INSERT INTO tasks(id,agent,revision,packet,state) VALUES (?,?,?,?,'ready')
                ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,packet=excluded.packet,
                state='ready',device=NULL,lease=lease+1,result=NULL
                WHERE tasks.revision!=excluded.revision AND tasks.state IN ('ready','leased','received')""",
                rows,
            )

    def claim(self, token):
        with self.write():
            device = self.device(token)
            now = time.time()
            rows = self.db.execute(
                """SELECT * FROM tasks WHERE agent IN (SELECT value FROM json_each(?))
                AND (state='ready' OR (state='leased' AND until<=?))
                ORDER BY rowid LIMIT ?""",
                (device["agents"], now, BATCH),
            ).fetchall()
            until = now + 8
            self.db.executemany(
                "UPDATE tasks SET state='leased',device=?,until=?,lease=lease+1 WHERE id=?",
                [(device["id"], until, row["id"]) for row in rows],
            )
            return [
                {
                    "id": row["id"],
                    "revision": row["revision"],
                    "lease": row["lease"] + 1,
                    "until": until,
                    "packet": json.loads(row["packet"]),
                }
                for row in rows
            ]

    def submit(self, token, answers):
        if not isinstance(answers, list) or len(answers) > BATCH:
            raise HBEError("CONFIG_INVALID", "invalid result batch")
        statuses = []
        with self.write():
            device = self.device(token)
            for answer in answers:
                if (
                    not isinstance(answer, dict)
                    or not isinstance(answer.get("id"), str)
                    or not isinstance(answer.get("result"), dict)
                ):
                    raise HBEError("CONFIG_INVALID", "invalid task result")
                result = canonical(answer["result"])
                if len(result) > 1024:
                    raise HBEError("CONFIG_INVALID", "task result too large")
                row = self.db.execute(
                    "SELECT * FROM tasks WHERE id=? AND device=?", (answer["id"], device["id"])
                ).fetchone()
                if row is None or (row["lease"], row["revision"]) != (
                    answer.get("lease"),
                    answer.get("revision"),
                ):
                    statuses.append("expired")
                elif row["state"] == "leased" and row["until"] > time.time():
                    self.db.execute(
                        "UPDATE tasks SET state='received',result=? WHERE id=?", (result, row["id"])
                    )
                    statuses.append("received")
                elif row["result"] and row["result"] != result:
                    statuses.append("conflict")
                else:
                    statuses.append("expired" if row["state"] == "leased" else row["state"])
        return statuses

    def take(self, key, revision):
        with self.write():
            row = self.db.execute(
                """SELECT result FROM tasks JOIN devices ON devices.id=tasks.device
                WHERE tasks.id=? AND revision=? AND state='received' AND expires>?""",
                (key, revision, time.time()),
            ).fetchone()
            if row is None:
                return None
            self.db.execute("UPDATE tasks SET state='selected' WHERE id=?", (key,))
            return json.loads(row["result"])

    def settle(self, key, state):
        self.db.execute("UPDATE tasks SET state=?,packet=NULL WHERE id=?", (state, key))

    def stage_receipt(self, key, receipt, verdict):
        self.db.execute(
            "UPDATE tasks SET receipt=?,verdict=? WHERE id=? AND state='selected'", (receipt, verdict, key)
        )

    def release(self, token):
        with self.write():
            device = self.device(token)
            self.db.execute(
                """UPDATE tasks SET state='ready',device=NULL,lease=lease+1
                WHERE device=? AND state='leased'""",
                (device["id"],),
            )

    def stats(self, token):
        device = self.device(token)
        counts = dict(
            self.db.execute("SELECT state,count(*) FROM tasks WHERE device=? GROUP BY state", (device["id"],))
        )
        counts["fallback"] = self.db.execute(
            "SELECT count(*) FROM tasks WHERE state='fallback' AND agent IN (SELECT value FROM json_each(?))",
            (device["agents"],),
        ).fetchone()[0]
        return {"counts": counts, "agents": json.loads(device["agents"]), "mode": self.mode}


def close_attempt(path, desk):
    """Settle pending proposal receipts against the finished attempt's authoritative ledger."""
    state = path / "result/state.sqlite"
    pending = desk.db.execute("SELECT id,receipt,verdict FROM tasks WHERE state='selected'").fetchall()
    if pending and state.is_file():
        with closing(sqlite3.connect(state.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            for row in pending:
                committed = db.execute(
                    "SELECT 1 FROM commits WHERE idempotency_key=?", (row["receipt"],)
                ).fetchone()
                desk.settle(row["id"], row["verdict"] if committed else "expired")
    desk.db.execute("""UPDATE tasks SET state='expired', packet=NULL
        WHERE state IN ('ready','received','leased','selected')""")
