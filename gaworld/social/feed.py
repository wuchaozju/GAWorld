"""A world's short posts, comments and distinct resident readers."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

FILENAME = "resident_feed.sqlite"
MAX_BODY = 280
_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS visits (
    id INTEGER PRIMARY KEY,
    session TEXT NOT NULL,
    day INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('post', 'comment', 'read')),
    post_id INTEGER REFERENCES visits(id),
    body TEXT NOT NULL,
    time_str TEXT,
    UNIQUE(session, day, author_id)
);
CREATE INDEX IF NOT EXISTS timeline ON visits(action, id);
CREATE INDEX IF NOT EXISTS session_timeline ON visits(session, action, id);
CREATE INDEX IF NOT EXISTS replies ON visits(post_id, id);
CREATE TABLE IF NOT EXISTS comment_replies (
    comment_id INTEGER PRIMARY KEY REFERENCES visits(id),
    parent_id INTEGER NOT NULL REFERENCES visits(id) CHECK(parent_id < comment_id)
);
CREATE INDEX IF NOT EXISTS by_parent ON comment_replies(parent_id);
CREATE TABLE IF NOT EXISTS community_turns (
    comment_id INTEGER PRIMARY KEY REFERENCES visits(id),
    recipient_id INTEGER NOT NULL,
    affinity TEXT NOT NULL,
    answered_turn INTEGER UNIQUE REFERENCES community_turns(comment_id),
    settled INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS pending_turns ON community_turns(settled, comment_id)
    WHERE answered_turn IS NOT NULL AND settled=0;
CREATE TABLE IF NOT EXISTS readers (
    post_id INTEGER NOT NULL REFERENCES visits(id),
    resident_id INTEGER NOT NULL,
    PRIMARY KEY(post_id, resident_id)
);
"""
_FIELDS = "id, day, time_str, author_id, name, body"
_POSTS = f"""
SELECT {_FIELDS},
    (SELECT COUNT(*) FROM visits AS c WHERE c.post_id = p.id) AS comments,
    (SELECT COUNT(*) FROM readers AS r WHERE r.post_id = p.id) AS readers
FROM feed_entries AS p WHERE action = 'post'
"""


@contextmanager
def open_feed(path: Path, *, write: bool = False) -> Iterator[sqlite3.Connection | None]:
    if not write and not path.is_file():
        yield None
        return
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    uri = path.resolve().as_uri() + ("?mode=rwc" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        if write:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(_SCHEMA)
        else:
            db.execute("BEGIN")
        if not write and not db.execute("SELECT 1 FROM sqlite_master WHERE name='visits'").fetchone():
            # A viewer may arrive while the first simulation transaction creates the schema.
            yield None
            return
        has_time = any(row["name"] == "time_str" for row in db.execute("PRAGMA table_info(visits)"))
        if write:
            if not has_time:
                db.execute("ALTER TABLE visits ADD COLUMN time_str TEXT")
            db.commit()
        # Old worlds remain readable before their first upgraded run.
        extra = "" if write or has_time else ", NULL AS time_str"
        db.execute(f"CREATE TEMP VIEW feed_entries AS SELECT *{extra} FROM visits")
        yield db


def timeline(db: sqlite3.Connection | None, limit: int, before: int | None = None) -> list[dict]:
    if db is None:
        return []
    condition = " AND id < ?" if before is not None else ""
    params = (before, limit) if before is not None else (limit,)
    return [dict(r) for r in db.execute(_POSTS + condition + " ORDER BY id DESC LIMIT ?", params)]


def _has_reply_links(db: sqlite3.Connection) -> bool:
    # Existing worlds can be opened read-only before their first upgraded run.
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='comment_replies'").fetchone() is not None


def _with_parents(db: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict]:
    parents = {}
    if rows and _has_reply_links(db):
        ids = [row["id"] for row in rows]
        marks = ",".join("?" for _ in ids)
        for link in db.execute(
            f"SELECT l.comment_id, {_FIELDS} FROM comment_replies l JOIN feed_entries p ON p.id=l.parent_id "
            f"WHERE l.comment_id IN ({marks})",
            ids,
        ):
            parent = dict(link)
            comment_id = parent.pop("comment_id")
            parents[comment_id] = parent
    return [{**row, "reply_to": parents.get(row["id"])} for row in rows]


def thread(db: sqlite3.Connection | None, post_id: int, after: int, limit: int) -> dict | None:
    if db is None or (row := db.execute(_POSTS + " AND id = ?", (post_id,)).fetchone()) is None:
        return None
    replies = db.execute(
        f"SELECT {_FIELDS} FROM feed_entries WHERE post_id = ? AND id > ? ORDER BY id LIMIT ?",
        (post_id, after, limit + 1),
    ).fetchall()
    page = _with_parents(db, replies[:limit])
    return {
        "post": dict(row),
        "replies": page,
        "next_after": page[-1]["id"] if len(replies) > limit else None,
    }


def visible_posts(
    db: sqlite3.Connection,
    day: int,
    session: str = "world",
    *,
    viewer_id: int | None = None,
    time_str: str | None = None,
) -> list[dict]:
    # A fresh stateless simulation or an earlier checkpoint cannot observe a future conversation.
    # Undated historical/coarse entries were made at the close of their period.
    available = (
        "WITH available AS (SELECT * FROM feed_entries WHERE session=:session AND day<=:day "
        "AND (day<:day OR COALESCE(time_str,'24:00')<=:now)) "
    )
    params = {"session": session, "day": day, "now": time_str or "24:00", "viewer": viewer_id}
    addressed = None
    if viewer_id is not None and _has_reply_links(db):
        # Reserve space for the latest reply addressed to this resident since their last visit,
        # even when its thread or the reply has fallen below the recency cutoff.
        addressed = db.execute(
            available
            + "SELECT c.post_id, c.id FROM available c LEFT JOIN comment_replies l ON l.comment_id=c.id "
            "JOIN available parent ON parent.id=COALESCE(l.parent_id,c.post_id) WHERE parent.author_id=:viewer "
            "AND c.author_id<>:viewer "
            "AND c.id > (SELECT COALESCE(MAX(id),0) FROM available WHERE author_id=:viewer) "
            "ORDER BY c.id DESC LIMIT 1",
            params,
        ).fetchone()
    addressed_post, addressed_comment = addressed or (None, None)
    rows = db.execute(
        available + f"SELECT {_FIELDS} FROM available WHERE action='post' "
        "ORDER BY (id=:addressed) DESC, id DESC LIMIT 5",
        {**params, "addressed": addressed_post},
    )
    posts = [dict(row) for row in rows]
    for post in posts:
        rows = db.execute(
            available + f"SELECT {_FIELDS} FROM available WHERE post_id=:post "
            "ORDER BY (id=:addressed) DESC,id DESC LIMIT 6",
            {**params, "post": post["id"], "addressed": addressed_comment},
        ).fetchall()
        post["replies"] = _with_parents(db, sorted(rows, key=lambda row: row["id"]))
    return posts


def valid_body(body: object) -> bool:
    return isinstance(body, str) and 0 < len(body.strip()) <= MAX_BODY


def reply_target(posts: list[dict], decision: dict, author: int) -> dict | None:
    """Resolve the actual addressee from visible records, never a model-supplied resident ID."""
    target, parent = decision.get("post_id"), decision.get("reply_to_id")
    if type(target) is not int:
        return None
    post = next((p for p in posts if p["id"] == target), None)
    if post is None or parent is None:
        return post
    if type(parent) is int:
        for comment in post["replies"]:
            for item in (comment, comment.get("reply_to")):
                if item and item["id"] == parent and item["author_id"] != author:
                    return item
    return None


def save_visit(
    db: sqlite3.Connection,
    day: int,
    agent: dict,
    posts: list[dict],
    decision: dict,
    *,
    session: str = "world",
    time_str: str | None = None,
    track_contacts: bool = False,
) -> bool:
    """Commit a single choice and its exposures together, even across a replay."""
    author = int(agent["id"])
    action = decision.get("action")
    if action not in ("post", "comment", "read"):
        return False
    body = decision.get("body", "")
    if action == "read":
        body = ""
    elif not valid_body(body):
        return False
    target = decision.get("post_id") if action == "comment" else None
    parent = decision.get("reply_to_id")
    recipient = reply_target(posts, decision, author) if action == "comment" else None
    if (action == "comment" and recipient is None) or (action != "comment" and parent is not None):
        return False
    with db:
        inserted = db.execute(
            "INSERT INTO visits(session,day,author_id,name,action,post_id,body,time_str) VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(session,day,author_id) DO NOTHING",
            (
                session,
                day,
                author,
                str(agent.get("name") or f"#{author}"),
                action,
                target,
                body.strip(),
                time_str,
            ),
        )
        if not inserted.rowcount:
            return False
        if parent is not None:
            db.execute("INSERT INTO comment_replies VALUES (?,?)", (inserted.lastrowid, parent))
        if track_contacts and recipient and recipient["author_id"] != author:
            # Only answering a remark that was actually addressed to you completes
            # an exchange. Re-answering the same remark cannot earn more credit.
            affinity = decision.get("affinity")
            db.execute(
                "INSERT INTO community_turns(comment_id,recipient_id,affinity,answered_turn) "
                "VALUES (?,?,?,(SELECT comment_id FROM community_turns WHERE comment_id=? "
                "AND recipient_id=? AND NOT EXISTS (SELECT 1 FROM community_turns WHERE answered_turn=?)))",
                (
                    inserted.lastrowid,
                    recipient["author_id"],
                    affinity if affinity in ("positive", "negative") else "neutral",
                    parent,
                    author,
                    parent,
                ),
            )
        db.executemany(
            "INSERT OR IGNORE INTO readers VALUES (?,?)",
            [(p["id"], author) for p in posts if p["author_id"] != author],
        )
    return True


def pending_exchanges(db, session, day, time_str=None):
    return db.execute(
        "SELECT t.comment_id, v.author_id, v.name, t.recipient_id, prev.name AS recipient_name, v.day, "
        "t.affinity AS reply_affinity, p.affinity AS first_affinity "
        "FROM community_turns t JOIN community_turns p ON p.comment_id=t.answered_turn "
        "JOIN visits v ON v.id=t.comment_id JOIN visits prev ON prev.id=p.comment_id "
        "WHERE t.settled=0 AND t.answered_turn IS NOT NULL "
        "AND v.session=? AND (v.day<? OR (v.day=? AND COALESCE(v.time_str,'24:00')<=?)) "
        "ORDER BY v.day, v.id",
        (session, day, day, time_str or "24:00"),
    ).fetchall()
