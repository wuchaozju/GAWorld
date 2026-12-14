"""Installation-wide country definitions and settlement evidence in the viewer's scope."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from gaworld.accounts import context
from gaworld.country import registry
from gaworld.worlds import paths


def _settlement(directory: Path, slug: str, country: str) -> dict[str, Any] | None:
    try:
        with (directory / "public_sector.daily.jsonl").open("rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(0, size - 65536))
            lines = handle.read().splitlines()
    except FileNotFoundError:
        return None
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            continue
        if not isinstance(row, dict):
            continue
        snapshot = row.get("country") or {}
        if snapshot.get("id") != country or snapshot.get("city") != slug:
            return None
        return {
            "revision": snapshot["revision"],
            "standards": snapshot["standards"],
            "day": row["day"],
            "period_days": row["period_days"],
            "run": row["run"],
            "node": row.get("_node") or row.get("node"),
            "economy_enabled": row["economy_enabled"],
            "transfers": row["transfers"],
            "recipients": row["recipients"],
        }
    return None


def handle_get(path: str, query: dict) -> tuple[dict, int]:
    if path.rstrip("/") != "/api/countries":
        return {"error": "Unknown endpoint"}, 404
    root = Path(paths.REPO_ROOT)
    result = registry.overview(root)
    world = paths.current_world()
    user = context.USER.get()
    for country in result["countries"]:
        for city in country["cities"]:
            slug = city["slug"]
            city["settlement"] = None
            if not country["revision"] or (world and world["city"] != slug):
                continue
            if world:
                directory = Path(paths.records_dir())
            else:
                config = paths.effective_config(city=slug)
                directory = root / (config.get("records") or {}).get("output_dir", "output/records")
            city["settlement"] = _settlement(directory, slug, country["id"])
    return {
        **result,
        "world_city": world["city"] if world else None,
        "can_manage": user is None or user.get("role") == "admin",
    }, 200


def handle_post(path: str, payload: dict) -> tuple[dict, int]:
    path = path.rstrip("/")
    root = Path(paths.REPO_ROOT)
    try:
        if path == "/api/countries":
            return registry.create(root, payload.get("name"), payload.get("code", "")), 200
        if path == "/api/countries/assign":
            if not isinstance(payload.get("city"), str) or "country" not in payload:
                raise ValueError("请指定城市和国家")
            registry.assign(root, payload["city"], payload["country"])
            return {"city": payload["city"], "country": payload["country"]}, 200
        if path == "/api/countries/policy":
            if "daily" not in payload:
                raise ValueError("请指定每日标准，撤回标准请传 null")
            return registry.publish(root, payload.get("country"), payload.get("lever"), payload["daily"]), 200
    except (TypeError, ValueError) as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404
