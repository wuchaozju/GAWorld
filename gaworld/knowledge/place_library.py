"""Scoped reference material used by the city dashboard and resident prompts."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path

from gaworld.knowledge.store import material, tokens


def city_path(directory: Path) -> Path:
    return directory / "place-library.sqlite"


def country_path(root: Path, key: str) -> Path:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return root / "data" / "country-libraries" / (digest + ".sqlite")


def locations(root: Path, bundle, country: dict) -> dict[str, str]:
    return {
        "city_path": str(city_path(bundle.directory if bundle else root / "data").resolve()),
        "country_path": str(country_path(root, country["id"]).resolve()) if country["id"] else "",
    }


@contextmanager
def _reader(path: Path) -> Iterator[sqlite3.Connection | None]:
    if not path.is_file():
        yield None
        return
    if path.suffix == ".json":
        version = path.stat()
        yield _frozen_index(path, version.st_mtime_ns, version.st_size)
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        yield db if db.execute("SELECT 1 FROM sqlite_master WHERE name='documents'").fetchone() else None


def _schema(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, title TEXT, source TEXT, "
        "text TEXT, filename TEXT)"
    )
    db.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(doc UNINDEXED, excerpt UNINDEXED, terms)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS originals (id TEXT PRIMARY KEY, content BLOB NOT NULL)")


def _index(db, key, title, source, text):
    for paragraph in text.splitlines():
        paragraph = paragraph.strip()
        for start in range(0, len(paragraph), 288):
            excerpt = paragraph[start : start + 320]
            db.execute(
                "INSERT INTO passages VALUES(?,?,?)",
                (key, excerpt, " ".join(tokens(" ".join((title, source, excerpt))))),
            )
            if start + 320 >= len(paragraph):
                break


def frozen_data(path: Path) -> bytes:
    """Keep document order so frozen searches break relevance ties the same way as live searches."""
    with _reader(path) as db:
        rows = (
            [dict(row) for row in db.execute("SELECT title,source,text FROM documents ORDER BY rowid")]
            if db
            else []
        )
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()


@lru_cache(maxsize=4)
def _frozen_index(path: Path, modified_ns: int, size: int) -> sqlite3.Connection:
    """A portable experiment or node has an immutable JSON copy of each scope."""
    rows = json.loads(path.read_bytes())
    if not isinstance(rows, list):
        raise ValueError("资料库快照格式无效")
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    try:
        with db:
            _schema(db)
            for i, row in enumerate(rows):
                item = material(row["title"], row["source"], row["text"])
                title, source, text = (item[k] for k in ("title", "source", "text"))
                db.execute("INSERT INTO documents VALUES(?,?,?,?,?)", (str(i), title, source, text, ""))
                _index(db, str(i), title, source, text)
        db.execute("PRAGMA query_only=ON")
    except Exception:
        db.close()
        raise
    return db


def add(path: Path, item: dict, filename: str = "", blob: bytes | None = None) -> str:
    title, source, text = (item[k] for k in ("title", "source", "text"))
    digest = hashlib.sha256(json.dumps([title, source, text, filename], ensure_ascii=False).encode())
    if blob is not None:
        digest.update(blob)
    key = digest.hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _schema(db)
        if db.execute(
            "INSERT OR IGNORE INTO documents VALUES(?,?,?,?,?)", (key, title, source, text, filename)
        ).rowcount:
            _index(db, key, title, source, text)
            if blob is not None:
                db.execute("INSERT INTO originals VALUES(?,?)", (key, blob))
    return key


def remove(path: Path, key: str) -> bool:
    if not path.is_file():
        return False
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("DELETE FROM documents WHERE id=?", (key,)).rowcount:
            return False
        db.execute("DELETE FROM passages WHERE doc=?", (key,))
        db.execute("DELETE FROM originals WHERE id=?", (key,))
        return True


def document(path: Path, key: str, *, original: bool = False) -> dict | None:
    sql = (
        "SELECT filename,content FROM documents JOIN originals USING(id) WHERE id=?"
        if original
        else "SELECT * FROM documents WHERE id=?"
    )
    with _reader(path) as db:
        row = db.execute(sql, (key,)).fetchone() if db else None
        return dict(row) if row else None


def find(path: Path, query: str = "", *, limit: int | None = None) -> list[dict]:
    with _reader(path) as db:
        if not db:
            return []
        if not query.strip():
            return [
                dict(row)
                for row in db.execute("SELECT id,title,source,filename FROM documents ORDER BY rowid DESC")
            ]
        words = tokens(query[:2048])[:64]
        if not words:
            return []
        match = " OR ".join(f'"{word}"' for word in words)
        rows = db.execute(
            "SELECT d.id,d.title,d.source,d.filename,p.excerpt FROM passages p "
            "JOIN documents d ON d.id=p.doc WHERE passages MATCH ? ORDER BY rank, p.rowid",
            (match,),
        )
        found = {}
        for row in rows:
            found.setdefault(row["id"], dict(row))
            if limit is not None and len(found) >= limit:
                break
        return list(found.values())


def context(config: dict, query: str) -> str:
    if not query.strip():
        return ""
    lines = []
    for kind, label in (("city_path", "城市资料"), ("country_path", "国家资料")):
        path = (config.get("place_library") or {}).get(kind)
        if path:
            for row in find(Path(path), query, limit=2):
                lines.append(f"【{label} · {row['title'][:100]}｜{row['source'][:120]}】{row['excerpt']}")
    return "\n".join(lines)
