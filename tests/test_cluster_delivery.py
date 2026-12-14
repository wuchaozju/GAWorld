"""Run boundaries, local state and retries against a real loopback dashboard."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest import mock

import pytest
import requests

from gaworld import worlds
from gaworld.apps import cluster_api, resident_interview, runs
from gaworld.cluster import bundle, hub, nodes, records
from gaworld.cluster.node import NodeRunner
from gaworld.distributed.comm import DistributedRelayClient
from gaworld.kernel import remote
from tests import test_cluster as cluster


def test_batch_budget_counts_envelope_and_partial_or_oversized_rows(tmp_path):
    path = tmp_path / "a.jsonl"
    good = json.dumps({"text": "城" * 30}, ensure_ascii=False).encode()
    path.write_bytes(b"x" * 800 + b"\n" + b"bad\n" + good + b"\n" + good + b"\n" + good)
    other = tmp_path / "b.jsonl"
    other.write_bytes(b'{"b":2}\n')
    files = [("a", str(path)), ("b", str(other))]
    offsets = {}
    warnings = []
    start = ""
    sent = []
    for _ in range(3):
        batch = records.prepare(files, offsets, "r1", start, warnings.append, 240)
        assert len(batch.body) <= 240
        if batch.body:
            sent.append(json.loads(batch.body)["tables"])
        start = batch.resume_at
        offsets.update(batch.offsets)
    assert sent == [{"a": [json.loads(good)]}, {"a": [json.loads(good)], "b": [{"b": 2}]}]
    assert len(warnings) == 2
    with path.open("ab") as out:
        out.write(b"\n")
    final = records.prepare(files, offsets, "r1", start, warnings.append, 240)
    assert json.loads(final.body)["tables"] == {"a": [json.loads(good)]}


def test_connected_runner_has_bounded_startup_grace():
    local = hub.WorldHub("w0000abcd")
    local.heartbeat("n1", {"state": "idle"})
    local.start_run("r1", {"hub": [1], "n1": [2], "n2": [3], "n3": []})
    local.heartbeat("n3", {"state": "running", "run_id": "r1"})
    assert local.sync("hub", "r1", 1, "08:00", True)["waiting_for"] == ["n1"]
    local.starting_until -= hub.STARTUP_GRACE_SECONDS + 1
    assert local.sync("hub", "r1", 1, "08:00", True)["go"]
    assert local.sync("hub", "old", 4, "10:00", True)["stale"]
    assert local.view("hub")["sim_time"] == "08:00"


def test_large_backlog_cannot_starve_other_tables(tmp_path):
    row = json.dumps({"text": "a" * 100}) + "\n"
    paths = [tmp_path / "a", tmp_path / "b"]
    paths[0].write_text(row * 10)
    paths[1].write_text(row)
    files = [(path.name, str(path)) for path in paths]
    first = records.prepare(files, {}, "r1", "", mock.Mock(), 220)
    second = records.prepare(files, first.offsets, "r1", first.resume_at, mock.Mock(), 220)
    assert set(first.offsets) == {"a"}
    assert set(second.offsets) == {"b"}


def test_retry_after_later_table_cannot_open(tmp_path):
    local = hub.WorldHub("w0000abcd")
    local.start_run("r1", {"hub": [1], "n1": [2]})
    tables = {"a": [{"id": 1}], "b": [{"id": 2}]}
    obstacle = tmp_path / "b.jsonl"
    obstacle.mkdir()
    with pytest.raises(OSError):
        local.receive_records(str(tmp_path), "n1", tables, "batch")
    obstacle.rmdir()
    assert local.receive_records(str(tmp_path), "n1", tables, "batch")["written"] == 1
    assert len(cluster._rows(tmp_path / "a.jsonl")) == len(cluster._rows(obstacle)) == 1


def test_legacy_node_keeps_state_and_other_nodes_use_separate_directories(tmp_path):
    world = "w0000abcd"
    previous = f"output/nodes/{world}"
    first = NodeRunner("http://hub", world + ".n2.test", tmp_path)
    second = NodeRunner("http://hub", world + ".n1.test", tmp_path)
    assert first._run_base("") == previous
    assert second._run_base("") != previous
    assert first._run_base("") == previous
    assert first._run_base("1" * 16) != second._run_base("1" * 16)
    with pytest.raises(ValueError):
        first._run_base("../")
    first.http.close()
    second.http.close()


def test_relay_settings_drop_host_only_options():
    settings = bundle.settings_for_node(
        [
            {
                "cluster": {"token": "local"},
                "distributed": {
                    "send_probability": 1,
                    "relay": {"timeout": 2, "token": "local"},
                    "node_id": "hub",
                },
            }
        ]
    )
    assert settings == {"distributed": {"send_probability": 1, "relay": {"timeout": 2}}}


class DeliveryTest(cluster._Server):
    def setUp(self):
        super().setUp()
        _, self.token = self._add_node([2, 3])
        self._fake_hub_run()
        self.local = hub.get(self.world_id)
        self.cookies = [self.wang, self.in_world]
        self.runner = NodeRunner(self.url, self.token, self.tmp.name, log=mock.Mock())
        self.addCleanup(self.runner.http.close)
        self.runner.launch = mock.Mock()
        self.runner.launch.return_value.poll.return_value = None
        self.runner.step()
        assert self.runner.state == "running"
        self.target = Path(self.tmp.name, worlds.root(self.world_id), "records", "events.jsonl")

    def _lose_response(self):
        send = self.runner.http.request

        def lose(*args, **kwargs):
            response = send(*args, **kwargs)
            response.raise_for_status()
            raise requests.Timeout("lost after delivery")

        return mock.patch.object(self.runner.http, "request", side_effect=lose)

    def _overview(self):
        return self._req("GET", "/api/cluster", cookies=self.cookies)[1]

    def test_late_registration_reaches_the_hub_before_the_next_day(self):
        def client(token):
            return DistributedRelayClient(
                {
                    "enabled": True,
                    "run_id": "r1",
                    "cluster": self.world_id,
                    "send_probability": 1,
                    "relay": {"base_url": f"{self.url}/api/cluster/relay", "token": token},
                }
            )

        local = client(nodes.hub_token(self.world_id))
        peer = client(self.token)
        assert local.register_agents([{"id": 1}])
        assert local.available_remote_agent_ids() == []
        assert peer.register_agents([{"id": 2}])
        local.poll_messages([1])
        assert local.available_remote_agent_ids() == [2]
        assert local.send_agent_messages({"id": 1}, 1, "08:00", "吃饭", "", "")
        assert peer.poll_messages([2])[2][0]["from_agent"] == 1

    def test_record_retry_survives_a_lost_response_and_new_rows(self):
        path = Path(self.runner.records_dir, "events.jsonl")
        path.parent.mkdir(parents=True)
        # Both larger than the old 768 KiB read and > 1 MiB if JSON-escaped.
        line = json.dumps({"text": "城" * 300000}, ensure_ascii=False)
        path.write_text(line + "\n", encoding="utf-8")
        with self._lose_response(), pytest.raises(requests.Timeout):
            self.runner.upload_records()
        assert self.runner.offsets == {}
        with path.open("a", encoding="utf-8") as out:
            out.write('{"text":"tail"}\n')
        assert self.runner.upload_records() == 1
        assert self.runner.upload_records() == 1
        assert self.runner.upload_records() == 0
        rows = cluster._rows(self.target)
        assert [(r["_node"], len(r["text"])) for r in rows] == [("n1", 300000), ("n1", 4)]
        assert rows[1]["text"] == "tail"

    def test_action_redelivery_waits_for_the_local_queue(self):
        self.local.push("n1", "player_act", {"text": "第一条"})
        with self._lose_response(), pytest.raises(requests.Timeout):
            self.runner.forward_interventions()
        assert self.runner.forward_interventions() == 0
        self.local.push("n1", "player_act", {"text": "第二条"})
        queue = Path(self.runner.queue_path)
        queue.parent.mkdir(parents=True, exist_ok=True)
        queue.write_text(json.dumps({"active": True, "pid": os.getpid(), "registered": ["player_act"]}))
        assert self.runner.forward_interventions() == 1
        with self._lose_response(), pytest.raises(requests.Timeout):
            self.runner.forward_interventions()
        assert self.runner.forward_interventions() == 1
        assert self.runner.forward_interventions() == 0
        assert self.local.take("n1") == []
        assert [item["kwargs"]["text"] for item in remote.read(str(queue))["pending"]] == ["第一条", "第二条"]

    def test_stale_traffic_cannot_change_a_new_run(self):
        self.local.start_run("r2", self.local.plan)
        runs.WORLD_RUNS[self.world_id]["run_id"] = "r2"
        self.local.push("n1", "player_act", {"text": "new"})
        for path in ("node/interventions?ack=1&", "node/bundle?", "relay/directory?"):
            resp, _ = self._req("GET", "/api/cluster/" + path + "run_id=r1", token=self.token, raw=True)
            assert resp.status == 409
        for path, body in (
            ("relay/register", {"agents": [{"id": 2}]}),
            ("relay/message/send", {"message": {"from_agent": 2, "to_agent": 1}}),
            ("node/records", {"tables": {"events": [{"text": "old"}]}}),
        ):
            resp, _ = self._req("POST", "/api/cluster/" + path, {**body, "run_id": "r1"}, token=self.token)
            assert resp.status == 409
        assert len(self.local.take("n1")) == 1
        path = Path(self.runner.records_dir, "events.jsonl")
        path.parent.mkdir(parents=True)
        path.write_text('{"text":"stale"}\n')
        assert self.runner.upload_records() == 0
        assert not self.runner.record_run_id and not self.target.exists()
        assert path.exists()
        self.runner.ticks = 0
        self.runner.step()
        assert self.runner.run_id == "r2"
        assert not self.target.exists()

    def test_progress_and_edits_keep_current_assignment_until_next_run(self):
        self.local.sync("hub", "r1", 2, "10:00", True)
        self.local.sync("n1", "r1", 2, "09:00", True)
        self._req("POST", "/api/cluster/nodes/n1/agents", {"agent_ids": "3-4"}, self.cookies)
        view = self._overview()
        node = view["nodes"][0]
        assert node["participating"] and node["agent_ids"] == [3, 4]
        assert node["running_agent_ids"] == [2, 3]
        assert view["hub"]["waiting_for"] == ["n1"] and not view["unserved_agent_ids"]
        self.local.status["n1"]["seen"] -= hub.LIVE_SECONDS + 1
        assert self._overview()["unserved_agent_ids"] == [2, 3]
        self.local.heartbeat("n1", {"state": "finished", "run_id": "r1"})
        assert not self._overview()["unserved_agent_ids"]
        self.local.heartbeat("n1", {"state": "running", "run_id": "r1"})
        self._req("POST", "/api/cluster/nodes/n1/delete", {}, self.cookies)
        replacement, token = self._add_node([4])
        assert replacement["id"] != "n1"
        assert self._req("GET", "/api/cluster/node", token=token)[1]["agent_ids"] == []
        assert self._overview()["unserved_agent_ids"] == [2, 3]
        assert not self.local.running_here("n1")

    def test_only_normal_completion_allows_a_bounded_final_flush(self):
        self.local.sync("hub", "r1", 1, "21:00", True)
        self.local.sync("n1", "r1", 1, "21:00", True)
        state = runs.WORLD_RUNS[self.world_id]
        state["process"].poll.return_value = 0
        self.runner._follow_hub()
        assert self.runner.state == "running"
        state["stop_requested"] = True
        assert not self.runner.heartbeat()["finishing_run_id"]
        state["stop_requested"] = False
        self.local.finishing_until -= hub.FINISH_GRACE_SECONDS + 1
        self.runner._follow_hub()
        assert self.runner.state == "idle"

    def test_interview_does_not_replace_the_live_hub(self):
        relay = self.local.relay
        token = nodes.hub_token(self.world_id)
        self.local.push("n1", "player_act", {"text": "queued"})
        with (
            cluster_api._inside(self.store.get_world(self.world_id)),
            mock.patch.object(
                resident_interview.subprocess,
                "run",
                return_value=mock.Mock(returncode=0, stdout="[]", stderr=""),
            ),
        ):
            resident_interview.interview_agent({"agent_id": 1, "questions": ["你好"]})
        assert self.local.run_id == "r1" and self.local.relay is relay
        assert self.local.take("n1")
        assert nodes.authenticate(self.tmp.name, token) is not None

    def test_reset_changes_generation_once_and_retains_old_files(self):
        old = Path(self.runner.records_dir, "old.jsonl")
        old.parent.mkdir(parents=True)
        old.write_text("{}\n")
        state = runs.WORLD_RUNS[self.world_id]
        state["process"].poll.return_value = 0
        with (
            cluster_api._inside(self.store.get_world(self.world_id)),
            mock.patch.object(runs, "validate_launch_config"),
            mock.patch.object(runs.subprocess, "run", return_value=mock.Mock(returncode=1)) as reset,
            mock.patch.object(runs.subprocess, "Popen") as launch,
        ):
            with pytest.raises(RuntimeError, match="Reset failed"):
                runs.launch(state, {"reset": True})
            assert not nodes.generation(self.tmp.name, self.world_id)
            assert self.local.run_id == "r1"
            reset.return_value.returncode = 0
            launch.return_value.poll.return_value = None
            runs.launch(state, {"reset": True})
            first = nodes.generation(self.tmp.name, self.world_id)
            assert first
            state["process"].poll.return_value = 0
            launch.return_value = mock.Mock()
            launch.return_value.poll.return_value = None
            runs.launch(state, {"reset": False})
            assert nodes.generation(self.tmp.name, self.world_id) == first
        # The runner did not see the reset run itself.
        self.runner.ticks = 0
        self.runner.step()
        assert first in self.runner.records_dir
        assert old.exists() and not Path(self.runner.records_dir, "old.jsonl").exists()
        patch = json.loads(self.runner.launch.call_args.args[0]["GAWORLD_CONFIG_OVERRIDES"])
        assert first in patch["memory_dir"] and first in patch["state_output_dir"]
        assert patch["distributed"]["run_id"] == state["run_id"]
