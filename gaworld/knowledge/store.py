"""Store each source once per population. A grant names one existing resident."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

MAX_TEXT = 80_000
MAX_ITEMS = 100


def database(config: dict) -> Path:
    return Path(config.get("memory_dir") or "output/memory") / "knowledge.sqlite"


def material(title, source, text):
    fields = (title, source, text)
    if not all(isinstance(v, str) and v.strip() for v in fields):
        raise ValueError("资料需要标题、来源和可读取的正文")
    title, source, text = (v.strip() for v in fields)
    if len(title) > 500 or len(source) > 2048 or len(text) > MAX_TEXT:
        raise ValueError(f"标题最多 500 字，来源最多 2048 字，正文最多 {MAX_TEXT} 字，请节选后再发送")
    return {"title": title, "source": source, "text": text}


def tokens(text):
    words = []
    spaced = re.sub(r"([\u3400-\u9fff]+)", r" \1 ", text.casefold())
    for word in re.findall(r"[^\W_]+", spaced):
        if "\u3400" <= word[0] <= "\u9fff" and len(word) > 1:
            words.extend(word[i : i + 2] for i in range(len(word) - 1))
        else:
            words.append(word)
    return list(dict.fromkeys(words))


def deliver(
    path: Path,
    materials: list[dict],
    residents: Iterable[int],
    *,
    receipt: tuple[Path, int, str] | None = None,
) -> int:
    """All grants for one population commit together. Return newly reached people."""
    ids = sorted(set(residents))
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        if receipt:
            db.execute("ATTACH DATABASE ? AS journal", (str(receipt[0]),))
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, title TEXT, origin TEXT)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS grants (resident INTEGER, source TEXT, PRIMARY KEY(resident, source))"
        )
        db.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(source UNINDEXED, body UNINDEXED, terms)"
        )
        db.execute("CREATE INDEX IF NOT EXISTS grants_by_source ON grants(source, resident)")
        if receipt:
            # Pre-history grants have no timestamp. Freeze their boundary before the first audited write.
            db.execute(
                "CREATE TABLE IF NOT EXISTS legacy_boundary (id INTEGER PRIMARY KEY, last_grant INTEGER)"
            )
            db.execute("INSERT OR IGNORE INTO legacy_boundary SELECT 1, COALESCE(MAX(rowid),0) FROM grants")
        reached = set()
        for item in materials:
            title, origin, text = (item[k] for k in ("title", "source", "text"))
            key = hashlib.sha256(json.dumps([title, origin, text], ensure_ascii=False).encode()).hexdigest()
            inserted = db.execute("INSERT OR IGNORE INTO sources VALUES(?,?,?)", (key, title, origin))
            if inserted.rowcount:
                for para in text.splitlines():
                    para = para.strip()
                    for i in range(0, len(para), 320):
                        body = para[i : i + 320]
                        db.execute(
                            "INSERT INTO passages VALUES(?,?,?)",
                            (key, body, " ".join(tokens(title + " " + body))),
                        )
            existing = {row[0] for row in db.execute("SELECT resident FROM grants WHERE source=?", (key,))}
            new = [n for n in ids if n not in existing]
            db.executemany("INSERT INTO grants VALUES(?,?)", ((n, key) for n in new))
            reached.update(new)
        if receipt:
            # Commit the grants and the successful receipt in one SQLite transaction.
            updated = db.execute(
                "UPDATE journal.targets SET status='delivered', added=? WHERE batch=? AND scope=?",
                (len(reached), receipt[1], receipt[2]),
            )
            if updated.rowcount != 1:
                raise sqlite3.IntegrityError("Missing knowledge delivery receipt")
    return len(reached)


def legacy_sources(path: Path):
    """Facts retained by databases that predate batch receipts."""
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "grants" not in tables:
            return []
        boundary = (
            db.execute("SELECT last_grant FROM legacy_boundary WHERE id=1").fetchone()
            if "legacy_boundary" in tables
            else None
        )
        rows = db.execute(
            """SELECT s.title,s.origin,COUNT(*),json_group_array(g.resident) FROM grants g JOIN sources s ON s.id=g.source
               WHERE (? IS NULL OR g.rowid<=?) GROUP BY s.id ORDER BY s.title,s.id""",
            (boundary or (None,)) * 2,
        )
        return [
            {"title": title, "source": source, "count": count, "ids": sorted(json.loads(ids))}
            for title, source, count, ids in rows
        ]


def recall(path: Path, resident: int, query: str) -> str:
    """Return one sourced passage, preferring topic overlap to the latest delivery."""
    if not path.is_file():
        return ""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        # A first delivery may have created the file and still own the first transaction.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='grants'").fetchone():
            return ""
        select = """SELECT s.title, s.origin, p.body FROM grants g
                    JOIN sources s ON s.id=g.source JOIN passages p ON p.source=s.id
                    WHERE g.resident=?"""
        terms = tokens(query)[:64]
        row = None
        if terms:
            match = " OR ".join(f'"{word}"' for word in terms)
            row = db.execute(
                select + " AND passages MATCH ? ORDER BY rank, p.rowid LIMIT 1", (resident, match)
            ).fetchone()
        if not row:
            row = db.execute(select + " ORDER BY g.rowid DESC, p.rowid LIMIT 1", (resident,)).fetchone()
    if row:
        title, origin, body = row
        return f"知识通道《{title}》（来源：{origin}）\n{body}"
    return ""
