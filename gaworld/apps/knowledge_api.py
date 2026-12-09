"""Knowledge Channel routes. Resolve every destination from the caller's write permissions."""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from gaworld import accounts, worlds
from gaworld.accounts import ownership
from gaworld.accounts.context import USER, WORLD
from gaworld.city.bundle import list_cities
from gaworld.city.config import run_overrides
from gaworld.knowledge import history, sources, store
from gaworld.population.lifecycle_report import read_snapshot
from gaworld.settings import CONFIG
from gaworld.worlds import paths


@dataclass
class Population:
    key: str
    label: str
    seed: Path
    memory: Path
    records: Path

    def roster(self):
        with self.seed.open(encoding="utf-8-sig", newline="") as stream:
            rows = {int(r["id"]): r.get("name", "") for r in csv.DictReader(stream)}
        for r in read_snapshot(self.records)["residents"]:
            rid = int(r["id"])
            if r.get("death_day") is not None or r.get("removed_day") is not None:
                rows.pop(rid, None)
            else:
                rows[rid] = r.get("name", "")
        return rows


def populations():
    root = Path(paths.REPO_ROOT)
    account_store = accounts.enabled_store(str(root))
    user = USER.get()
    admin = (account_store is None and user is None) or (user or {}).get("role") == "admin"
    entries = []

    def add(key, label, seed, config):
        if seed.is_file():
            records = (config.get("records") or {}).get("output_dir") or "output/records"
            entries.append(Population(key, label, seed, root / store.database(config), root / records))

    if admin:
        token = WORLD.set(None)
        try:
            base = paths.effective_config(city="")
        finally:
            WORLD.reset(token)
        add("default", "默认城市", root / base["csv_path"], base)
    for city in list_cities(root):
        if admin or (
            user
            and account_store
            and user.get("can_create_city")
            and account_store.city_owner(city.slug) == user["id"]
        ):
            add("city/" + city.slug, city.name, city.state_csv_path, run_overrides(city.slug))
    for world in account_store.list_worlds() if account_store else ():
        if admin or (user and world["owner_id"] == user["id"]):
            wid = world["id"]
            add(
                "world/" + wid,
                f"{world['name']} · {world.get('city') or '默认城市'}",
                root / worlds.seed_paths(wid)[0],
                worlds.overrides(wid),
            )
    return {p.key: p for p in entries}


def handle_get(path, query=None):
    if path == "/api/knowledge/history":
        try:
            raw = (query or {}).get("before", [None])[0]
            before = int(raw) if raw is not None else None
            if before is not None and not 1 <= before <= 2**63 - 1:
                raise ValueError
        except (ValueError, TypeError, IndexError):
            return {"error": "Invalid history cursor"}, 400
        return history.page(Path(paths.knowledge_history_path()), populations(), before), 200
    if path == "/api/knowledge/legacy":
        items = []
        for p in populations().values():
            items.extend({**row, "scope": p.key, "label": p.label} for row in store.legacy_sources(p.memory))
        return {"items": items}, 200
    if path != "/api/knowledge/targets":
        return {"error": "Unknown endpoint"}, 404
    current = paths.current_world()
    city = paths.effective_config().get("city")
    active = "world/" + current["id"] if current else "city/" + city if city else "default"
    scopes = []
    for p in populations().values():
        agents = [{"id": i, "name": n} for i, n in p.roster().items()]
        if agents:
            scopes.append({"id": p.key, "label": p.label, "agents": agents})
    return {"scopes": scopes, "active": active, "max_materials": store.MAX_ITEMS}, 200


def send(payload, available):
    items = payload.get("materials")
    if (
        not isinstance(items, list)
        or not 1 <= len(items) <= store.MAX_ITEMS
        or not all(isinstance(i, dict) for i in items)
    ):
        raise ValueError(f"请选择 1 至 {store.MAX_ITEMS} 份资料")
    materials = [store.material(i.get("title"), i.get("source"), i.get("text")) for i in items]
    groups = payload.get("recipients")
    if not isinstance(groups, dict) or not groups:
        raise ValueError("请选择接收居民")
    mode = payload.get("mode", "selected")
    if mode not in ("selected", "city", "all") or (mode == "city" and len(groups) != 1):
        raise ValueError("投递范围无效")
    if set(groups).difference(available):
        raise PermissionError("目标城市或世界不存在，或没有管理权限")
    if mode == "all" and any(p.roster() for key, p in available.items() if key not in groups):
        raise ValueError("目标城市或世界已变化，请刷新名单")
    checked = []
    # Validate the entire snapshot (including all permissions) before the first write.
    for key, ids in groups.items():
        if not isinstance(ids, list) or not ids or not all(type(i) is int and i > 0 for i in ids):
            raise ValueError("接收名单无效")
        population = available[key]
        residents = set(ids)
        roster = population.roster()
        current = set(roster)
        if residents.difference(current) or (mode != "selected" and residents != current):
            raise ValueError("居民名单已变化，请刷新名单后重新选择")
        checked.append((population, {i: roster[i] for i in sorted(residents)}))
    journal = Path(paths.knowledge_history_path())
    batch = history.begin(
        journal,
        mode,
        materials,
        ((p.key, p.label, list(ids.items())) for p, ids in checked),
        ownership.stamp(),
    )
    delivered, added, failures = 0, 0, []
    for population, residents in checked:
        try:
            added += store.deliver(
                population.memory, materials, residents, receipt=(journal, batch, population.key)
            )
            delivered += len(residents)
        except (OSError, sqlite3.Error):
            history.failed(journal, batch, population.key)
            failures.append(population.key)
    return {"delivered": delivered, "added": added, "failed": failures}


def handle_post(path, payload):
    try:
        if path == "/api/knowledge/preview":
            if not populations():
                raise PermissionError("没有可管理的城市或世界")
            return sources.preview(payload, CONFIG), 200
        if path == "/api/knowledge/send":
            result = send(payload, populations())
            return result, 207 if result["failed"] else 200
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except (ValueError, OSError) as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404
