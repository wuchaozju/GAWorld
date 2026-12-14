"""``/api/cluster``: distributed worlds (proposal 2026-10-02-distributed-worlds).

Two audiences:

- **the world's owner** (session cookie, the console's active world):
  ``GET /api/cluster`` lists the nodes with their live status;
  ``POST /api/cluster/nodes`` adds one and answers its token once;
  ``POST /api/cluster/nodes/<id>/agents`` reassigns residents;
  ``POST /api/cluster/nodes/<id>/delete`` revokes it.
- **nodes** (``Authorization: Bearer <world>.<node>.<secret>``), only ever
  about their own world: ``/api/cluster/node`` (who am I, should I run),
  ``/heartbeat``, ``/bundle``, ``/interventions``, ``/records``, ``/sync``, and
  the relay protocol under ``/api/cluster/relay/`` (the same requests the
  stand-alone relay server answers, with cluster and node taken from the token).

The hub's own simulator is a node too (id ``hub``, a token minted per run).
"""

from __future__ import annotations

import contextlib
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gaworld import worlds
from gaworld.apps import residents, runs
from gaworld.city.config import AGENT_FILES
from gaworld.cluster import bundle, hub, nodes
from gaworld.cluster.nodes import HUB
from gaworld.cluster.records import MAX_BODY
from gaworld.worlds import paths as world_paths


def _ds() -> Any:
    from gaworld.apps import dashboard_server

    return dashboard_server


@contextlib.contextmanager
def _inside(world: dict[str, Any]) -> Iterator[None]:
    token = _ds()._WORLD.set(world)
    try:
        yield
    finally:
        _ds()._WORLD.reset(token)


def _int_list(values: Any, population: int) -> list[int]:
    if isinstance(values, str):
        values = values.replace("，", ",").replace(" ", ",").split(",")
    out: set[int] = set()
    for raw in values or []:
        text = str(raw).strip()
        if not text:
            continue
        if "-" in text.strip("-"):
            low, high = (int(part) for part in text.split("-", 1))
            if low > high or high - low >= population:
                raise ValueError("居民编号范围不正确")
            out.update(range(low, high + 1))
        else:
            out.add(int(text))
    return sorted(out)


# -- facts about the active world (call inside the world) --------------------


def _repo() -> str:
    return world_paths.REPO_ROOT


def _residents() -> set[int]:
    return {int(row["id"]) for row in residents.agents_summary()}


def _world_agent_ids() -> list[int]:
    ids = [int(aid) for aid in world_paths.effective_config().get("agent_ids", []) or []]
    return ids or sorted(_residents())


def _run(world_id: str) -> tuple[bool, str]:
    """Is the world's hub run alive, and its run id."""
    state = runs.WORLD_RUNS.get(world_id) or {}
    proc = state.get("process")
    alive = bool(not state.get("managed_worker_id") and proc and proc.poll() is None)
    return alive, (state.get("run_id") or "") if alive else ""


def _next_plan(world_id: str, roster: list[dict[str, Any]]) -> dict[str, list[int]]:
    return nodes.split(_world_agent_ids(), roster, hub.get(world_id).online_nodes())


def placement(world_id: str) -> dict[str, list[int]]:
    """Who runs which of the world's residents: node id -> ids, ``hub`` included.

    While the world runs this is the split it was started with -- reassigning
    residents applies from the next run, so routing follows the running sims.
    """
    active, run_id = _run(world_id)
    world_hub = hub.get(world_id)
    with world_hub.lock:
        if active and run_id == world_hub.run_id and world_hub.plan:
            return {key: list(value) for key, value in world_hub.plan.items()}
    if active and not run_id:
        return {HUB: _world_agent_ids()}  # First node added during a local run.
    return _next_plan(world_id, nodes.load(_repo(), world_id))


@dataclass
class HubRun:
    """A launch plan. Validation and failed launches must not discard late uploads."""

    world_id: str
    plan: dict[str, list[int]]
    overrides: dict[str, Any]
    relay_options: dict[str, Any]
    clock: dict[str, Any] = field(default_factory=dict)

    def activate(self) -> None:
        world_hub = hub.get(self.world_id)
        if not self.plan:
            world_hub.end_run()
            return
        world_hub.start_run(
            self.overrides["cluster"]["run_id"],
            self.plan,
            country=self.overrides["country"],
            relay_options=self.relay_options,
            clock=self.clock,
            sync_options={
                key: self.overrides["cluster"][key] for key in ("shared_environment", "shared_timeline")
            },
        )


def prepare_run(world_id: str, base_url: str) -> HubRun:
    roster = nodes.load(_repo(), world_id)
    if not roster:
        return HubRun(world_id, {}, {}, {})
    plan = _next_plan(world_id, roster)
    if not any(ids for nid, ids in plan.items() if nid != HUB):
        return HubRun(world_id, {}, {}, {})
    if not plan[HUB]:
        raise ValueError(
            "枢纽至少要留一位居民：所有参与的居民都分给了节点。到「管理世界 → 分布式节点」里调整"
        )
    run_id = uuid.uuid4().hex[:12]
    token = nodes.hub_token(world_id)
    config = world_paths.effective_config()
    country = config.get("country")
    timeout = (config.get("cluster") or {}).get("sync_timeout_seconds", 60)
    clock = bundle.run_clock(config)
    overrides = {
        **clock,
        "country": country,
        "distributed": {
            "enabled": True,
            "cluster": world_id,
            "run_id": run_id,
            "node_id": HUB,
            "local_agent_ids": plan[HUB],
            "relay": {"base_url": f"{base_url}/api/cluster/relay", "token": token},
        },
        "cluster": {
            "enabled": True,
            "hub_url": base_url,
            "token": token,
            "run_id": run_id,
            "node_id": HUB,
            "resume_agent_ids": [aid for ids in plan.values() for aid in ids],
            "sync_timeout_seconds": timeout,
            "shared_environment": not (config.get("external_environment_service") or {}).get("enabled"),
            "shared_timeline": True,
        },
    }
    return HubRun(world_id, plan, overrides, bundle.relay_options(config), clock)


def hub_overrides(world_id: str, base_url: str) -> dict[str, Any]:
    """Immediately start the hub and return its simulator's config."""
    prepared = prepare_run(world_id, base_url)
    prepared.activate()
    return prepared.overrides


def route(world_id: str, agent_id: int, name: str, kwargs: dict[str, Any]) -> bool | None:
    """Send an intervention to the node running *agent_id*.

    None when the resident runs on the hub (the caller uses the local queue),
    else whether the node is running this run.
    """
    node_id = node_of(world_id, agent_id)
    if node_id == HUB:
        return None
    world_hub = hub.get(world_id)
    with world_hub.lock:
        if not world_hub.running_here(node_id) or agent_id not in world_hub.plan.get(node_id, []):
            return False
        world_hub.push(node_id, name, kwargs)
    return True


def node_of(world_id: str, agent_id: int) -> str:
    """Where *agent_id* runs (``hub`` unless assigned to a node)."""
    return next((nid for nid, ids in placement(world_id).items() if int(agent_id) in ids), HUB)


def broadcast(world_id: str, name: str, kwargs: dict[str, Any]) -> int:
    """Queue an intervention on every node running this run; returns how many."""
    world_hub = hub.get(world_id)
    sent = 0
    with world_hub.lock:
        for node_id in world_hub.plan:
            if node_id != HUB and world_hub.running_here(node_id):
                world_hub.push(node_id, name, kwargs)
                sent += 1
    return sent


# -- the owner's side ---------------------------------------------------------


def _owned_world(user: dict[str, Any]) -> dict[str, Any]:
    world = world_paths.current_world()
    if world is None:
        raise PermissionError("分布式节点属于某个世界：先在顶栏选择你的世界")
    if user.get("role") != "admin" and world["owner_id"] != user.get("id"):
        raise PermissionError("只有世界的创建者能管理它的节点")
    return world


def overview(user: dict[str, Any]) -> dict[str, Any]:
    world = _owned_world(user)
    alive, run_id = _run(world["id"])
    roster = nodes.load(_repo(), world["id"])
    upcoming = _next_plan(world["id"], roster)
    plan = placement(world["id"]) if alive else upcoming
    world_hub = hub.get(world["id"])
    listed = []
    served = {HUB}
    cfg = world_paths.effective_config()
    timeout = (cfg.get("cluster") or {}).get("sync_timeout_seconds", 60)
    hub_view = world_hub.view(HUB, active=alive)
    if not timeout:
        hub_view["waiting_for"] = []
    for node in roster:
        public = nodes.public(node)
        public["running_agent_ids"] = plan.get(node["id"], [])
        public["next_agent_ids"] = upcoming[node["id"]]
        public.update(world_hub.view(node["id"], active=alive))
        if public["participating"] or public["finished"]:
            served.add(node["id"])
        if not timeout:
            public["waiting_for"] = []
        listed.append(public)
    return {
        "world": {"id": world["id"], "name": world["name"]},
        "running": alive,
        "run_id": run_id,
        "hub": {"agent_ids": plan[HUB], "next_agent_ids": upcoming[HUB], **hub_view},
        "nodes": listed,
        "unserved_agent_ids": sorted(
            aid for nid, ids in plan.items() if alive and nid not in served for aid in ids
        ),
        "sync_timeout_seconds": timeout,
    }


def _owner_post(user: dict[str, Any], path: str, payload: dict[str, Any], store: Any) -> dict[str, Any]:
    world = _owned_world(user)
    if path == "/api/cluster/nodes":
        residents_here = _residents()
        node, token = nodes.add(
            _repo(),
            world["id"],
            payload.get("name", ""),
            _int_list(payload.get("agent_ids"), len(residents_here)),
            residents_here,
            created_by=str(user.get("nickname") or ""),
            reserved=tuple(hub.get(world["id"]).plan),
            allocation=payload.get("allocation", "manual"),
        )
        if store is not None:
            store.audit(user, "cluster_node_add", f"{world['id']} {node['id']} agents={node['agent_ids']}")
        return {"node": node, "token": token, "applies": "next run"}
    parts = path.strip("/").split("/")  # api cluster nodes <id> <what>
    if len(parts) == 5 and parts[2] == "nodes":
        node_id, what = parts[3], parts[4]
        if what == "agents":
            residents_here = _residents()
            node = nodes.set_agents(
                _repo(),
                world["id"],
                node_id,
                _int_list(payload.get("agent_ids"), len(residents_here)),
                residents_here,
                allocation=payload.get("allocation", "manual"),
            )
            return {"node": node, "applies": "next run"}
        if what == "delete":
            nodes.remove(_repo(), world["id"], node_id)
            hub.get(world["id"]).forget(node_id)
            if store is not None:
                store.audit(user, "cluster_node_remove", f"{world['id']} {node_id}")
            return {"removed": node_id}
    raise LookupError("Unknown endpoint")


def handle_get(user: dict[str, Any] | None, path: str) -> tuple[dict[str, Any], int]:
    if user is None:
        return {"error": "分布式世界需要开启账号功能"}, 404
    if path.rstrip("/") != "/api/cluster":
        return {"error": "Unknown endpoint"}, 404
    try:
        return overview(user), 200
    except PermissionError as exc:
        return {"error": str(exc)}, 403


def handle_post(
    user: dict[str, Any] | None, path: str, payload: dict[str, Any], store: Any = None
) -> tuple[dict[str, Any], int]:
    if user is None:
        return {"error": "分布式世界需要开启账号功能"}, 404
    try:
        return _owner_post(user, path.rstrip("/"), payload, store), 200
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except LookupError as exc:
        return {"error": str(exc)}, 404
    except (TypeError, ValueError) as exc:
        return {"error": str(exc) or "参数不对"}, 400


# -- the nodes' side ----------------------------------------------------------


def is_node_path(path: str) -> bool:
    path = path.rstrip("/")
    return path == "/api/cluster/node" or path.startswith(("/api/cluster/node/", "/api/cluster/relay/"))


def authenticate(token: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """``(world, node)`` for a node token whose world still exists."""
    found = nodes.authenticate(_repo(), token)
    if found is None:
        return None
    store = _ds().accounts.enabled_store(_repo())
    world = store.get_world(found[0]) if store is not None else None
    return (world, found[1]) if world is not None else None


def _whoami(world: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    alive, run_id = _run(world["id"])
    plan = placement(world["id"])
    cfg = world_paths.effective_config()
    finishing = ""
    state = runs.WORLD_RUNS.get(world["id"]) or {}
    proc = state.get("process")
    if (
        not alive
        and proc
        and not state.get("stop_requested")
        and not state.get("starting")
        and proc.poll() == 0
    ):
        finishing = hub.get(world["id"]).finishing_run(node["id"])
    return {
        "world": {"id": world["id"], "name": world["name"]},
        "node": {"id": node["id"], "name": node["name"]},
        "agent_ids": plan.get(node["id"], []),
        "running": alive,
        "run_id": run_id,
        "generation": nodes.generation(_repo(), world["id"]),
        "finishing_run_id": finishing,
        "sync_timeout_seconds": (cfg.get("cluster") or {}).get("sync_timeout_seconds", 60),
        **(hub.get(world["id"]).sync_options if alive else {}),
    }


def world_bundle(world: dict[str, Any]) -> bytes:
    from gaworld.city.bundle import resolve_city

    repo = _repo()
    settings = bundle.settings_for_node(
        [world_paths.dashboard_config(), worlds.read_config(repo, world["id"])]
    )
    city_dir = None
    effective = world_paths.effective_config()
    # The node receives the hub's standards together with its copy of the city.
    world_hub = hub.get(world["id"])
    with world_hub.lock:
        settings["country"] = world_hub.country if world_hub.run_id else effective.get("country")
        if world_hub.relay_options is not None:
            settings["distributed"] = world_hub.relay_options
        settings.update(world_hub.clock)
        if world_hub.sync_options.get("shared_environment"):
            settings["external_environment_service"] = {"enabled": False}
    ref = str(effective.get("city") or "").strip()
    if ref:
        try:
            city_dir = str(resolve_city(ref, root=repo).directory)
        except Exception:
            city_dir = None  # a deleted city: the node falls back to the default map
    csv_rel, md_rel = worlds.seed_paths(world["id"])
    seed_dir = os.path.dirname(os.path.join(repo, csv_rel))
    seed_files = {
        name: os.path.join(seed_dir, name)
        for name in (AGENT_FILES[path] for path in worlds.COPIED_AGENT_FILES)
        if os.path.isfile(os.path.join(seed_dir, name))
    }
    from gaworld.knowledge.place_library import country_path

    # Pair the references with the same country membership pinned for this run.
    library = dict(effective.get("place_library") or {})
    country = settings.get("country") or {}
    library["country_path"] = str(country_path(Path(repo), country["id"])) if country.get("id") else ""
    return bundle.build(
        settings, os.path.join(repo, csv_rel), os.path.join(repo, md_rel), city_dir, seed_files, library
    )


def _relay(world_hub: hub.WorldHub, node: dict[str, Any], path: str, payload: dict[str, Any]) -> dict:
    world_id = world_hub.world_id
    backend = world_hub.relay
    mine = set((world_hub.plan or placement(world_id)).get(node["id"], []))
    if path == "/api/cluster/relay/register":
        agents = [
            a for a in payload.get("agents", []) or [] if isinstance(a, dict) and int(a.get("id", 0)) in mine
        ]
        result = backend.register_agents(world_id, node["id"], agents)
        world_hub.directory_version += 1
        return {**result, "directory_version": world_hub.directory_version}
    if path == "/api/cluster/relay/directory":
        return {**backend.get_directory(world_id), "directory_version": world_hub.directory_version}
    if path == "/api/cluster/relay/message/send":
        message = dict(payload.get("message") or {})
        if int(message.get("from_agent") or 0) not in mine:
            raise PermissionError("只能以本节点的居民身份发消息")
        return backend.send_message(world_id, node["id"], message)
    if path == "/api/cluster/relay/message/poll":
        wanted = [aid for aid in payload.get("recipient_ids", []) or [] if int(aid) in mine]
        page = backend.poll_messages(world_id, wanted, payload.get("since", {}), payload.get("limit", 100))
        # Polling happens after the tick barrier. A later registration must
        # become visible here, without waiting for the next simulated day.
        if "directory_version" in payload and payload["directory_version"] != world_hub.directory_version:
            page["directory"] = backend.get_directory(world_id)["agents"]
            page["directory_version"] = world_hub.directory_version
        return page
    raise LookupError("Unknown endpoint")


def handle_node(
    world: dict[str, Any], node: dict[str, Any], method: str, path: str, payload: dict[str, Any], query: dict
) -> tuple[Any, int]:
    """A node's request. Returns ``(payload, status)``; the bundle is ``bytes``."""
    path = path.rstrip("/")
    world_hub = hub.get(world["id"])
    try:
        with _inside(world):
            if path == "/api/cluster/node" and method == "GET":
                return _whoami(world, node), 200
            if path == "/api/cluster/node/heartbeat" and method == "POST":
                world_hub.heartbeat(node["id"], payload)
                return _whoami(world, node), 200
            if path == "/api/cluster/node/sync" and method == "POST":
                alive, _ = _run(world["id"])
                return world_hub.sync(
                    node["id"],
                    str(payload.get("run_id") or ""),
                    payload.get("day"),
                    payload.get("time"),
                    alive,
                ), 200
            # Check and mutate under the same lock as start_run. Old clients
            # omit run_id and keep the original consume-on-read protocol.
            run_id = (query.get("run_id") or [None])[0] if method == "GET" else payload.get("run_id")
            if run_id is None and ("ack" in query or "batch_id" in payload):
                raise ValueError("确认干预或上传批次需要 run_id")
            if path in (
                "/api/cluster/node/clock",
                "/api/cluster/node/environment",
                "/api/cluster/node/timeline",
            ) and (not run_id or "day" not in payload):
                raise ValueError("同步时钟和环境需要 run_id 和 day")
            stale = {"error": "当前运行已切换，请重新同步", "stale": True}
            with world_hub.lock:
                if run_id is not None and (
                    not run_id or run_id != world_hub.run_id or not world_hub.plan.get(node["id"])
                ):
                    return stale, 409
                if path.startswith("/api/cluster/relay/"):
                    return _relay(world_hub, node, path, payload), 200
                if path == "/api/cluster/node/clock" and method == "POST":
                    return world_hub.start_clock(node["id"], int(payload["day"])), 200
                if path == "/api/cluster/node/environment" and method == "POST":
                    return world_hub.environment(
                        node["id"], int(payload["day"]), int(payload.get("span", 1)), payload
                    ), 200
                if path == "/api/cluster/node/timeline" and method == "POST":
                    return world_hub.timeline(
                        node["id"],
                        int(payload["day"]),
                        payload.get("times"),
                        finalize=payload.get("finalize") is True,
                    ), 200
                if path == "/api/cluster/node/interventions" and method == "GET":
                    ack = int(query["ack"][0]) if "ack" in query else None
                    return {"items": world_hub.take(node["id"], ack)}, 200
                if path == "/api/cluster/node/records" and method == "POST":
                    if (runs.WORLD_RUNS.get(world["id"]) or {}).get("starting"):
                        return {"error": "正在启动仿真，请稍后重试"}, 503
                    return world_hub.receive_records(
                        world_paths.records_dir(),
                        node["id"],
                        payload.get("tables", {}),
                        payload.get("batch_id", ""),
                    ), 200
            if path == "/api/cluster/node/bundle" and method == "GET":
                # Do not block heartbeats while compressing city files.
                data = world_bundle(world)
                if run_id is not None and run_id != world_hub.run_id:
                    return stale, 409
                return data, 200
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except LookupError as exc:
        return {"error": str(exc)}, 404
    except (TypeError, ValueError) as exc:
        return {"error": str(exc) or "参数不对"}, 400
    return {"error": "Unknown endpoint"}, 404


__all__ = [
    "MAX_BODY",
    "authenticate",
    "broadcast",
    "handle_get",
    "handle_node",
    "handle_post",
    "hub_overrides",
    "is_node_path",
    "node_of",
    "placement",
    "prepare_run",
    "route",
    "world_bundle",
]
