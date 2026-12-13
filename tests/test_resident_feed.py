import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from gaworld.accounts.context import USER, WORLD
from gaworld.apps import dashboard_server
from gaworld.apps.routes import dispatch_get
from gaworld.kernel import build_kernel
from gaworld.memory.experience import load_agent_relationships
from gaworld.plugins import builtin_plugins, validate_runtime_config
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start
from gaworld.social import feed
from gaworld.social.feed_plugin import BROWSE, ResidentFeedPlugin
from gaworld.worlds import paths

POSTS = "/api/resident-feed/posts"
THREAD = "/api/resident-feed/thread"


def kernel(memory, llm, **overrides):
    config = {
        "resident_feed": {"enabled": True},
        "memory_dir": str(memory),
        "records": {"output_dir": str(memory / "records")},
        "random_seed": 33,
        **overrides,
    }
    sim = build_kernel(config, llm=llm, load_entry_points=False)
    sim.set_agents([{"id": i, "name": f"居民{i}", "personality": "热心邻里事务"} for i in (1, 2, 3)])
    next(p for p in builtin_plugins() if isinstance(p, ResidentFeedPlugin)).setup(sim)
    return sim


def coarse_day(day):
    return DayBoundary.coarse_chunk(chunk_end=day, chunk_days=1, period_end=True)


def take_step(sim, agent, action, **extra):
    sim.bus.emit(
        "on_agent_post_step",
        day=4,
        time_str="12:30",
        agent=agent,
        step={"activity": "休闲", "action": action, "reflection": "私下的担忧"},
        **extra,
    )


@pytest.mark.parametrize("coarse", [True, False])
def test_residents_see_thread_and_choose_independently(tmp_path, coarse):
    seen = []
    decisions = [
        {"action": "post", "body": "我在运河边看到了白鹭。"},
        {"action": "comment", "post_id": 1, "body": "我也看到了！"},
        {"action": "read"},
    ]

    def llm(prompt, *, task, agent_id):
        if task == "resident_feed_review":
            assert decisions[0]["body"] in prompt and "热心邻里事务" not in prompt
            return '{"publish":true}'
        assert task == "resident_feed"
        assert "桥头步道重新开放" in prompt and "热心邻里事务" in prompt
        assert "私下的担忧" not in prompt and "私人联系方式" not in prompt
        seen.append((agent_id, prompt))
        return json.dumps(decisions[len(seen) - 1])

    sim = kernel(tmp_path, llm)
    events = [
        {"scope": "city", "description": "桥头步道重新开放"},
        {"scope": "agent", "description": "私人联系方式"},
    ]
    logs = dict.fromkeys((1, 2, 3), "私下的担忧")
    edge = (
        DayBoundary.coarse_chunk(chunk_end=4, chunk_days=3, period_end=True)
        if coarse
        else DayBoundary.intra_day(4)
    )
    for run in (sim, kernel(tmp_path, llm)):
        emit_day_start(run.bus, edge.opening(), env_events=events)
        if not coarse:
            for agent in run.agents:
                take_step(run, agent, BROWSE, env_events=events)
            assert len(seen) == 3  # available before the day closes
        emit_day_end(run.bus, edge, daily_logs=logs)
        assert len(seen) == 3
    assert "运河边" in seen[1][1] and "我也看到了" in seen[2][1]
    with feed.open_feed(tmp_path / feed.FILENAME) as db:
        post = feed.timeline(db, 1)[0]
        assert post["time_str"] == (None if coarse else "12:30")
        assert (post["author_id"], post["comments"], post["readers"]) == (seen[0][0], 1, 2)
        assert feed.thread(db, post["id"], 0, 2)["replies"][0]["author_id"] == seen[1][0]


def test_failed_and_out_of_range_decisions_do_not_create_content(tmp_path):
    calls = iter(
        [
            RuntimeError("offline"),
            {"action": "comment", "post_id": 999, "body": "?"},
            {"action": "post", "body": " "},
        ]
    )

    def llm(*args, **kwargs):
        outcome = next(calls)
        if isinstance(outcome, Exception):
            raise outcome
        return json.dumps(outcome)

    sim = kernel(tmp_path, llm)
    emit_day_end(sim.bus, coarse_day(1))
    with feed.open_feed(tmp_path / feed.FILENAME) as db:
        assert not feed.timeline(db, 10)
        assert not db.execute("SELECT * FROM visits").fetchall()


def test_browsing_is_an_optional_daytime_action(tmp_path):
    calls = []

    def read(prompt, *, task, agent_id):
        assert task == "resident_feed" and "修自行车" in prompt
        calls.append(agent_id)
        return '{"action":"read"}'

    sim = kernel(tmp_path, read)
    agent = sim.agents[0]

    def options(activity, time_str="12:30"):
        return sim.bus.collect("action.candidates", agent=agent, day=4, time_str=time_str, activity=activity)

    assert BROWSE in options("午后休闲")
    assert not options("开会") and not options("睡觉") and not options("自由活动", "fast_forward")
    sim.bus.emit(
        "on_agent_post_step",
        agent=agent,
        day=4,
        time_str="11:30",
        step={"activity": "修自行车", "action": "换车闸"},
    )
    take_step(sim, agent, "看书")
    assert not calls
    take_step(sim, agent, BROWSE)
    assert not options("自由活动")
    take_step(sim, agent, BROWSE)
    emit_day_end(sim.bus, DayBoundary.intra_day(4))
    assert calls == [agent["id"]]
    with feed.open_feed(tmp_path / feed.FILENAME) as db:
        assert not feed.timeline(db, 10)


@pytest.mark.parametrize("review", ['{"publish":false}', "{}", '{"publish":"true"}', "offline"])
def test_private_or_unreviewed_originals_stay_unpublished(tmp_path, review):
    def llm(prompt, *, task, agent_id):
        if task == "resident_feed_review":
            assert "明天早点睡" in prompt and "热心邻里事务" not in prompt
            if review == "offline":
                raise OSError
            return review
        return '{"action":"post","body":"回家吃了饭。明天早点睡。大家呢？"}'

    sim = kernel(tmp_path, llm)
    take_step(sim, sim.agents[0], BROWSE)
    with feed.open_feed(tmp_path / feed.FILENAME) as db:
        assert not feed.timeline(db, 10)
        assert [tuple(r) for r in db.execute("SELECT action,body FROM visits")] == [("read", "")]


def test_model_can_continue_a_peers_comment_across_days(tmp_path):
    def decide(prompt, *, task, agent_id):
        if task == "resident_feed_review":
            return '{"publish":true}'
        assert task == "resident_feed" and "先核实再表态" in prompt
        visible = json.loads(prompt.split("可见讨论（含回复你的人）：", 1)[1].splitlines()[0])
        if agent_id == 1:
            return '{"action":"post","body":"有人想一起给图书馆捐几本大字书吗？"}'
        post = visible[0]
        parent = post["replies"][-1]["id"] if post["replies"] else None
        return json.dumps(
            {"action": "comment", "body": f"第{agent_id}次发言", "post_id": post["id"], "reply_to_id": parent}
        )

    sim = kernel(tmp_path, decide)
    for i in range(1, 5):
        sim.set_agents([{"id": i, "name": f"居民{i}", "values": "先核实再表态"}])
        emit_day_end(sim.bus, coarse_day(i))
    with feed.open_feed(tmp_path / feed.FILENAME) as db:
        replies = feed.thread(db, 1, 0, 10)["replies"]
        assert [r["reply_to"]["id"] if r["reply_to"] else None for r in replies] == [None, 2, 3]
        last = feed.thread(db, 1, 3, 1)["replies"][0]
        assert last["reply_to"]["name"] == "居民3" and last["reply_to"]["body"] == "第3次发言"


@pytest.mark.parametrize("tracking", [True, False])
def test_mutual_community_conversations_can_make_friends(tmp_path, tracking):
    turns = iter(
        [
            {"action": "post", "body": "图书馆后门的台阶能绕开吗？"},
            {"body": "东边有个坡。", "affinity": "positive"},
            {"body": "我推车走过，那个坡挺陡的。", "reply_to_id": 2, "affinity": "positive"},
            {"body": "是我记错了吗，你从哪边上去的？", "reply_to_id": 3, "affinity": "positive"},
            {"body": "靠车棚那边。", "reply_to_id": 4, "affinity": "positive"},
            {"body": "那咱们说的是两条路。", "reply_to_id": 5, "affinity": "positive"},
            # Answering an old remark twice cannot turn acquaintances into friends.
            {"body": "车棚我找着了。", "reply_to_id": 5, "affinity": "positive"},
            {"body": "对了，下回可以一起走一趟。", "reply_to_id": 6, "affinity": "positive"},
        ]
    )

    def llm(prompt, *, task, agent_id):
        if task == "resident_feed_review":
            return '{"publish":true}'
        return json.dumps({"action": "comment", "post_id": 1, **next(turns)}, ensure_ascii=False)

    sim = kernel(tmp_path, llm, human_realism={"dynamic_friendships": tracking})
    a, b, owner = sim.agents

    def speak(agent, day):
        emit_day_end(sim.bus, coarse_day(day), agents=[agent])

    speak(owner, 1)
    speak(a, 1)
    speak(b, 1)
    assert all(not x.get("social_neighbors") for x in sim.agents)
    speak(a, 2)
    speak(b, 2)
    speak(a, 3)
    speak(a, 4)
    if tracking:
        assert a["relationships"]["2"]["friendship_score"] == b["relationships"]["1"]["friendship_score"] == 2
    speak(b, 5)
    speak(b, 5)
    assert not owner.get("social_neighbors")
    if tracking:
        for left, right in ((a, b), (b, a)):
            edge = load_agent_relationships(left["id"], cfg=sim.config)[str(right["id"])]
            assert edge["role"] == "friend" and edge["tie_origin"] == "online_community"
            assert edge["last_encounter_day"] == 5 and left["social_neighbors"] == [right["id"]]
    else:
        assert not a.get("relationships") and not b.get("relationships")
    with feed.open_feed(tmp_path / feed.FILENAME) as db:
        assert len(feed.thread(db, 1, 0, 20)["replies"]) == 7
        assert db.execute("SELECT COUNT(*) FROM community_turns WHERE settled=1").fetchone()[0] == (
            4 if tracking else 0
        )


def test_recovery_persists_both_sides_without_double_credit(tmp_path, monkeypatch):
    from gaworld.social import feed_plugin

    sim = kernel(tmp_path, lambda *a, **k: '{"action":"read"}')
    left, right, _ = sim.agents
    with feed.open_feed(tmp_path / feed.FILENAME, write=True) as db:
        write_post(db, left["id"], 1)
        comment = {"action": "comment", "post_id": 1, "body": "方便说说吗？", "affinity": "positive"}
        assert feed.save_visit(db, 1, right, feed.visible_posts(db, 1), comment, track_contacts=True)
        assert feed.save_visit(
            db,
            2,
            left,
            feed.visible_posts(db, 2),
            {**comment, "reply_to_id": 2, "affinity": "neutral"},
            track_contacts=True,
        )
    save = feed_plugin.save_agent_relationships

    def fail_second(aid, relationships, cfg):
        if aid == right["id"]:
            raise OSError("interrupted")
        save(aid, relationships, cfg=cfg)

    with monkeypatch.context() as patch:
        patch.setattr(feed_plugin, "save_agent_relationships", fail_second)
        sim.bus.emit("on_day_end", day=2, coarse=False, period_end=True)
    restored = kernel(tmp_path, sim.llm)
    for agent in restored.agents:
        agent["relationships"] = load_agent_relationships(agent["id"], cfg=sim.config)
    emit_day_end(restored.bus, DayBoundary.intra_day(3))
    for aid, peer in ((1, 2), (2, 1)):
        edge = load_agent_relationships(aid, cfg=sim.config)[str(peer)]
        assert edge["role"] == "acquaintance" and edge["friendship_score"] == 0
        assert edge["last_encounter_day"] == 2
        assert edge["closeness"] == pytest.approx(0.37)


def test_async_replies_across_rosters_keep_the_original_recipient(tmp_path):
    def llm(*args, task, **kwargs):
        if task == "resident_feed_review":
            return '{"publish":true}'
        return '{"action":"comment","post_id":1,"reply_to_id":2,"affinity":"positive","body":"一起去吧。"}'

    sim = kernel(tmp_path, llm)
    left, right, _ = sim.agents
    with feed.open_feed(tmp_path / feed.FILENAME, write=True) as db:
        write_post(db, 1, 1)
        assert feed.save_visit(
            db,
            2,
            right,
            feed.visible_posts(db, 2),
            {"action": "comment", "post_id": 1, "body": "周末去走走？", "affinity": "positive"},
            track_contacts=True,
        )
    sim.set_agents([left])
    take_step(sim, left, BROWSE)
    assert list(sim.agents_by_id) == [1]
    assert load_agent_relationships(2, cfg=sim.config)["1"]["friendship_score"] == 1
    assert left["relationships"]["2"]["profile"]["name"] == right["name"]


def test_reader_edits_only_spoken_text_and_sees_the_addressed_comment(tmp_path):
    raw = "请确认通行的时间窗口。"
    calls = []

    def llm(prompt, *, task, agent_id):
        if task == "resident_feed_review":
            assert raw in prompt and "这儿晚上锁门。" in prompt
            assert "居民3" not in prompt
            calls.append(task)
            return '{"publish":true,"body":"晚上几点锁门？","post_id":999,"reply_to_id":1}'
        return json.dumps(
            {"action": "comment", "post_id": 1, "reply_to_id": 2, "body": raw, "affinity": "positive"}
        )

    sim = kernel(tmp_path, llm)
    with feed.open_feed(tmp_path / feed.FILENAME, write=True) as db:
        write_post(db, 1, 1)
        assert feed.save_visit(
            db,
            2,
            {"id": 2},
            feed.visible_posts(db, 2),
            {"action": "comment", "post_id": 1, "body": "这儿晚上锁门。"},
        )
    take_step(sim, sim.agents[2], BROWSE)
    assert calls == ["resident_feed_review"]
    with feed.open_feed(tmp_path / feed.FILENAME) as db:
        reply = feed.thread(db, 1, 0, 5)["replies"][-1]
        assert reply["body"] == "晚上几点锁门？" and reply["reply_to"]["id"] == 2
        assert "affinity" not in reply


def test_existing_threads_gain_links_only_for_new_direct_replies(tmp_path):
    path = tmp_path / feed.FILENAME
    original = {"action": "comment", "post_id": 1, "body": "能说说原因吗？"}
    with feed.open_feed(path, write=True) as db:
        write_post(db, 1, 1)
        assert feed.save_visit(db, 1, {"id": 2}, feed.visible_posts(db, 1), original)
        db.execute("DROP TABLE comment_replies")  # exact schema before threaded replies
    with feed.open_feed(path) as db:
        assert feed.thread(db, 1, 0, 10)["replies"][0]["reply_to"] is None
    with feed.open_feed(path, write=True) as db:
        write_post(db, 5, 2, "另一个话题")
        posts = feed.visible_posts(db, 2)
        for bad in (999, True, "2", 1):
            assert not feed.save_visit(db, 2, {"id": 3}, posts, {**original, "reply_to_id": bad})
        direct = {**original, "reply_to_id": 2, "body": "我的经历不一样。"}
        assert not feed.save_visit(db, 2, {"id": 2}, posts, direct)
        assert not feed.save_visit(db, 2, {"id": 3}, posts, {**direct, "post_id": 3})
        assert feed.save_visit(db, 2, {"id": 3}, posts, direct)
        assert not feed.save_visit(db, 2, {"id": 3}, posts, direct)
        assert feed.thread(db, 1, 0, 10)["post"]["comments"] == 2


def test_person_addressed_can_find_an_older_conversation(tmp_path):
    with feed.open_feed(tmp_path / feed.FILENAME, write=True) as db:
        write_post(db, 1, 1)
        comment = {"action": "comment", "post_id": 1, "body": "我有个问题。"}
        assert feed.save_visit(db, 1, {"id": 2}, feed.visible_posts(db, 1), comment)
        assert feed.save_visit(db, 2, {"id": 3}, feed.visible_posts(db, 2), {**comment, "reply_to_id": 2})
        for i in range(10, 18):
            assert feed.save_visit(db, 2, {"id": i}, feed.visible_posts(db, 2), comment)
        for i in range(20, 26):
            assert write_post(db, i, 2)
        assert all(p["id"] != 1 for p in feed.visible_posts(db, 3, viewer_id=4))
        shown = feed.visible_posts(db, 3, viewer_id=2)
        assert len(shown) == 5 and shown[0]["id"] == 1
        assert any(r["id"] == 3 and r["reply_to"]["author_id"] == 2 for r in shown[0]["replies"])
        assert feed.save_visit(db, 3, {"id": 2}, shown, {**comment, "reply_to_id": 3})
        assert all(p["id"] != 1 for p in feed.visible_posts(db, 4, viewer_id=2))


def test_enabled_boundaries_and_stateless_restarts(tmp_path):
    calls = []

    def post(*args, **kwargs):
        calls.append(kwargs["agent_id"])
        return '{"action":"read"}'

    off = kernel(tmp_path, post, resident_feed={"enabled": False})
    emit_day_end(off.bus, DayBoundary.intra_day(1))
    assert not (tmp_path / feed.FILENAME).exists()
    for _ in range(2):
        sim = kernel(tmp_path, post, stateful=False)
        sim.set_agents([{"id": i} for i in range(50)])
        emit_day_end(sim.bus, DayBoundary.coarse_chunk(chunk_end=1, chunk_days=1, period_end=False))
        assert len(calls) % 12 == 0
        emit_day_end(sim.bus, coarse_day(2))
        emit_day_end(sim.bus, coarse_day(2))
    assert len(calls) == 24 and len(set(calls)) == 12


@pytest.fixture
def worlds(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(paths, "DASHBOARD_CONFIG_PATH", str(tmp_path / "dashboard_config.json"))
    monkeypatch.delenv("GAWORLD_CONFIG_OVERRIDES", raising=False)
    return tmp_path


def write_post(db, resident, day, text="你好"):
    return feed.save_visit(
        db, day, {"id": resident, "name": f"居民{resident}"}, [], {"action": "post", "body": text}
    )


def test_same_ids_and_settings_are_scoped_to_active_world(worlds):
    user = USER.set({"id": 11, "role": "member"})
    world = WORLD.set({"id": "w000000a1", "owner_id": 11})
    try:
        dashboard_server._save_config_patch({"resident_feed": {"enabled": True}})
        memory = Path(paths.memory_base_dir())
        with feed.open_feed(memory / feed.FILENAME, write=True) as db:
            write_post(db, 1, 1, "第一世界")
        assert dispatch_get(POSTS, {})[0]["enabled"]
        assert dispatch_get(THREAD, {"id": ["1"]})[0]["post"]["body"] == "第一世界"
        WORLD.set({"id": "w000000b2", "owner_id": 12})
        page, code = dispatch_get(POSTS, {"world": ["w000000a1"]})
        assert code == 200 and not page["posts"] and not page["enabled"] and not page["can_configure"]
        assert dispatch_get(THREAD, {"id": ["1"], "world": ["w000000a1"]})[1] == 404
        assert dispatch_get(POSTS, {"scope": ["w000000a1"]})[1] == 409
        assert dispatch_get(THREAD, {"id": ["1"], "scope": ["w000000a1"]})[1] == 409
        assert not (Path(paths.memory_base_dir()) / feed.FILENAME).exists()
        with feed.open_feed(Path(paths.memory_base_dir()) / feed.FILENAME, write=True) as db:
            write_post(db, 1, 1, "另一个世界")
        assert dispatch_get(THREAD, {"id": ["1"]})[0]["post"]["body"] == "另一个世界"
    finally:
        WORLD.reset(world)
        USER.reset(user)


def test_paging_and_exposure_validation(worlds):
    with feed.open_feed(Path(paths.memory_base_dir()) / feed.FILENAME, write=True) as db:
        for i in range(1, 7):
            write_post(db, i, 1)
        posts = feed.visible_posts(db, 1)
        assert [p["id"] for p in posts] == [6, 5, 4, 3, 2]
        agent = {"id": 99}
        assert not feed.save_visit(db, 1, agent, posts, {"action": "comment", "post_id": 1, "body": "hidden"})
        for day in (1, 2):
            assert feed.save_visit(
                db, day, agent, posts, {"action": "comment", "post_id": 6, "body": str(day)}
            )
    page, _ = dispatch_get(POSTS, {"limit": ["2"]})
    assert [p["id"] for p in page["posts"]] == [6, 5]
    assert page["posts"][0]["readers"] == 1
    assert (
        dispatch_get(POSTS, {"before": [str(page["next_before"])], "limit": ["2"]})[0]["posts"][0]["id"] == 4
    )
    thread, _ = dispatch_get(THREAD, {"id": ["6"], "limit": ["1"]})
    assert thread["replies"][0]["body"] == "1"
    rest, _ = dispatch_get(THREAD, {"id": ["6"], "after": [str(thread["next_after"])]})
    assert rest["replies"][0]["body"] == "2" and rest["next_after"] is None
    for query in ({"limit": ["-1"]}, {"limit": ["101"]}, {"before": ["../x"]}, {"before": ["9" * 20]}):
        assert dispatch_get(POSTS, query)[1] == 400
    assert dispatch_get(THREAD, {})[1] == 400
    assert dispatch_get(THREAD, {"id": ["7"]})[1] == 404  # a comment is not a thread
    assert dispatch_get("/api/resident-feed/unknown", {})[1] == 404


def test_residents_never_read_a_later_day_or_another_clock(tmp_path):
    with feed.open_feed(tmp_path / feed.FILENAME, write=True) as db:
        write_post(db, 1, 1, "昨天")
        feed.save_visit(
            db,
            3,
            {"id": 2},
            feed.visible_posts(db, 3),
            {"action": "comment", "post_id": 1, "body": "明天的评论"},
        )
        write_post(db, 3, 3, "明天的帖子")
        feed.save_visit(db, 1, {"id": 1}, [], {"action": "post", "body": "另一次仿真"}, session="other")
        shown = feed.visible_posts(db, 2)
        assert [p["body"] for p in shown] == ["昨天"] and not shown[0]["replies"]
        assert [p["body"] for p in feed.visible_posts(db, 2, "other")] == ["另一次仿真"]


def test_old_world_reads_before_migration_and_new_visits_obey_tick_time(tmp_path):
    path = tmp_path / feed.FILENAME
    with feed.open_feed(path, write=True) as db:
        write_post(db, 1, 1, "原帖")
        db.execute("DROP VIEW feed_entries")
        db.execute("ALTER TABLE visits DROP COLUMN time_str")
    with feed.open_feed(path) as db:
        assert feed.thread(db, 1, 0, 1)["post"]["time_str"] is None
        assert "time_str" not in {r["name"] for r in db.execute("PRAGMA table_info(visits)")}
    with feed.open_feed(path, write=True) as db:
        visible = feed.visible_posts(db, 2, time_str="10:00")
        assert feed.save_visit(
            db, 2, {"id": 2}, visible, {"action": "comment", "post_id": 1, "body": "中午见"}, time_str="10:00"
        )
        write_post(db, 3, 2, "周期结束")
        earlier = feed.visible_posts(db, 2, time_str="09:30", viewer_id=1)
        assert [p["id"] for p in earlier] == [1] and not earlier[0]["replies"]
        arrived = feed.visible_posts(db, 2, time_str="10:00")[0]["replies"]
        assert [r["time_str"] for r in arrived] == ["10:00"]


def test_separate_node_stores_do_not_split_one_world():
    enabled = {"resident_feed": {"enabled": True}}
    validate_runtime_config({**enabled, "distributed": {"enabled": True, "local_agent_ids": []}})
    with pytest.raises(ValueError, match="共享存储"):
        validate_runtime_config({**enabled, "cluster": {"enabled": True}})
    with pytest.raises(ValueError, match="共享存储"):
        validate_runtime_config({**enabled, "distributed": {"enabled": True, "local_agent_ids": [1]}})


def test_concurrent_retries_commit_a_single_post(tmp_path):
    def submit(_):
        with feed.open_feed(tmp_path / feed.FILENAME, write=True) as db:
            return write_post(db, 31, 2)

    with ThreadPoolExecutor(max_workers=4) as workers:
        results = list(workers.map(submit, range(4)))
    assert results.count(True) == 1


def test_console_timeline_and_thread(tmp_path, monkeypatch):
    import threading
    from http.server import ThreadingHTTPServer

    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(paths, "DASHBOARD_CONFIG_PATH", str(tmp_path / "dashboard_config.json"))
    monkeypatch.setenv("GAWORLD_CONFIG_OVERRIDES", json.dumps({"memory_dir": str(tmp_path)}))
    monkeypatch.delenv("GAWORLD_DASHBOARD_TOKEN", raising=False)
    monkeypatch.setattr(dashboard_server.accounts, "enabled_store", lambda root: None)
    with feed.open_feed(tmp_path / feed.FILENAME, write=True) as db:
        write_post(db, 1, 1, "今天看到了白鹭。")
        feed.save_visit(
            db,
            1,
            {"id": 2, "name": "阿丁"},
            feed.visible_posts(db, 1),
            {"action": "comment", "post_id": 1, "body": "在哪座桥旁？"},
            time_str="12:30",
        )
        feed.save_visit(
            db,
            2,
            {"id": 1, "name": "阿青"},
            feed.visible_posts(db, 2),
            {"action": "comment", "post_id": 1, "reply_to_id": 2, "body": "就在拱宸桥旁。"},
        )
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), dashboard_server.DashboardHandler) as server,
        pw.sync_playwright() as driver,
    ):
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            try:
                browser = driver.chromium.launch()
            except pw.Error as exc:
                pytest.skip(f"Chromium unavailable: {exc}")
            with browser:
                page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
                page.goto(f"http://127.0.0.1:{server.server_port}/console#resident-feed")
                view = page.frame_locator("iframe[title=resident-feed]")
                pw.expect(view.get_by_role("heading", name="线上社区")).to_be_visible()
                pw.expect(view.locator("article")).to_contain_text("今天看到了白鹭。")
                view.get_by_role("button", name="评论 (2)").click()
                pw.expect(view.locator("#comment-2")).to_contain_text("在哪座桥旁？")
                pw.expect(view.locator("#comment-2")).to_contain_text("12:30")
                pw.expect(view.locator("#comment-3")).to_contain_text("就在拱宸桥旁。")
                target = view.locator("#comment-3 .reply-target")
                pw.expect(target).to_contain_text("回复 阿丁")
                target.click()
                pw.expect(view.locator("#comment-2")).to_be_focused()
                view.locator("#back").click()
                pw.expect(view.locator(".reply")).to_have_count(0)
                view.locator("#toggle").click()
                pw.expect(view.locator("#setting")).to_have_text("下次仿真已启用")
                page.reload()
                pw.expect(view.locator("#setting")).to_have_text("下次仿真已启用")
                assert view.locator("body").evaluate("b => b.scrollWidth <= innerWidth")
        finally:
            server.shutdown()
            worker.join()
