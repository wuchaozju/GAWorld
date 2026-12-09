"""Mode-specific shortest paths on an offline OSM street graph."""

from __future__ import annotations

import gzip
import heapq
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

WALK, BIKE, DRIVE = 1, 2, 4
PROFILES = {"walk": WALK, "bike": BIKE, "e-bike": BIKE, "car": DRIVE, "taxi": DRIVE}
MAX_ACCESS_M = 250


def streets_path(map_path):
    return Path(map_path).with_suffix(".streets.json.gz")


def configured_streets(config):
    from gaworld.world.city_map import _resolve_existing_path

    return streets_path(_resolve_existing_path(config.get("real_map_path") or "data/hangzhou_real.geojson"))


def ready(config):
    return config.get("map_mode") == "real" and configured_streets(config).is_file()


def validate(config):
    if not config.get("real_routes"):
        return
    long_run = config.get("long_run") or {}
    if long_run.get("enabled") or long_run.get("unit") in {"month", "year"}:
        raise ValueError("真实路线需要逐时模拟，请关闭长时段快进。")
    if not ready(config):
        raise ValueError("当前城市需先准备真实路网数据（python -m gaworld.city.prepare_streets）。")
    try:
        graph_for(configured_streets(config))
    except (OSError, ValueError, EOFError, IndexError, KeyError, TypeError) as exc:
        raise ValueError("无法读取该城市的街道路网，请重新准备路网数据。") from exc


@dataclass(frozen=True, slots=True)
class StreetEntry:
    """A place projected onto a directed segment, possibly between intersections."""

    a: int
    b: int
    forward: int
    backward: int
    fraction: float
    point: tuple[float, float]
    length: float

    def endpoints(self, profile, *, departing):
        towards_a = self.backward if departing else self.forward
        towards_b = self.forward if departing else self.backward
        if self.fraction == 0 or towards_a & profile:
            yield self.a, self.fraction * self.length
        if self.fraction == 1 or towards_b & profile:
            yield self.b, (1 - self.fraction) * self.length


class StreetGraph:
    def __init__(self, data):
        if data["version"] != 1 or not data["ways"]:
            raise ValueError("Unsupported or empty street graph")
        self.points = data["points"]
        self.x_scale = 111_195 * math.cos(math.radians(self.points[0][1]))
        self.xy = [self.project(p) for p in self.points]
        self.edges = [[] for _ in self.points]
        self.cells = defaultdict(list)
        for forward, backward, nodes in data["ways"]:
            for a, b in pairwise(nodes):
                length = math.dist(self.xy[a], self.xy[b])
                if forward:
                    self.edges[a].append((b, length, forward))
                if backward:
                    self.edges[b].append((a, length, backward))
                if length:
                    xa, ya = self.cell(self.xy[a])
                    xb, yb = self.cell(self.xy[b])
                    edge = (a, b, forward, backward, length)
                    for x in range(min(xa, xb), max(xa, xb) + 1):
                        for y in range(min(ya, yb), max(ya, yb) + 1):
                            self.cells[x, y].append(edge)
        # Both caches belong to this immutable graph, including after a city switch.
        self.components = lru_cache(maxsize=3)(self._components)
        self.snap = lru_cache(maxsize=4096)(self._snap)
        self.route = lru_cache(maxsize=512)(self._route)

    def project(self, point):
        return point[0] * self.x_scale, point[1] * 111_195

    @staticmethod
    def cell(xy):
        return int(xy[0] // MAX_ACCESS_M), int(xy[1] // MAX_ACCESS_M)

    def _components(self, profile):
        """Weak components keep an isolated platform from stranding a nearby POI."""
        parent = list(range(len(self.points)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for a, edges in enumerate(self.edges):
            for b, _, modes in edges:
                if modes & profile:
                    parent[root(a)] = root(b)
        return [root(i) for i in range(len(parent))]

    def _snap(self, point, profile):
        px, py = self.project(point)
        cx, cy = self.cell((px, py))
        components = self.components(profile)
        entries = {}
        for x in range(cx - 1, cx + 2):
            for y in range(cy - 1, cy + 2):
                for a, b, forward, backward, length in self.cells.get((x, y), ()):
                    if not ((forward | backward) & profile):
                        continue
                    ax, ay = self.xy[a]
                    dx, dy = self.xy[b][0] - ax, self.xy[b][1] - ay
                    t = min(1.0, max(0.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
                    offset = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
                    group = components[a]
                    if offset <= MAX_ACCESS_M and (group not in entries or offset < entries[group][0]):
                        p, q = self.points[a], self.points[b]
                        ll = (round(p[0] + t * (q[0] - p[0]), 9), round(p[1] + t * (q[1] - p[1]), 9))
                        entries[group] = offset, StreetEntry(a, b, forward, backward, t, ll, length)
        return entries

    def _route(self, origin, target, profile):
        starts, goals = self.snap(origin, profile), self.snap(target, profile)
        # Prefer the smallest total off-street access distance. Directed
        # reachability is still checked on each candidate network.
        groups = sorted(starts.keys() & goals.keys(), key=lambda g: (starts[g][0] + goals[g][0], g))
        for group in groups:
            path = self._search(origin, target, starts[group][1], goals[group][1], profile)
            if path:
                return path
        return None

    def _search(self, origin, target, start, goal, profile):
        # Interior points on the same segment need no intersection when
        # travelling in an allowed direction. Reverse trips may need a loop.
        if (start.a, start.b) == (goal.a, goal.b):
            direction = start.forward if goal.fraction > start.fraction else start.backward
            if start.fraction == goal.fraction or direction & profile:
                return self.geometry(origin, target, start, goal, [])
        ends = dict(goal.endpoints(profile, departing=False))
        finish_xy = self.project(goal.point)
        costs = dict(start.endpoints(profile, departing=True))
        parents = {}
        queue = [(cost + math.dist(self.xy[i], finish_xy), cost, i) for i, cost in costs.items()]
        heapq.heapify(queue)
        finish = -1  # virtual vertex on the destination segment
        while queue:
            _, cost, here = heapq.heappop(queue)
            if here == finish:
                break
            if cost > costs[here]:
                continue
            if here in ends:
                total = cost + ends[here]
                if total < costs.get(finish, math.inf):
                    costs[finish], parents[finish] = total, here
                    heapq.heappush(queue, (total, total, finish))
            for nxt, metres, allowed in self.edges[here]:
                new_cost = cost + metres
                if allowed & profile and new_cost < costs.get(nxt, math.inf):
                    costs[nxt], parents[nxt] = new_cost, here
                    h = math.dist(self.xy[nxt], finish_xy)
                    heapq.heappush(queue, (new_cost + h, new_cost, nxt))
        else:
            return None
        chain = [parents[finish]]
        while chain[-1] in parents:
            chain.append(parents[chain[-1]])
        return self.geometry(origin, target, start, goal, reversed(chain))

    def geometry(self, origin, target, start, goal, chain):
        # Include short entrance-to-street connectors in distance and replay.
        path = [[*origin, 0.0]]
        total = 0.0

        def append(point, edge=()):
            nonlocal total
            if tuple(point) != tuple(path[-1][:2]):
                total += math.dist(self.project(path[-1]), self.project(point))
                path.append([*point, round(total, 3), *edge])

        append(start.point)
        previous = None
        for i in chain:
            edge = (start.a, start.b) if previous is None else (previous, i)
            append(self.points[i], edge)
            previous = i
        append(goal.point, (goal.a, goal.b))
        append(target)
        return path


@lru_cache(maxsize=1)
def _load(path, signature):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return StreetGraph(json.load(f))


def graph_for(path):
    path = Path(path).resolve()
    stat = path.stat()
    return _load(path, (stat.st_mtime_ns, stat.st_size))


def plan_path(path, start, goal, mode):
    if not start or not goal:
        return None
    graph = graph_for(path)
    return graph.route((start["lng"], start["lat"]), (goal["lng"], goal["lat"]), PROFILES[mode])


def street_segments(path):
    """Stable undirected edge keys and lengths, excluding off-road connectors."""
    previous = 0
    for point in path:
        if len(point) == 5:
            a, b = sorted(point[3:])
            yield f"street-{a}||street-{b}", point[2] - previous
        previous = point[2]


def congestion_factor(path, factors):
    if not factors or not path[-1][2]:
        return 1.0
    extra = sum(length * (factors.get(edge, 1.0) - 1) for edge, length in street_segments(path))
    return 1.0 + extra / path[-1][2]
