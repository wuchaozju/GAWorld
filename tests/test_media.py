"""Tests for the public-media layer (``gaworld/media``).

Covers, bottom up:

1. the schema — an outlet and a message, their validation and round trips;
2. the outlet registry — the packaged four, configuration overrides, and a
   malformed entry being skipped rather than taking the press off the air;
3. reach — who reads which medium, what makes them notice a headline, and
   what a headline does to their state (sign, scaling, caps);
4. the daily digest — a day's city events classified into a broadcast;
5. the plugin — publishing, delivery through ``perception.compose``, the
   memory row, the state change, the daily reach record, and the disabled
   configuration.

No network, no model call: the digest is deterministic by construction.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gaworld.kernel import build_kernel
from gaworld.media import digest, outlets, reach
from gaworld.media.plugin import MediaPlugin
from gaworld.media.schema import Message, Outlet


def _agent(agent_id=1, *, age=35, job="工程师", state=None, **kw):
    agent = {
        "id": agent_id,
        "name": f"居民{agent_id}",
        "age": age,
        "job": job,
        "education": "本科",
        "employment": "employed",
        "state": {
            "emotion": 0.5,
            "stress": 0.5,
            "econ_security": 0.5,
            "city_identity": 0.5,
            "policy_sensitivity": 0.5,
            "platform_dependence": 0.5,
            "risk_preference": 0.45,
            "voice_propensity": 0.45,
            "mobility_intent": 0.45,
        },
        "memory": [],
        "ext": {},
    }
    agent["state"].update(state or {})
    agent.update(kw)
    return agent


class TestSchema(unittest.TestCase):
    def test_outlet_rejects_bad_kind(self):
        with self.assertRaises(ValueError):
            Outlet.from_dict({"id": "x", "name": "x", "kind": "carrier_pigeon"})
        with self.assertRaises(ValueError):
            Outlet.from_dict({"id": "", "name": "x", "kind": "tv"})

    def test_outlet_clamps_reach(self):
        outlet = Outlet.from_dict({"id": "tv", "name": "台", "kind": "tv", "reach": 5})
        self.assertEqual(outlet.reach, 1.0)

    def test_message_round_trip(self):
        message = Message(
            id="m1",
            outlet_id="city_tv",
            title="台风暴雨预警",
            body="全市中小学明日停课",
            topic="天气",
            tone=-0.8,
            importance=0.9,
            day=3,
        )
        again = Message.from_dict(message.to_dict())
        self.assertEqual(again, message)

    def test_message_needs_title_and_outlet(self):
        self.assertIsNone(Message.from_dict({"outlet_id": "city_tv", "title": "  "}))
        self.assertIsNone(Message.from_dict({"outlet_id": "", "title": "有标题"}))


class TestOutlets(unittest.TestCase):
    def test_packaged_four(self):
        loaded = outlets.load_outlets(None)
        self.assertEqual(
            sorted(o.id for o in loaded),
            ["city_daily", "city_tv", "local_net", "traffic_radio"],
        )
        self.assertTrue(all(o.enabled for o in loaded))

    def test_config_replaces_by_id_and_adds_new(self):
        loaded = outlets.load_outlets(
            [
                {"id": "city_tv", "name": "省台", "kind": "tv", "reach": 0.99},
                {"id": "campus_weekly", "name": "校刊", "kind": "newspaper", "reach": 0.2},
            ]
        )
        by_id = outlets.by_id(loaded)
        self.assertEqual(by_id["city_tv"].name, "省台")
        self.assertEqual(by_id["city_tv"].reach, 0.99)
        self.assertIn("campus_weekly", by_id)

    def test_malformed_entry_is_skipped(self):
        loaded = outlets.load_outlets([{"id": "bad", "name": "x", "kind": "smoke_signal"}])
        self.assertEqual(len(loaded), 4)


class TestReach(unittest.TestCase):
    def test_habit_orders_the_media(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        paper = outlets.by_id(outlets.load_outlets())["city_daily"]
        net = outlets.by_id(outlets.load_outlets())["local_net"]

        old = _agent(age=68)
        young = _agent(age=22)
        self.assertGreater(reach.habit_score(old, paper), reach.habit_score(young, paper))
        self.assertGreater(reach.habit_score(old, tv), reach.habit_score(young, tv))
        self.assertGreater(reach.habit_score(young, net), reach.habit_score(old, net))

    def test_online_habit_follows_platform_dependence(self):
        net = outlets.by_id(outlets.load_outlets())["local_net"]
        hooked = _agent(state={"platform_dependence": 0.95})
        offline = _agent(state={"platform_dependence": 0.05})
        self.assertGreater(reach.habit_score(hooked, net), reach.habit_score(offline, net))

    def test_broadcast_reaches_everybody(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        message = Message(id="b1", outlet_id="city_tv", title="全市紧急通知", broadcast=True)
        agent = _agent(state={"platform_dependence": 0.0})
        self.assertEqual(
            reach.exposure_probability(agent, tv, message),
            1.0,
        )

    def test_exposure_is_seeded_and_stable(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        message = Message(id="m1", outlet_id="city_tv", title="要闻", importance=0.7)
        agent = _agent()
        first = [reach.is_exposed(agent, tv, message, seed=42) for _ in range(5)]
        self.assertEqual(len(set(first)), 1)
        # A different resident is a different draw; the same one is stable.
        other = _agent(agent_id=2)
        self.assertIsInstance(reach.is_exposed(other, tv, message, seed=42), bool)

    def test_negative_news_raises_stress_and_lowers_econ_security(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        message = Message(
            id="m2",
            outlet_id="city_tv",
            title="工厂停产，订单下滑",
            topic="经济",
            tone=-0.9,
            importance=0.8,
        )
        deltas = reach.state_deltas(_agent(), message, tv)
        self.assertGreater(deltas["stress"], 0)
        self.assertLess(deltas["econ_security"], 0)
        self.assertLessEqual(deltas["stress"], reach.DEFAULT_EFFECT_CONFIG["stress_cap"])

    def test_positive_local_news_lifts_emotion_and_identity(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        message = Message(
            id="m3",
            outlet_id="city_tv",
            title="地铁 7 号线通车",
            topic="民生",
            tone=0.8,
            importance=0.7,
        )
        deltas = reach.state_deltas(_agent(), message, tv)
        self.assertGreater(deltas["emotion"], 0)
        self.assertGreater(deltas["city_identity"], 0)

    def test_neutral_news_moves_nothing(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        message = Message(id="m4", outlet_id="city_tv", title="今日天气", tone=0.0)
        self.assertEqual(reach.state_deltas(_agent(), message, tv), {})

    def test_policy_news_follows_policy_sensitivity(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        message = Message(
            id="m5",
            outlet_id="city_tv",
            title="市政府调整社保缴费比例",
            topic="政策",
            tone=-0.8,
            importance=0.8,
        )
        keen = reach.state_deltas(_agent(state={"policy_sensitivity": 0.95}), message, tv)
        indifferent = reach.state_deltas(_agent(state={"policy_sensitivity": 0.05}), message, tv)
        self.assertGreater(keen["stress"], indifferent["stress"])

    def test_risk_tolerance_damps_the_alarm(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        message = Message(id="m6", outlet_id="city_tv", title="事故", topic="社会", tone=-0.8, importance=0.8)
        bold = reach.state_deltas(_agent(state={"risk_preference": 0.95}), message, tv)
        anxious = reach.state_deltas(_agent(state={"risk_preference": 0.05}), message, tv)
        self.assertLess(bold["stress"], anxious["stress"])

    def test_effects_can_be_switched_off(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        message = Message(id="m7", outlet_id="city_tv", title="坏消息", tone=-0.9, importance=0.9)
        self.assertEqual(
            reach.state_deltas(_agent(), message, tv, config={"enabled": False}),
            {},
        )


class TestDigest(unittest.TestCase):
    def test_env_events_are_classified(self):
        items = digest.items_from_env(
            [
                {
                    "type": "natural",
                    "name": "暴雨预警",
                    "description": "明日有暴雨",
                    "severity": 0.8,
                    "scope": "city",
                },
                {
                    "type": "economic",
                    "name": "地铁 7 号线开通",
                    "description": "新线开通",
                    "severity": 0.3,
                    "scope": "city",
                },
                {"type": "natural", "name": "个人感冒", "severity": 0.2, "scope": "agent"},
            ]
        )
        self.assertEqual(len(items), 2)  # the agent-scope one is not city news
        by_title = {item["title"]: item for item in items}
        self.assertEqual(by_title["暴雨预警"]["topic"], "天气")
        self.assertLess(by_title["暴雨预警"]["tone"], 0)
        self.assertGreater(by_title["地铁 7 号线开通"]["tone"], 0)

    def test_digest_per_outlet_voice(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        items = digest.items_from_env(
            [{"type": "natural", "name": "暴雨预警", "severity": 0.8, "scope": "city"}]
        )
        message = digest.build_digest(tv, items, day=7)
        self.assertIsNotNone(message)
        self.assertIn("城市电视台", message.title)
        self.assertEqual(message.source, "auto")
        self.assertEqual(message.day, 7)
        self.assertIn("暴雨预警", message.body)

    def test_quiet_day_publishes_nothing(self):
        tv = outlets.by_id(outlets.load_outlets())["city_tv"]
        self.assertIsNone(digest.build_digest(tv, [], day=7))

    def test_policy_items_carry_no_tone(self):
        items = digest.items_from_policy([{"seq": 1, "message": "调整社保缴费比例"}])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["topic"], "政策")
        self.assertEqual(items[0]["tone"], 0.0)


class TestPlugin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.config = {
            "output_root": str(root / "output"),
            "random_seed": 42,
            "media": {"enabled": True},
        }
        self.ctx = build_kernel(self.config, load_entry_points=False)
        self.plugin = MediaPlugin()
        self.plugin.setup(self.ctx)
        self.agents = [_agent(1), _agent(2), _agent(3)]

    def tearDown(self):
        self.tmp.cleanup()

    def _messages(self):
        path = Path(self.config["output_root"]) / "media" / "messages.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]

    def test_publish_registers_and_writes_the_message(self):
        self.assertIn("media.publish", self.ctx.controller.intervention_names())
        row = self.ctx.controller.intervene(
            "media.publish",
            self.ctx,
            outlet="city_tv",
            title="全市轨道交通延长运营时间",
            body="末班车推迟一小时",
            topic="民生",
            tone=0.3,
            importance=0.6,
        )
        self.assertEqual(row["outlet_id"], "city_tv")
        self.assertEqual(row["source"], "manual")
        written = self._messages()
        self.assertEqual(len(written), 1)
        self.assertEqual(written[0]["title"], "全市轨道交通延长运营时间")

    def test_publish_rejects_empty_title_and_unknown_outlet(self):
        with self.assertRaises(ValueError):
            self.ctx.controller.intervene("media.publish", self.ctx, title="")
        with self.assertRaises(ValueError):
            self.ctx.controller.intervene("media.publish", self.ctx, outlet="nope", title="标题")

    def test_broadcast_reaches_every_resident(self):
        self.ctx.controller.intervene(
            "media.publish",
            self.ctx,
            outlet="city_tv",
            title="全市紧急通知：明日起停课",
            body="请留意后续公告",
            importance=0.9,
            broadcast=True,
        )
        with mock.patch("gaworld.memory.store.append_memory_record") as mem:
            for agent in self.agents:
                snippet = self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="09:00")
                self.assertTrue(any("全市紧急通知" in str(s) for s in snippet))
                self.assertTrue(any("全市广播" in str(s) for s in snippet))
            self.assertEqual(mem.call_count, 3)

    def test_delivery_changes_state_and_is_not_repeated(self):
        agent = self.agents[0]
        before = dict(agent["state"])
        self.ctx.controller.intervene(
            "media.publish",
            self.ctx,
            outlet="city_tv",
            title="工厂大面积停产",
            body="订单下滑，失业风险上升",
            topic="经济",
            tone=-0.9,
            importance=0.9,
        )
        with mock.patch("gaworld.memory.store.append_memory_record") as mem:
            snippet = self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="09:00")
        self.assertTrue(snippet)
        self.assertEqual(mem.call_count, 1)
        self.assertGreater(agent["state"]["stress"], before["stress"])
        # A second perception must not deliver the same message again.
        again = self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="10:00")
        self.assertFalse(again)

    def test_daily_digest_is_published_and_read(self):
        env_events = [
            {
                "type": "natural",
                "name": "暴雨预警",
                "description": "明日有大雨",
                "severity": 0.7,
                "scope": "city",
            }
        ]
        self.ctx.bus.emit("on_day_start", day=2, agents=self.agents, env_events=env_events)
        published = self._messages()
        self.assertTrue(published)
        self.assertTrue(any(m["source"] == "auto" for m in published))
        self.assertTrue(any("暴雨预警" in m["body"] for m in published))
        agent = self.agents[0]
        with mock.patch("gaworld.memory.store.append_memory_record"):
            snippet = self.ctx.bus.collect("perception.compose", agent=agent, day=2, time_str="09:00")
        self.assertTrue(any("暴雨预警" in str(s) for s in snippet))

    def test_day_end_records_the_reach(self):
        self.ctx.controller.intervene(
            "media.publish",
            self.ctx,
            outlet="city_tv",
            title="全市紧急通知",
            broadcast=True,
        )
        with mock.patch("gaworld.memory.store.append_memory_record"):
            for agent in self.agents:
                self.ctx.bus.collect("perception.compose", agent=agent, day=4, time_str="09:00")
        self.ctx.bus.emit("on_day_end", day=4, agents=self.agents)
        stats_path = Path(self.config["output_root"]) / "media" / "stats.json"
        stats = json.loads(stats_path.read_text("utf-8"))
        self.assertIn("4", stats)
        day = stats["4"]
        self.assertEqual(day["population"], 3)
        self.assertEqual(day["reads"], 3)
        self.assertEqual(day["messages"][0]["reach_rate"], 1.0)

    def test_a_message_no_one_reaches_never_shows_up(self):
        # An outlet nobody reads: the exposure draw never comes out, so the
        # message stays unread and moves nobody.
        config = {
            "output_root": str(Path(self.tmp.name) / "out2"),
            "random_seed": 42,
            "media": {
                "enabled": True,
                "outlets": [{"id": "city_tv", "name": "台", "kind": "tv", "reach": 0.0}],
            },
        }
        ctx = build_kernel(config, load_entry_points=False)
        plugin = MediaPlugin()
        plugin.setup(ctx)
        agent = _agent(1)
        before = dict(agent["state"])
        ctx.controller.intervene(
            "media.publish",
            ctx,
            outlet="city_tv",
            title="无人问津的公告",
            tone=-0.9,
            importance=0.9,
        )
        with mock.patch("gaworld.memory.store.append_memory_record") as mem:
            snippet = ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="09:00")
        self.assertFalse(snippet)
        self.assertEqual(mem.call_count, 0)
        self.assertEqual(agent["state"], before)
        # And it stays unread on a later tick too.
        again = ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="18:00")
        self.assertFalse(again)

    def test_disabled_media_registers_nothing(self):
        config = {"output_root": str(Path(self.tmp.name) / "out2"), "media": {"enabled": False}}
        ctx = build_kernel(config, load_entry_points=False)
        MediaPlugin().setup(ctx)
        self.assertNotIn("media.publish", ctx.controller.intervention_names())


class HttpTest(unittest.TestCase):
    """The read-only view and the publishing route, over real HTTP."""

    def setUp(self):
        import threading
        from http.server import ThreadingHTTPServer

        from gaworld.apps import dashboard_server as ds
        from gaworld.apps import world_paths

        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.config = {
            "output_root": str(root / "output"),
            "records": {"output_dir": str(root / "records")},
            "media": {"enabled": True},
        }
        media_dir = Path(self.config["output_root"]) / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        (media_dir / "messages.jsonl").write_text(
            json.dumps({"id": "m00001", "outlet_id": "city_tv", "title": "台风暴雨预警", "day": 2}) + "\n",
            encoding="utf-8",
        )
        (media_dir / "stats.json").write_text(
            json.dumps({"2": {"day": 2, "population": 10, "published": 1, "reads": 7, "messages": []}}),
            encoding="utf-8",
        )
        records = Path(self.config["records"]["output_dir"])
        records.mkdir(parents=True, exist_ok=True)
        (records / "media.read.jsonl").write_text(
            json.dumps({"agent_id": 3, "message_id": "m00001", "outlet_id": "city_tv"}) + "\n",
            encoding="utf-8",
        )

        self._saved = (
            world_paths.REPO_ROOT,
            world_paths.RECORDS_DIR,
            ds.CONFIG,
            world_paths.effective_config,
        )
        world_paths.REPO_ROOT = self.tmp.name
        world_paths.RECORDS_DIR = str(records)
        world_paths.effective_config = lambda *a, **k: self.config
        ds.CONFIG = self.config
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), ds.DashboardHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        from gaworld.apps import dashboard_server as ds
        from gaworld.apps import world_paths

        self.server.shutdown()
        self.server.server_close()
        world_paths.REPO_ROOT, world_paths.RECORDS_DIR, ds.CONFIG, world_paths.effective_config = self._saved
        self.tmp.cleanup()

    def _get(self, path):
        import urllib.error
        import urllib.request

        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def _post(self, path, payload):
        import urllib.error
        import urllib.request

        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_endpoints(self):
        status, body = self._get("/api/media/outlets")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["outlets"]), 4)
        self.assertIn("city_tv", [o["id"] for o in body["outlets"]])

        _, body = self._get("/api/media/messages?limit=5")
        self.assertEqual(body["messages"][0]["title"], "台风暴雨预警")

        _, body = self._get("/api/media/reads")
        self.assertEqual([r["agent_id"] for r in body["reads"]], [3])

        _, body = self._get("/api/media/stats?day=2")
        self.assertEqual(body["reads"], 7)
        self.assertEqual(self._get("/api/media/stats?day=99")[0], 404)
        self.assertEqual(self._get("/api/media/nope")[0], 404)

    def test_publish_without_a_running_simulation_is_refused(self):
        status, body = self._post("/api/media/publish", {"title": "全市紧急通知"})
        self.assertEqual(status, 409)
        self.assertIn("running", body["error"])

    def test_publish_without_a_title_is_refused(self):
        status, _body = self._post("/api/media/publish", {"outlet": "city_tv"})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
