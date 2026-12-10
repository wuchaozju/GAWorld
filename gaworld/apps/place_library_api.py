"""Browse shared place references and manage them within their owning scope."""

from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from pathlib import Path

from gaworld import accounts
from gaworld.accounts import context
from gaworld.apps.routes import Download
from gaworld.city.bundle import list_cities
from gaworld.country import registry
from gaworld.knowledge import place_library as library
from gaworld.knowledge.sources import read_document
from gaworld.knowledge.store import material
from gaworld.worlds import paths

BASE = "/api/place-library"


@dataclass(frozen=True)
class Scope:
    kind: str
    key: str
    name: str
    path: Path

    def label(self):
        return {"kind": self.kind, "key": self.key, "name": self.name}


def _country(root, country):
    key = country["id"]
    return Scope("country", key, country["name"], library.country_path(root, key))


def _scopes(root: Path, kind, key) -> tuple[Scope, ...]:
    if not isinstance(key, str):
        raise ValueError("请选择资料库")
    if kind == "country":
        country = registry.lookup(root, key)
        if not country:
            raise LookupError("国家不存在")
        return (_country(root, country),)
    if kind != "city":
        raise ValueError("请选择城市或国家资料库")
    bundle = next((b for b in list_cities(root) if b.slug == key), None) if key else None
    if bundle is None and (key or not registry.default_seed(root).is_file()):
        raise LookupError("城市不存在")
    directory = bundle.directory if bundle else root / "data"
    city = Scope("city", key, bundle.name if bundle else "默认世界", library.city_path(directory))
    country = registry.snapshot(root, bundle)
    return (city, _country(root, country)) if country["id"] else (city,)


def _can_manage(root, scope):
    user = context.USER.get()
    if user and user.get("role") == "admin":
        return True
    store = accounts.enabled_store(str(root))
    if user is None:
        return store is None
    return bool(
        store
        and scope.kind == "city"
        and scope.key
        and user.get("can_create_city")
        and store.city_owner(scope.key) == user["id"]
    )


def _read_material(payload):
    if "filename" in payload or "data" in payload:
        filename = payload.get("filename")
        if (
            not isinstance(filename, str)
            or not filename.strip()
            or len(filename) > 255
            or "/" in filename
            or "\\" in filename
            or any(ord(c) < 32 or ord(c) == 127 for c in filename)
        ):
            raise ValueError("文件名无效")
        if "text" in payload:
            raise ValueError("请选择上传文件或录入文字")
        item, blob = read_document(filename, payload.get("data"))
        item = material(payload.get("title") or filename, payload.get("source") or filename, item["text"])
        return item, filename, blob
    item = material(payload.get("title"), payload.get("source") or "手工录入", payload.get("text"))
    return item, "", None


def handle_get(path, query):
    def read(key):
        return (query.get(key) or [""])[0]

    root = Path(paths.REPO_ROOT)
    try:
        scopes = _scopes(root, read("kind"), read("key"))
    except (ValueError, LookupError) as exc:
        return {"error": str(exc)}, 404 if isinstance(exc, LookupError) else 400
    scope = scopes[0]
    path = path.rstrip("/")
    if path == BASE:
        q = read("q")
        items = [{**row, **s.label()} for s in scopes for row in library.find(s.path, q)]
        return {
            "scope": scope.label(),
            "parent": scopes[1].label() if len(scopes) > 1 else None,
            "items": items,
            "can_manage": _can_manage(root, scope),
        }, 200
    if path in (BASE + "/document", BASE + "/download"):
        download = path.endswith("/download")
        row = library.document(scope.path, read("id"), original=download)
        if row is None:
            return {"error": "资料不存在"}, 404
        if download:
            filename = row["filename"]
            return Download(
                row["content"], mimetypes.guess_type(filename)[0] or "application/octet-stream", filename
            ), 200
        return {**scope.label(), **row}, 200
    return {"error": "Unknown endpoint"}, 404


def handle_post(path, payload):
    root = Path(paths.REPO_ROOT)
    try:
        scope = _scopes(root, payload.get("kind"), payload.get("key"))[0]
        if not _can_manage(root, scope):
            return {"error": "没有管理该资料库的权限"}, 403
        path = path.rstrip("/")
        if path == BASE + "/add":
            item, filename, blob = _read_material(payload)
            if scope.kind == "country":
                registry.retain(root, scope.key)
            return {"id": library.add(scope.path, item, filename, blob)}, 200
        if path == BASE + "/remove" and isinstance(payload.get("id"), str):
            if library.remove(scope.path, payload["id"]):
                return {"removed": True}, 200
            raise LookupError("资料不存在")
    except LookupError as exc:
        return {"error": str(exc)}, 404
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404
