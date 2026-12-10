from copy import deepcopy
from unittest.mock import patch

import pytest

from gaworld.behavior.dynamic import generate_social_interrupts
from gaworld.collaboration.relationships import merge_persisted_agent_edges
from gaworld.kernel import build_kernel
from gaworld.memory.experience import load_agent_intentions, load_agent_relationships
from gaworld.plugins import builtin_plugins
from gaworld.sim.longrun import _tie_candidates_text
from gaworld.sim.period import DayBoundary, settle_digest


def resident(aid):
    return {
        "id": aid,
        "name": f"居民{aid}",
        "locations": {"current": "公园"},
        "state": {"social_need": 0.9},
        "social_neighbors": [],
        "relationships": {},
    }


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = {"stateful": True, "memory_dir": str(tmp_path), "human_realism": {"enabled": True}}
    ctx = build_kernel(cfg, load_entry_points=False)
    ctx.set_agents([resident(1), resident(2)])
    plugin = next((p for p in builtin_plugins() if p.id == "dynamic_friendships"), None)
    assert plugin is not None
    plugin.setup(ctx)
    return ctx


def meet(ctx, day, reflection="开心", actor=1, override=None, selected=True):
    source, peer = ctx.agents_by_id[actor], ctx.agents_by_id[3 - actor]
    activity = f"和{peer['name']}打招呼聊几句"
    interrupt = {
        "source": "social",
        "kind": "encounter",
        "activity": activity,
        "extra": {"other_agent_id": peer["id"]},
    }
    result = {"interrupt": interrupt if selected else None, "social_encounters": [interrupt]}
    errors = ctx.bus.emit(
        "on_agent_post_step",
        day=day,
        time_str="11:00",
        agent=source,
        agents_by_id=ctx.agents_by_id,
        step={
            "_transient_thought": {"dynamic_result": result},
            "_effective_activity": override or activity,
            "_refl_text": reflection,
        },
    )
    assert not errors


def test_strangers_can_choose_to_introduce_themselves():
    left, right = resident(1), resident(2)
    with patch("gaworld.behavior.dynamic.random.random", return_value=0):
        candidates = generate_social_interrupts(left, [right], "11:00", introductions=True)
    assert [(c.kind, c.extra["other_agent_id"]) for c in candidates] == [("encounter", 2)]
    assert left["relationships"] == {}


def test_only_completed_meetings_change_the_network(world):
    left, right = world.agents
    meet(world, 1, selected=False)
    meet(world, 1, override="回家")
    right["locations"]["current"] = "家"
    meet(world, 1)
    assert left["relationships"] == right["relationships"] == {}


def test_friendship_lifecycle_and_restore(world):
    left, right = world.agents
    meet(world, 1)
    assert (left["social_neighbors"], right["social_neighbors"]) == ([2], [1])
    assert left["relationships"]["2"]["role"] == right["relationships"]["1"]["role"] == "acquaintance"
    first_records = deepcopy([a["relationships"] for a in world.agents])
    meet(world, 1, actor=2)
    assert [a["relationships"] for a in world.agents] == first_records
    meet(world, 2)
    meet(world, 3)
    assert left["relationships"]["2"]["role"] == right["relationships"]["1"]["role"] == "friend"
    meet(world, 4, "争执")
    meet(world, 5, "争执", actor=2)
    assert left["relationships"]["2"]["role"] == "acquaintance"
    assert world.bus.emit("on_day_end", agents=world.agents, day=35, period_end=True) == []
    for agent, peer in ((left, right), (right, left)):
        assert agent["social_neighbors"] == []
        agent["relationships"] = load_agent_relationships(agent["id"], cfg=world.config)
        assert agent["relationships"][str(peer["id"])]["dormant"]
        agent["social_neighbors"] = [peer["id"]]
    merge_persisted_agent_edges(world.agents)
    assert left["social_neighbors"] == right["social_neighbors"] == []
    meet(world, 36)
    assert left["social_neighbors"] == [2] and right["social_neighbors"] == [1]
    assert not left["relationships"]["2"].get("dormant")


def test_structural_and_offscreen_relationships_survive(world):
    left, right = world.agents
    left["relationships"] = {"2": {"role": "parent"}, "g_old": {"role": "friend", "kind": "ghost"}}
    right["relationships"] = {"1": {"role": "child"}}
    for day in range(1, 4):
        meet(world, day)
    world.bus.emit("on_day_end", agents=world.agents, day=50, period_end=True)
    assert left["relationships"]["2"]["role"] == "parent"
    assert right["relationships"]["1"]["role"] == "child"
    assert left["relationships"]["g_old"] == {"role": "friend", "kind": "ghost"}
    assert left["social_neighbors"] == [2] and right["social_neighbors"] == [1]


def test_coarse_step_forms_mutual_friendships_and_reconnects(world):
    left, right = world.agents
    boundary = DayBoundary.coarse_chunk(chunk_end=30, chunk_days=30, period_end=True)
    digest = {
        "new_ties": [{"neighbor": "2", "role": "friend"}, {"neighbor": 99}, {"neighbor": 1}],
        "intentions": {"priorities": ["约朋友散步"]},
    }
    settle_digest(
        left,
        digest,
        boundary=boundary,
        unit="month",
        config=world.config,
        realism_cfg={},
        agents_by_id=world.agents_by_id,
        stateful=True,
        jitter=False,
    )
    assert (left["social_neighbors"], right["social_neighbors"]) == ([2], [1])
    assert load_agent_relationships(2, cfg=world.config)["1"]["role"] == "friend"
    assert load_agent_intentions(1, cfg=world.config) == {"priorities": ["约朋友散步"], "day": 30}
    assert load_agent_intentions(1) == {}
    world.bus.emit("on_day_end", agents=world.agents, day=60, period_end=True)
    assert _tie_candidates_text(left, world.agents_by_id)[1] == {"2"}
    settle_digest(
        left,
        digest,
        boundary=DayBoundary.intra_day(61),
        unit="day",
        config=world.config,
        realism_cfg={},
        agents_by_id=world.agents_by_id,
        jitter=False,
    )
    assert (left["social_neighbors"], right["social_neighbors"]) == ([2], [1])


def test_day_brief_can_introduce_and_follow_up(world):
    from gaworld.sim.longrun import simulate_agent_day

    left, right = world.agents

    def brief(prompt, **_kwargs):
        assert "new_ties" in prompt and "居民2(#2" in prompt
        return (
            '{"brief":"在公园认识了居民2","new_ties":[{"neighbor":2,"role":"acquaintance"},{"neighbor":99}]}'
        )

    digest = simulate_agent_day(
        left,
        day=1,
        day_desc="",
        base_schedule=[],
        agents_by_id=world.agents_by_id,
        config=world.config,
        llm_fn=brief,
    )
    assert [t["neighbor"] for t in digest["new_ties"]] == ["2"]
    for day in range(1, 5):
        left["current_day"] = right["current_day"] = day
        right_digest = {"social": [{"neighbor": 2, "signal": "positive"}]}
        settle_digest(
            left,
            digest if day == 1 else right_digest,
            boundary=DayBoundary.intra_day(day),
            unit="day",
            config=world.config,
            agents_by_id=world.agents_by_id,
            realism_cfg={},
            jitter=False,
        )
    assert left["relationships"]["2"]["role"] == right["relationships"]["1"]["role"] == "friend"


def test_retirement_is_visible_in_dashboard_graph(world):
    from gaworld.apps.analytics import social

    meet(world, 1)
    world.bus.emit("on_day_end", agents=world.agents, day=31, period_end=True)
    graph = social(world.config["memory_dir"])
    assert {n["id"] for n in graph["nodes"]} == {"1", "2"}
    assert graph["links"] == []


def test_dormant_ties_keep_history_without_using_active_network_capacity(world):
    from gaworld.social.network import enforce_dunbar

    agent = world.agents[0]
    agent["relationships"] = {
        "2": {"kind": "agent", "role": "acquaintance", "dormant": True},
        "g_friend": {"kind": "ghost", "role": "friend"},
    }
    enforce_dunbar(agent, {"weak": 1})
    assert set(agent["relationships"]) == {"2", "g_friend"}
    assert agent["relationships"]["g_friend"]["dunbar_tier"] == "inner"


def test_social_graph_plot_reads_the_runtime_neighbor_list(world, tmp_path):
    from gaworld.sim import _plots

    left, right = world.agents
    meet(world, 1)
    with patch.object(_plots.nx, "draw_networkx_edges") as draw:
        _plots.visualize_social_network(world.agents, output_dir=tmp_path)
        assert set(draw.call_args.args[0].edges) == {(left["id"], right["id"])}
    assert (tmp_path / "social_network.png").stat().st_size > 0


def test_no_simulated_contact_when_dynamic_friendships_disabled():
    cfg = {"human_realism": {"enabled": True, "dynamic_friendships": False}}
    ctx = build_kernel(cfg, load_entry_points=False)
    ctx.set_agents([resident(1), resident(2)])
    plugin = next(p for p in builtin_plugins() if p.id == "dynamic_friendships")
    plugin.setup(ctx)
    meet(ctx, 1)
    assert all(not a["social_neighbors"] for a in ctx.agents)


def test_dynamic_behavior_feeds_new_contacts_into_next_social_context(world):
    from gaworld.behavior.plugin import DynamicBehaviorPlugin
    from gaworld.sim._cognition import get_social_context

    left, right = world.agents
    DynamicBehaviorPlugin().setup(world)
    with patch("gaworld.behavior.dynamic.random.random", return_value=0.05):
        thought = world.bus.filter(
            "interrupts.compose",
            None,
            agent=left,
            day=1,
            time_str="11:00",
            step={"scheduled_activity": "散步"},
        )
    interrupt = thought["dynamic_result"]["interrupt"]
    assert interrupt["kind"] == "encounter"
    step = {"_transient_thought": thought, "_effective_activity": interrupt["activity"], "_refl_text": "开心"}
    assert not world.bus.emit(
        "on_agent_post_step", agent=left, day=1, agents_by_id=world.agents_by_id, step=step
    )
    assert left["name"] in get_social_context(right, world.agents_by_id)
    assert right["name"] in get_social_context(left, world.agents_by_id)
