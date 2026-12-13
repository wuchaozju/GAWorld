"""One dashboard, multiple independent simulators, no external network or model calls."""

from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

from gaworld import worlds
from gaworld.apps import cluster_api, runs
from gaworld.cluster import bundle, hub, nodes
from gaworld.cluster.node import run_overrides
from tests import test_cluster as cluster


def test_split_keeps_manual_reservations_and_never_duplicates_a_resident():
    roster = [
        {"id": "n1", "agent_ids": [3, 8]},
        *({"id": f"n{i}", "allocation": "auto", "agent_ids": []} for i in range(2, 6)),
    ]
    online = {"n2", "n3", "n4"}
    assert nodes.split([7, 3, 1, 7], roster, online) == {
        "hub": [7],
        "n1": [3],
        "n2": [1],
        "n3": [],
        "n4": [],
        "n5": [],
    }
    for size in range(1, 21):
        ids = list(range(1, size + 1))
        plan = nodes.split(ids, roster, online)
        assert sorted(aid for group in plan.values() for aid in group) == ids
        assert plan["hub"] and plan["n1"] == [aid for aid in [3, 8] if aid <= size]
        assert not plan["n5"]
        counts = [len(plan[nid]) for nid in online | {"hub"}]
        assert max(counts) - min(counts) <= 1


class MultiNodeTest(cluster._Server):
    def setUp(self):
        super().setUp()
        self.cookies = [self.wang, self.in_world]
        self.local = hub.get(self.world_id)

    def _auto(self, name):
        response, body = self._req(
            "POST", "/api/cluster/nodes", {"name": name, "allocation": "auto"}, self.cookies
        )
        assert response.status == 200, body
        return body["token"]

    def _beat(self, token, **payload):
        return self._req("POST", "/api/cluster/node/heartbeat", payload, token=token)[1]

    def _view(self):
        return self._req("GET", "/api/cluster", cookies=self.cookies)[1]

    def _launch(self):
        with cluster_api._inside(self.store.get_world(self.world_id)):
            patch = cluster_api.hub_overrides(self.world_id, self.url)
        proc = mock.Mock()
        proc.poll.return_value = None
        runs.WORLD_RUNS[self.world_id] = {"process": proc, "run_id": self.local.run_id}
        return patch

    def test_connected_nodes_share_work_and_the_live_assignment_is_frozen(self):
        a, b, c = (self._auto(name) for name in "甲乙丙")
        with cluster_api._inside(self.store.get_world(self.world_id)):
            assert not cluster_api.prepare_run(self.world_id, self.url).overrides
        self._beat(a)
        self._beat(b)
        self._beat(c)
        self.local.status["n3"]["seen"] -= hub.LIVE_SECONDS + 1
        view = self._view()
        assert view["hub"]["agent_ids"] == [1, 4]
        assert [n["next_agent_ids"] for n in view["nodes"]] == [[2], [3], []]
        patch = self._launch()
        assert patch["distributed"]["local_agent_ids"] == [1, 4]
        assert self._beat(c)["agent_ids"] == []
        for token, aid in [(a, 2), (b, 3)]:
            info = self._beat(token, state="running", run_id=self.local.run_id)
            assert info["agent_ids"] == [aid]
            assert cluster_api.route(self.world_id, aid, "player_act", {"agent_id": aid})
            assert self.local.take(info["node"]["id"])[0]["kwargs"] == {"agent_id": aid}
        view = self._view()
        assert view["hub"]["agent_ids"] == [1, 4] and view["hub"]["next_agent_ids"] == [1]
        assert view["nodes"][2]["next_agent_ids"] == [4]
        assert not view["unserved_agent_ids"]
        self.local.status["n2"]["seen"] -= hub.LIVE_SECONDS + 1
        assert self._view()["unserved_agent_ids"] == [3]
        assert cluster_api.route(self.world_id, 3, "player_act", {}) is False

    def test_manual_and_automatic_allocation_are_explicit_and_editable(self):
        path = "/api/cluster/nodes/n1/agents"
        _, token = self._add_node([2, 3])
        self._beat(token)
        self._beat(self._auto("空闲电脑"))
        assert self._view()["nodes"][1]["next_agent_ids"] == [4]
        for bad in ({"allocation": "unknown"}, {"allocation": "auto", "agent_ids": [2]}, {"agent_ids": []}):
            assert self._req("POST", path, bad, self.cookies)[0].status == 400
        node = self._req("POST", path, {"allocation": "auto"}, self.cookies)[1]["node"]
        assert node["allocation"] == "auto" and node["agent_ids"] == []
        assert self._beat(token)["agent_ids"] == [2]
        node = self._req("POST", path, {"agent_ids": "1-2"}, self.cookies)[1]["node"]
        assert node["allocation"] == "manual" and node["agent_ids"] == [1, 2]

    def test_subsets_seed_and_clock_are_pinned_for_workers(self):
        _, token = self._add_node([2])
        cfg = Path(worlds.config_path(self.tmp.name, self.world_id))
        cfg.write_text(
            json.dumps(
                {
                    "agent_ids": [2, 4],
                    "sim_days": 3,
                    "random_seed": 0,
                    "calendar": {"start_date": "2026/11/30"},
                    "cluster": {"sync_timeout_seconds": 17},
                }
            )
        )
        patch = self._launch()
        assert patch["calendar"]["start_date"] == "2026-11-30"
        assert patch["random_seed"] == 0 and patch["distributed"]["local_agent_ids"] == [4]
        cfg.write_text(
            json.dumps({"sim_days": 10, "random_seed": 99, "cluster": {"sync_timeout_seconds": 0}})
        )
        info = self._beat(token)
        path = "/api/cluster/node/bundle?run_id=" + self.local.run_id
        _, data = self._req("GET", path, token=token, raw=True)
        package = bundle.extract(data, self.tmp.name + "/download")
        worker = run_overrides(info, package, self.url, token, "local")
        assert info["agent_ids"] == worker["agent_ids"] == [2]
        for key in ("calendar", "random_seed", "sim_days", "time_grid_snap", "time_step_minutes", "long_run"):
            assert worker[key] == patch[key]
        for key in ("shared_environment", "shared_timeline"):
            assert worker["cluster"][key] == patch["cluster"][key]
        # The existing dashboard setting can change the wait limit during a run.
        assert info["sync_timeout_seconds"] == self._view()["sync_timeout_seconds"] == 0

    def test_controller_owns_the_clock_and_environment_within_one_run(self):
        _, token = self._add_node([2])
        master = self._launch()["cluster"]["token"]
        run = self.local.run_id

        def call(key, action, code=200, **fields):
            resp, data = self._req("POST", "/api/cluster/node/" + action, fields, token=key)
            assert resp.status == code, data
            return data

        for action in ("environment", "timeline", "clock"):
            call(token, action, 400, day=1)
            call(token, action, 409, day=1, run_id="old")
        assert not call(token, "clock", day=9, run_id=run)["go"]
        assert call(master, "clock", day=4, run_id=run)["day"] == 4
        assert call(token, "clock", day=1, run_id=run)["day"] == 4
        params = {"day": 4, "span": 30, "run_id": run}
        assert not call(token, "environment", **params)["ready"]
        call(token, "environment", 403, snapshot={}, **params)
        call(master, "environment", 400, snapshot="invalid", **params)
        snapshot = {"day_context": "晴", "tick_seed": "seed"}
        assert call(master, "environment", snapshot=snapshot, **params)["ready"]
        assert call(token, "environment", **params)["snapshot"] == snapshot
        assert not call(token, "environment", day=4, run_id=run)["ready"]
        assert not call(token, "environment", day=5, span=30, run_id=run)["ready"]
        call(token, "timeline", 400, day=4, times=["09:60"], run_id=run)
        self.local.start_run("r2", self.local.plan)
        assert not call(token, "environment", day=4, span=30, run_id="r2")["ready"]
        assert not call(token, "clock", day=5, run_id="r2")["go"]
        call(token, "environment", 409, **params)

    def test_three_simulators_apply_one_calendar_and_schedule_over_http(self):
        from concurrent.futures import ThreadPoolExecutor

        from gaworld.cluster import plugin
        from gaworld.kernel import build_kernel

        tokens = [self._auto(name) for name in ("甲", "乙")]
        for token in tokens:
            self._beat(token, shared_timeline=True)
        patch = self._launch()
        master = patch["cluster"]
        kernels = []
        for nid, token in zip(("hub", "n1", "n2"), [master["token"], *tokens], strict=True):
            cfg = {
                "stateful": True,
                "records": {"output_dir": self.tmp.name + "/" + nid},
                "kernel": {"interventions_path": self.tmp.name + "/" + nid + ".json"},
                "cluster": {**master, "node_id": nid, "token": token, "sync_timeout_seconds": 3},
            }
            ctx = build_kernel(cfg, load_entry_points=False)
            plugin.ClusterSyncPlugin().setup(ctx)
            kernels.append(ctx)
        assert sorted(kernels[0].bus.filter("run.resume_ids", [1, 4])) == [1, 2, 3, 4]
        assert kernels[1].bus.filter("run.resume_ids", [2]) == [2]
        assert kernels[0].bus.filter("run.start_day", 4) == 4
        assert kernels[1].bus.filter("run.start_day", 1) == 4
        with self.assertRaisesRegex(RuntimeError, "超过主服务器"):
            kernels[2].bus.filter("run.start_day", 6)
        assert kernels[2].bus.filter("run.start_day", 4) == 4
        slots = [["08:00", "09:30"], ["09:07", "09:30"], ["07:00", "08:00"]]
        expected = ["07:00", "08:00", "09:07", "09:30"]
        with mock.patch.object(plugin, "POLL_SECONDS", 0.01), ThreadPoolExecutor(max_workers=3) as pool:
            replies = [
                pool.submit(ctx.bus.filter, "day.timeline", times, day=4)
                for ctx, times in zip(kernels, slots, strict=True)
            ]
            assert [reply.result() for reply in replies] == [expected] * 3
            assert kernels[2].bus.filter("day.timeline", ["07:42"], day=4) == expected
            for token in tokens:
                self._beat(token, shared_timeline=True, state="running", run_id=master["run_id"])
            for day, coarse in ((4, False), (5, True)):
                ends = [pool.submit(ctx.bus.emit, "on_day_end", day=day, coarse=coarse) for ctx in kernels]
                assert all(not done.result() for done in ends)
                assert all(self.local.progress[nid] == (day, 1440, "24:00") for nid in ("hub", "n1", "n2"))
        self.local.start_run("next", self.local.plan)
        assert not self.local.timelines
        assert not list(Path(self.tmp.name).glob("*/cluster.sync_*.jsonl"))


def test_timeline_ignores_offline_and_legacy_clients_and_keeps_late_input_out():
    local = hub.WorldHub("w12345678")
    local.start_run("r1", {"hub": [1], "n1": [2], "n2": [3], "n3": [4]})
    local.heartbeat("n1", {"state": "running", "run_id": "r1", "shared_timeline": True})
    local.heartbeat("n2", {"state": "running", "run_id": "r1"})
    local.heartbeat("n3", {"state": "idle", "shared_timeline": True})
    local.status["n3"]["seen"] -= hub.LIVE_SECONDS + 1
    assert local.timeline("hub", 1, ["08:00"]) == {"go": False, "waiting_for": ["n1"]}
    assert local.timeline("n1", 1, ["09:00"])["go"]
    assert local.timeline("n3", 1, ["10:00"]) == {"go": True, "times": ["08:00", "09:00"], "late": True}
    for day in range(2, 15):
        local.environment("hub", day, 1, {"snapshot": {"day": day}})
        assert local.timeline("n1", day, ["10:00"])["waiting_for"] == ["hub"]
        assert local.timeline("hub", day, [])["times"] == ["10:00"]
    assert len(local.environments) == len(local.timelines) == 8


def test_first_timeout_seals_received_schedules_for_all_peers(tmp_path, monkeypatch):
    from gaworld.cluster import plugin
    from gaworld.kernel import build_kernel

    local = hub.WorldHub("w12345678")
    local.start_run("r1", {"hub": [1], "n1": [2], "n2": [3]})
    for nid in ("n1", "n2"):
        local.heartbeat(nid, {"state": "running", "run_id": "r1", "shared_timeline": True})
    assert not local.timeline("n1", 1, ["09:07"])["go"]
    cfg = {
        "enabled": True,
        "hub_url": "http://hub",
        "token": "t",
        "run_id": "r1",
        "sync_timeout_seconds": 1,
        "shared_timeline": True,
    }
    ctx = build_kernel(
        {
            "stateful": True,
            "cluster": cfg,
            "records": {"output_dir": str(tmp_path)},
            "kernel": {"interventions_path": str(tmp_path / "queue.json")},
        },
        load_entry_points=False,
    )
    sync = plugin.ClusterSyncPlugin()
    sync.setup(ctx)
    timer = mock.Mock()
    timer.monotonic.side_effect = [0, 0.1, 0.8]
    monkeypatch.setattr(plugin, "time", timer)

    def submit(_cfg, endpoint, body, timeout):
        assert endpoint == "timeline" and timeout > 0
        return local.timeline("hub", **body)

    monkeypatch.setattr(sync, "_request", submit)
    assert ctx.bus.filter("day.timeline", ["08:00"], day=1) == ["08:00", "09:07"]
    assert local.timeline("n2", 1, ["11:30"])["times"] == ["08:00", "09:07"]
    assert cluster._rows(tmp_path / "cluster.sync_timeout.jsonl")[0]["waiting_for"] == ["n2"]
    # Tick waits may be off, but the first stateful day still needs the hub.
    ctx.config["cluster"]["sync_timeout_seconds"] = 0
    timer.monotonic.side_effect = [0, 0.1, 0.8]
    replies = mock.Mock(side_effect=[{"go": False}, {"go": True, "day": 4}])
    monkeypatch.setattr(sync, "_request", replies)
    assert ctx.bus.filter("run.start_day", 1) == 4
    assert ctx.bus.filter("day.timeline", ["09:00"], day=4) == ["09:00"]
    assert replies.call_count == 2
