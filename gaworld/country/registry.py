"""City affiliation travels with a bundle. Country policy versions belong to the installation."""

from __future__ import annotations

import csv
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from gaworld.city.bundle import CityBundle, list_cities, slugify
from gaworld.public_sector.policy import LEVERS, TRANSFERS

Country = dict[str, Any]


def _country(key: str = "", name: str = "") -> Country:
    return {"id": key, "name": name, "revision": 0, "standards": []}


def _db_path(root: Path) -> Path:
    return root / "data" / "countries.sqlite"


@contextmanager
def _write(root: Path) -> Iterator[sqlite3.Connection]:
    path = _db_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS country (id TEXT PRIMARY KEY, definition TEXT NOT NULL)")
        yield db


def _read_countries(db: sqlite3.Connection) -> dict[str, Country]:
    return {key: json.loads(raw) for key, raw in db.execute("SELECT id, definition FROM country")}


def _saved(root: Path) -> dict[str, Country]:
    path = _db_path(root)
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        # The first writer may still be creating the schema in its transaction.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='country'").fetchone():
            return {}
        return _read_countries(db)


def _affiliation(root: Path, bundle: CityBundle | None) -> Path:
    directory = bundle.directory if bundle else root / "data"
    return directory / "country-membership.json"


def _geography(bundle: CityBundle | None) -> Country:
    place = (bundle.manifest.get("place") or {}) if bundle else {}
    code = str(place.get("country_code") or "").strip().upper()
    if not re.fullmatch("[A-Z]{2}", code):
        return _country()
    name = str(place.get("country") or "").split(";")[0].strip()
    return _country(code, name or code)


def _membership(root: Path, bundle: CityBundle | None) -> Country:
    try:
        membership = json.loads(_affiliation(root, bundle).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _geography(bundle)
    return _country(membership["id"], membership["name"])


def snapshot(root: Path, bundle: CityBundle | None) -> Country:
    """Freeze this city's affiliation, version and standards into its launch config."""
    member = _membership(root, bundle)
    country = _saved(root).get(member["id"], member) if member["id"] else member
    return {**country, "city": bundle.slug if bundle else ""}


def default_seed(root: Path) -> Path:
    from gaworld.settings.runtime import simulation_settings

    return root / simulation_settings()["csv_path"]


def _cities(root: Path) -> Iterator[CityBundle | None]:
    if default_seed(root).is_file():
        yield None
    yield from list_cities(root)


def _catalogue(
    result: dict[str, Country], members: list[tuple[CityBundle | None, Country]]
) -> dict[str, Country]:
    for bundle, member in members:
        for country in (_geography(bundle), member):
            if country["id"]:
                result.setdefault(country["id"], country)
    return result


def _members(root: Path) -> list[tuple[CityBundle | None, Country]]:
    return [(bundle, _membership(root, bundle)) for bundle in _cities(root)]


def lookup(root: Path, key: str) -> Country | None:
    return _catalogue(_saved(root), _members(root)).get(key)


def overview(root: Path) -> dict[str, Any]:
    members = _members(root)
    countries = _catalogue(_saved(root), members)
    for country in countries.values():
        country.update(cities=[], population=0)
    unassigned = []
    for bundle, member in members:
        if bundle:
            slug, name, count = bundle.slug, bundle.name, bundle.population_count
        else:
            with default_seed(root).open(encoding="utf-8-sig", newline="") as handle:
                count = sum(1 for row in csv.DictReader(handle) if row.get("id"))
            slug, name = "", "默认世界"
        row = {"slug": slug, "name": name, "population": count}
        key = member["id"]
        if key:
            countries[key]["cities"].append(row)
            countries[key]["population"] += count
        else:
            unassigned.append(row)
    return {"countries": [countries[key] for key in sorted(countries)], "unassigned": unassigned}


def create(root: Path, name: str, code: str = "") -> Country:
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError("国家名称须为 1 至 80 个字符")
    name = name.strip()
    if not isinstance(code, str) or (code and not re.fullmatch("[A-Za-z]{2}", code)):
        raise ValueError("国家代码须为两个英文字母")
    key = code.upper() if code else "custom-" + slugify(name)
    with _write(root) as db:
        known = _catalogue(_read_countries(db), _members(root))
        if not code:
            key = next((c["id"] for c in known.values() if c["name"] == name), key)
        if key in known:
            if known[key]["name"] != name:
                raise ValueError("此国家标识已有其他名称")
            result = known[key]
        else:
            result = _country(key, name)
        db.execute(
            "INSERT OR IGNORE INTO country VALUES (?, ?)", (key, json.dumps(result, ensure_ascii=False))
        )
    return result


def retain(root: Path, key: str) -> None:
    """Keep a geographically discovered country when it acquires shared reference material."""
    with _write(root) as db:
        known = _catalogue(_read_countries(db), _members(root))
        if key not in known:
            raise LookupError("国家不存在")
        db.execute(
            "INSERT OR IGNORE INTO country VALUES (?, ?)",
            (key, json.dumps(known[key], ensure_ascii=False)),
        )


def assign(root: Path, slug: str, country_id: str | None) -> None:
    members = _members(root)
    choices = {(bundle.slug if bundle else ""): bundle for bundle, _ in members}
    if slug not in choices:
        raise ValueError("城市不存在")
    path = _affiliation(root, choices[slug])
    if country_id is None:
        path.unlink(missing_ok=True)
        return
    country = _catalogue(_saved(root), members).get(country_id)
    if not country:
        raise ValueError("国家不存在")
    # Independent of city.json: population updates never overwrite an affiliation.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        json.dump({"id": country["id"], "name": country["name"]}, handle, ensure_ascii=False)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def publish(root: Path, country_id: str, lever: str, daily: float | None) -> Country:
    """Set one national minimum, or withdraw it with None. A retry keeps the version."""
    if not isinstance(lever, str) or lever not in TRANSFERS:
        raise ValueError("请选择基本收入、失业救济或养老金")
    if daily is not None and (type(daily) not in (int, float) or not 0 <= daily <= LEVERS[lever]["max"]):
        raise ValueError("每日标准须为 0 至 10000 之间的金额")
    with _write(root) as db:
        country = _catalogue(_read_countries(db), _members(root)).get(country_id)
        if not country:
            raise ValueError("国家不存在")
        rates = {row["lever"]: row["daily"] for row in country["standards"]}
        if rates.get(lever) == daily:
            return country
        if daily is None:
            rates.pop(lever)
        else:
            rates[lever] = daily
        country["standards"] = [{"lever": k, "daily": v} for k, v in sorted(rates.items())]
        country["revision"] += 1
        db.execute(
            "INSERT OR REPLACE INTO country VALUES (?, ?)",
            (country_id, json.dumps(country, ensure_ascii=False)),
        )
    return country
