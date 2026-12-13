"""University and TV use the selected world's live queue even without persistent organizations."""

import pytest

from gaworld.accounts.context import WORLD
from gaworld.apps import world_paths
from gaworld.kernel import build_kernel, remote
from gaworld.plugins import builtin_plugins
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start
from tests import test_worlds


@pytest.fixture
def dashboard(monkeypatch):
    """Use the real dashboard, users and cookies with an isolated runtime directory."""
    monkeypatch.delenv("GAWORLD_CONFIG_OVERRIDES", raising=False)
    server = test_worlds.WorldsHttpTest()
    server.setUp()
    try:
        with monkeypatch.context() as sandbox:
            sandbox.chdir(server.tmp.name)
            # The memory module normally binds its vector database at process startup.
            sandbox.setattr("gaworld.memory.store.append_memory_record", lambda *args, **kwargs: True)
            world_paths.atomic_write_json(
                server.global_config,
                {
                    "organizations": {"enabled": False},
                    "calendar": {"start_date": "2025-09-01"},
                    "education": {"students": {"1": {"choices": ["nursing"], "manual_report": True}}},
                    "media": {"enabled": False},
                },
            )
            yield server
    finally:
        server.tearDown()


def test_check_in_and_broadcast_share_a_live_world_only(dashboard):
    owner = dashboard._login("小王")
    viewer = dashboard._login("小李")
    world_id, current = dashboard._new_world(owner, "开学日")
    _, other = dashboard._new_world(owner, "对照世界")

    def request(path, payload=None, *, user=owner, cookie=current, expected=200):
        method = "GET" if payload is None else "POST"
        response, data = dashboard._req(method, path, payload, cookies=[user, cookie])
        assert response.status == expected, (path, data)
        return data

    assert not request("/api/organizations")["enabled"]
    request("/api/config", {"education": {"enabled": True}, "media": {"enabled": True}})
    request(f"/api/worlds/{world_id}/visibility", {"visibility": "class"})
    token = WORLD.set(dashboard.store.get_world(world_id))
    try:
        config = world_paths.effective_config()
    finally:
        WORLD.reset(token)
    sim = build_kernel(config, load_entry_points=False)
    sim.set_agents([{"id": 1, "name": "甲", "education": "高中/中专", "student_status": "非在读"}])
    for plugin in builtin_plugins():
        if plugin.id in {"organizations", "education", "media"}:
            plugin.setup(sim)
    sim.bus.emit("on_simulation_start", agents=sim.agents, day=1)
    sim.clock.start_day(1)
    boundary = DayBoundary.intra_day(1)
    emit_day_start(sim.bus, boundary, agents=sim.agents)
    remote.publish(sim)
    try:
        program = "/api/education/schools?view=university&program=nursing"
        assert request(program)["roster"][0]["status"] == "offered"
        queue = request("/api/interventions")
        assert queue["running"] and {"education.change", "media.publish"} <= set(queue["registered"])
        assert queue["can_write"] and not request("/api/interventions", user=viewer)["can_write"]
        check_in = {"resident_id": 1, "action": "report"}
        bulletin = {"outlet": "city_tv", "title": "新生报到", "broadcast": True}
        assert request(program, user=viewer)["roster"][0]["status"] == "offered"
        request("/api/interventions/education.change", check_in, user=viewer, expected=403)
        request("/api/media/publish", bulletin, user=viewer, expected=403)
        report = request("/api/interventions/education.change", check_in, expected=202)
        news = request("/api/media/publish", bulletin, expected=202)
        assert {item["id"] for item in request("/api/interventions")["pending"]} == {report["id"], news["id"]}
        assert not request("/api/interventions", cookie=other)["running"]
        request("/api/interventions/" + report["id"], cookie=other, expected=404)
        sim.clock.advance("08:00", 0)
        assert remote.drain(sim) == 2
        for item in (report, news):
            assert request("/api/interventions/" + item["id"])["status"] == "applied"
        sim.bus.collect("perception.compose", agent=sim.agents[0], day=1, time_str="08:00")
        emit_day_end(sim.bus, boundary, agents=sim.agents)
    finally:
        remote.close(sim)
        sim.recorder.close()

    assert request(program)["roster"][0]["status"] == "active"
    messages = "/api/media/messages?outlet_id=city_tv"
    (message,) = request(messages)["messages"]
    assert message["title"] == "新生报到" and message["stats"]["reached"] == 1
    reads = "/api/media/reads?message_id=" + message["id"]
    assert request(reads)["reads"][0]["agent_id"] == 1
    assert request(program, cookie=other)["preview"]
    assert not request(messages, cookie=other)["messages"]
    assert not request(reads, cookie=other)["reads"]
