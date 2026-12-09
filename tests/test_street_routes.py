import gzip
import json

import pytest

from gaworld.plugins import validate_runtime_config
from gaworld.settings import CONFIG
from gaworld.world.city_map import estimate_travel_minutes, load_city_map_for_mode
from gaworld.world.location import move_agent


@pytest.fixture
def street_map(tmp_path, monkeypatch):
    path = tmp_path / "town.geojson"
    points = [[120, 30], [120, 30.01], [120.002, 30.01], [120.002, 30], [121, 31]]
    path.write_text(
        json.dumps(
            {
                "nodes": [
                    {"name": name, "lng": points[i][0], "lat": points[i][1]}
                    for name, i in [("Home", 0), ("Work", 3), ("Island", 4)]
                ]
            }
        )
    )
    with gzip.open(path.with_suffix(".streets.json.gz"), "wt") as f:
        json.dump({"version": 1, "points": points, "ways": [[7, 7, [0, 1, 2, 3]]]}, f)
    monkeypatch.setitem(CONFIG, "map_mode", "real")
    monkeypatch.setitem(CONFIG, "real_map_path", str(path))
    monkeypatch.setitem(CONFIG, "real_routes", True)
    return load_city_map_for_mode("")


def test_route_timing_and_replay_use_same_detour(street_map):
    agent = {"locations": {"home": "Home", "current": "Home", "workplace": "Work"}}

    def move(time):
        return move_agent(agent, "Work", "commute", time, 60, street_map)

    travel = move("10:00")["travel"]
    assert travel["status"] == "departed"
    assert 2.4 < travel["distance_km"] < 2.43
    assert travel["minutes"] == estimate_travel_minutes("walk", travel["distance_km"])
    shape = travel["street_path"]
    assert [p[:2] for p in shape] == [[120, 30], [120, 30.01], [120.002, 30.01], [120.002, 30]]
    assert shape[-1][2] / 1000 == pytest.approx(travel["distance_km"], abs=0.001)
    assert travel["progress"] == 0
    during = move("10:10")["travel"]
    assert during["street_path"] == shape
    assert during["progress"] == pytest.approx(10 / travel["minutes"])
    arrival = move(agent["locations"]["arrival_time"])
    assert arrival["resolved_location"] == "Work"
    assert arrival["travel"]["street_path"] == shape
    assert agent["locations"]["commute_route"]["avg_minutes"] == travel["minutes"]


def test_unreachable_trip_stays_at_origin(street_map):
    agent = {"locations": {"current": "Home"}}
    movement = move_agent(agent, "Island", "visit", "10:00", 5, street_map)
    assert movement["travel"]["status"] == "unreachable"
    assert movement["resolved_location"] == agent["locations"]["current"] == "Home"
    assert not agent["locations"].get("in_transit")


def test_missing_streets_rejected_before_launch(tmp_path):
    with pytest.raises(ValueError, match="路网"):
        validate_runtime_config(
            {"real_routes": True, "map_mode": "real", "real_map_path": str(tmp_path / "map.geojson")}
        )


def test_entrances_snap_to_middle_of_long_oneway_segment():
    from gaworld.world.street_routes import BIKE, DRIVE, WALK, StreetGraph

    graph = StreetGraph({"version": 1, "points": [[120, 30], [120.02, 30]], "ways": [[7, WALK, [0, 1]]]})
    a, b = (120.009, 30.0001), (120.011, 30.0001)
    path = graph.route(a, b, DRIVE)
    assert path is not None
    assert 210 < path[-1][2] < 220
    assert len(path) == 4
    assert graph.route(b, a, DRIVE) is None
    assert graph.route(b, a, BIKE) is None
    assert graph.route(b, a, WALK) is not None


def test_road_access_rules():
    from gaworld.city.prepare_streets import access_masks
    from gaworld.world.street_routes import BIKE, DRIVE, WALK

    assert access_masks({"highway": "motorway"}) == (DRIVE, 0)
    assert access_masks({"highway": "residential", "oneway": "-1"}) == (WALK, WALK | BIKE | DRIVE)
    assert access_masks({"highway": "path", "access": "private", "foot": "yes"}) == (WALK, WALK)
    assert access_masks({"highway": "construction"}) == (0, 0)
    assert access_masks({"highway": "footway", "access": "yes"}) == (WALK, WALK)
    assert access_masks({"highway": "motorway", "access": "yes"}) == (DRIVE, 0)
    assert access_masks({"highway": "residential", "oneway": "yes", "oneway:bicycle": "no"}) == (
        WALK | BIKE | DRIVE,
        WALK | BIKE,
    )


def test_next_leg_starts_on_arrival_tick(street_map):
    agent = {"locations": {"current": "Home", "home": "Home", "workplace": "Work"}}
    first = move_agent(agent, "Work", "", "10:00", 60, street_map)["travel"]
    back = move_agent(agent, "Home", "", "11:00", 60, street_map)
    assert back["resolved_location"] == "Work"
    assert back["target_location"] == "Home"
    assert back["travel"]["status"] == "departed"
    assert back["travel"]["completed_street_path"] == first["street_path"]


def test_nearby_public_street_serves_place_beside_disconnected_spur():
    from gaworld.world.street_routes import WALK, StreetGraph

    graph = StreetGraph(
        {
            "version": 1,
            "points": [[120, 30], [120.01, 30], [120.01, 30.0005], [120.012, 30.0005]],
            "ways": [[7, 7, [0, 1]], [1, 1, [2, 3]]],
        }
    )
    path = graph.route((120, 30), (120.01, 30.00051), WALK)
    assert path is not None
    assert path[-2][:2] == [120.01, 30]


def test_congestion_uses_traversed_streets(street_map):
    from gaworld.world.city_map import travel_plan
    from gaworld.world.traffic import accumulate_travel

    free = travel_plan({}, street_map, "Home", "Work")
    flows = {}
    accumulate_travel(flows, {**free, "mode": "car", "status": "departed"})
    assert set(flows) == {"street-0||street-1", "street-1||street-2", "street-2||street-3"}
    street_map.setdefault("runtime", {})["edge_congestion"] = dict.fromkeys(flows, 2.0)
    busy = travel_plan({}, street_map, "Home", "Work")
    assert busy["travel_minutes"] == 2 * free["travel_minutes"]


def test_next_day_at_same_clock_time_has_completed_trip(street_map):
    agent = {"locations": {"current": "Home"}}
    move_agent(agent, "Work", "commute", "10:00", 60, street_map, day=3)
    reached = move_agent(agent, "Work", "work", "10:00", 60, street_map, day=4)
    assert reached["just_arrived"]
    assert reached["resolved_location"] == "Work"


def test_shipped_network_is_available_from_another_working_directory(tmp_path, monkeypatch):
    from gaworld.world.street_routes import ready

    monkeypatch.chdir(tmp_path)
    assert ready({"map_mode": "real", "real_map_path": "data/hangzhou_real.geojson"})


def test_old_checkpoint_replans_on_first_street_tick(street_map):
    agent = {
        "locations": {
            "current": "Home",
            "destination": "Work",
            "in_transit": True,
            "arrival_time": "10:01",
            "travel_route": ["Home", "Work"],
        }
    }
    travel = move_agent(agent, "Island", "", "10:00", 60, street_map)["travel"]
    assert travel["status"] == "departed"
    assert travel["route"] == ["Home", "Work"]
    assert travel["street_path"][-1][2] > 2400
    assert agent["locations"]["arrival_time"] != "10:01"


def test_dashboard_and_cli_switch_are_opt_in():
    import generative_city_sim as cli
    from gaworld.apps.dashboard_server import _sanitize_config_patch
    from gaworld.settings.defaults import build_default_config

    parser = cli._build_arg_parser()
    assert not parser.parse_args(["run"]).real_routes
    assert parser.parse_args(["run", "--real-routes"]).real_routes
    assert not build_default_config()["real_routes"]
    assert _sanitize_config_patch({"real_routes": True})["real_routes"] is True
    assert _sanitize_config_patch({"real_routes": False})["real_routes"] is False
    with pytest.raises(ValueError):
        _sanitize_config_patch({"real_routes": "false"})
    with pytest.raises(ValueError, match="快进"):
        validate_runtime_config({"real_routes": True, "long_run": {"enabled": True}})


def test_prepare_reads_osm_node_identity_and_round_trips(tmp_path):
    pytest.importorskip("osmium")
    from gaworld.city.prepare_streets import prepare
    from gaworld.world.street_routes import DRIVE, graph_for

    xml = tmp_path / "fixture.osm"
    xml.write_text("""<osm version="0.6">
    <node id="1" lat="30" lon="120"/><node id="2" lat="30.01" lon="120"/>
    <node id="3" lat="30.01" lon="120.01"/>
    <way id="50"><nd ref="1"/><nd ref="2"/><nd ref="3"/>
    <tag k="highway" v="residential"/><tag k="oneway" v="yes"/></way></osm>""")
    city = tmp_path / "map.geojson"
    city.write_text(json.dumps({"features": [{"geometry": {"type": "Point", "coordinates": [120, 30]}}]}))
    dest, n, ways = prepare(city, xml)
    assert (n, ways) == (3, 1)
    graph = graph_for(dest)
    assert graph.route((120, 30), (120.01, 30.01), DRIVE)[1][:2] == [120, 30.01]
    assert graph.route((120.01, 30.01), (120, 30), DRIVE) is None
