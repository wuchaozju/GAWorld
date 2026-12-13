"""Read the online community of the request's active world."""

from pathlib import Path

from gaworld.accounts import policy
from gaworld.accounts.context import USER
from gaworld.social import feed
from gaworld.worlds import paths


def _number(query, key, default=None, maximum=2**63 - 1):
    if key not in query:
        return default
    raw = query[key][0]
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 19 or not 1 <= int(raw) <= maximum:
        raise ValueError(f"Invalid {key}")
    return int(raw)


def handle_get(path, query):
    route = path.rstrip("/")
    if route not in ("/api/resident-feed/posts", "/api/resident-feed/thread"):
        return {"error": "Unknown endpoint"}, 404
    cfg = paths.effective_config()
    world = paths.current_world()
    scope = world["id"] if world else f"city:{cfg.get('city') or ''}"
    if "scope" in query and query["scope"] != [scope]:
        return {"error": "Active world changed"}, 409
    database = Path(paths.REPO_ROOT) / (cfg.get("memory_dir") or "output/memory") / feed.FILENAME
    try:
        limit = _number(query, "limit", 20, 100)
        with feed.open_feed(database) as db:
            if route.endswith("/thread"):
                post_id = _number(query, "id")
                if post_id is None:
                    return {"error": "Missing post id"}, 400
                result = feed.thread(db, post_id, _number(query, "after", 0), limit)
                return (result, 200) if result else ({"error": "Post not found"}, 404)
            rows = feed.timeline(db, limit + 1, _number(query, "before"))
    except ValueError as exc:
        return {"error": str(exc)}, 400
    user = USER.get()
    return {
        "scope": scope,
        "posts": rows[:limit],
        "next_before": rows[limit - 1]["id"] if len(rows) > limit else None,
        "enabled": bool((cfg.get("resident_feed") or {}).get("enabled")),
        "can_configure": user is None or policy.allows(user, "world", world),
    }, 200
