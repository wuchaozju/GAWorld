"""Extract an offline navigation graph around the places in a GAWorld city map.

Run python -m gaworld.city.prepare_streets MAP.geojson REGION.osm.pbf.
Only the preparation machine needs the optional osmium Python package.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from gaworld.world.street_routes import BIKE, DRIVE, WALK, streets_path

PUBLIC_ROADS = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "unclassified",
    "residential",
    "motorway_link",
    "trunk_link",
    "primary_link",
    "secondary_link",
    "tertiary_link",
    "living_street",
    "service",
    "road",
    "pedestrian",
    "footway",
    "path",
    "steps",
    "cycleway",
    "track",
}


def access_masks(tags):
    highway = tags.get("highway")
    if highway not in PUBLIC_ROADS or tags.get("area") == "yes":
        return 0, 0
    motorway = highway.startswith(("motorway", "trunk")) or tags.get("motorroad") == "yes"
    path = highway in {"pedestrian", "footway", "path", "steps", "cycleway", "track"}
    forward = backward = 0
    oneway = tags.get(
        "oneway", "yes" if highway.startswith("motorway") or tags.get("junction") == "roundabout" else "no"
    )
    for bit, keys, default, direction in [
        (WALK, ("foot",), not motorway and highway != "cycleway", tags.get("oneway:foot", "no")),
        (
            BIKE,
            ("bicycle", "vehicle"),
            not motorway and highway not in {"steps", "footway", "pedestrian"},
            tags.get("oneway:bicycle", oneway),
        ),
        (
            DRIVE,
            ("motorcar", "motor_vehicle", "vehicle"),
            not path,
            tags.get("oneway:motorcar", tags.get("oneway:motor_vehicle", oneway)),
        ),
    ]:
        access = next((tags[k] for k in keys if k in tags), None)
        permitted = {"yes", "designated", "permissive", "official"}
        # General public access still respects the mode implied by the road
        # class. Only a specific mode tag can open a footway to a vehicle.
        allowed = (
            default and tags.get("access", "yes") in permitted if access is None else access in permitted
        )
        if allowed:
            if direction != "-1":
                forward |= bit
            if direction not in {"yes", "true", "1"}:
                backward |= bit
    return forward, backward


def prepare(map_path: Path, pbf: Path):
    import osmium

    with map_path.open(encoding="utf-8") as f:
        city = json.load(f)
    if "features" in city:
        coords = [
            f["geometry"]["coordinates"][:2] for f in city["features"] if f["geometry"]["type"] == "Point"
        ]
    else:
        coords = [(node["lng"], node["lat"]) for node in city.get("nodes", [])]
    if not coords:
        raise ValueError("The city map needs at least one place with longitude and latitude")
    lngs, lats = zip(*coords, strict=True)
    west, east = min(lngs) - 0.02, max(lngs) + 0.02
    south, north = min(lats) - 0.02, max(lats) + 0.02
    points, ways, indices = [], [], {}

    class Extract(osmium.SimpleHandler):
        def way(self, way):
            if "highway" not in way.tags:
                return
            forward, backward = access_masks(dict(way.tags))
            if not (forward or backward):
                return
            segment = []
            for node in way.nodes:
                loc = node.location
                if loc.valid() and west <= loc.lon <= east and south <= loc.lat <= north:
                    if node.ref not in indices:
                        indices[node.ref] = len(points)
                        points.append([loc.lon, loc.lat])
                    segment.append(indices[node.ref])
                else:
                    if len(segment) > 1:
                        ways.append([forward, backward, segment])
                    segment = []
            if len(segment) > 1:
                ways.append([forward, backward, segment])

    Extract().apply_file(str(pbf), locations=True)
    if not ways:
        raise ValueError("No navigable streets in the city bounds")
    data = {
        "version": 1,
        "source": pbf.name,
        "attribution": "© OpenStreetMap contributors, ODbL 1.0",
        "points": points,
        "ways": ways,
    }
    dest = streets_path(map_path)
    with NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        try:
            with gzip.GzipFile(filename="", fileobj=tmp, mode="wb", mtime=0) as compressed:
                compressed.write(json.dumps(data, separators=(",", ":")).encode())
            tmp.close()
            os.chmod(tmp.name, 0o644)
            os.replace(tmp.name, dest)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return dest, len(points), len(ways)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map", type=Path)
    parser.add_argument("pbf", type=Path)
    args = parser.parse_args()
    try:
        dest, points, ways = prepare(args.map, args.pbf)
    except ImportError as exc:
        parser.exit(2, f"{exc}. Install the preparation dependency with python -m pip install osmium\n")
    print(f"{dest}: {points} nodes, {ways} ways")


if __name__ == "__main__":
    main()
