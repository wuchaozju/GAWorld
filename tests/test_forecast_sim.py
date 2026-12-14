"""Tests for the forecast's simulation track (gaworld.forecast.simulation).

What we defend:

* one seed produces exactly two worlds — a quiet one and a shocked one;
* the event is injected through the **life-event** channel, because the
  policy-event channel never fires under fast-forward;
* the step unit is the one the scenario chose, written onto the manifest
  after the fact, because ``world_overrides`` only knows the execution mode;
* the injected event is city-wide and carries **no** ``state_effects``: the
  delta between the two worlds must come from the simulation's own appraisal
  of the event, not from a delta this module invented;
* only the events up to the target day count — something that happens after
  the forecast's horizon is not the forecast's answer.

No LLM is reached and no simulation runs: the runner is mocked.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

from gaworld import worlds
from gaworld.city.config import run_root_overrides
from gaworld.forecast import simulation as fsim
from gaworld.settings import CONFIG
from gaworld.worlds import paths


class SimulationTests(unittest.TestCase):
    def _scenario(self):
        from gaworld.forecast import scenario as fcs

        return fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w", "residents": 6},
            cities=[{"slug": "wuzhen", "name": "乌镇"}],
        )

    def test_world_ids_pair_a_quiet_and_a_shocked_world(self):
        self.assertEqual(fsim.world_ids(1), ("s1-baseline", "s1-shock"))

    def test_spec_runs_both_worlds_for_the_same_span(self):
        scenario = self._scenario()
        spec = fsim.build_spec(scenario, seed_index=1, seed=7, agent_ids=[1, 2])
        self.assertEqual(len(spec.worlds), 2)
        self.assertEqual(spec.baseline_id, "s1-baseline")
        self.assertEqual(spec.sim_days, scenario.total_days)
        self.assertEqual(spec.agent_ids, [1, 2])
        # The event is not a policy event: it is injected through the
        # life-event channel, because policy events never fire under
        # fast-forward.
        self.assertEqual(spec.world("s1-shock").events, [])

    def test_spec_leaves_the_step_unit_to_the_forecast(self):
        scenario = self._scenario()
        spec = fsim.build_spec(scenario, seed_index=1, seed=7, agent_ids=[1])
        self.assertEqual(spec.execution_mode, "")

    def test_overrides_carry_the_chosen_city_and_step_unit(self):
        scenario = self._scenario()
        manifest = {"worlds": {"s1-baseline": {"overrides": {}}, "s1-shock": {"overrides": {}}}}
        fsim.patch_overrides(manifest, scenario)
        for entry in manifest["worlds"].values():
            self.assertEqual(entry["overrides"]["city"], scenario.city)
            self.assertTrue(entry["overrides"]["long_run"]["enabled"])
            self.assertEqual(entry["overrides"]["long_run"]["unit"], scenario.unit)
            self.assertEqual(entry["overrides"]["sim_days"], scenario.total_days)

    def test_empty_slug_keeps_the_default_roster(self):
        scenario = replace(self._scenario(), city="")
        for default in ("", "default-city"):
            with self.subTest(default=default), patch.dict(CONFIG, city=default):
                manifest = {"worlds": {"s1-baseline": {"overrides": {}}}}
                fsim.patch_overrides(manifest, scenario)
                self.assertEqual(manifest["worlds"]["s1-baseline"]["overrides"]["city"], default)

    def test_private_seed_applies_only_to_the_active_city_and_keeps_outputs_isolated(self):
        scenario = self._scenario()
        world_id = "w12345678"
        with (
            patch.object(paths, "current_world", return_value={"id": world_id}),
            patch.object(paths, "effective_config", return_value={"city": "wuzhen"}),
        ):
            for city in ("", "wuzhen", "other"):
                with self.subTest(city=city):
                    entries = {key: {"overrides": run_root_overrides(key)} for key in fsim.world_ids(1)}
                    manifest = {"worlds": entries}
                    fsim.patch_overrides(manifest, replace(scenario, city=city))
                    for key, entry in entries.items():
                        overrides = entry["overrides"]
                        self.assertEqual(overrides["city"], city or "wuzhen")
                        self.assertEqual(overrides["run_output_dir"], key)
                        self.assertEqual(
                            overrides["personality"]["output_dir"],
                            run_root_overrides(key)["personality"]["output_dir"],
                        )
                        if city == "other":
                            self.assertNotIn("csv_path", overrides)
                            self.assertNotIn("profile_path", overrides["personality"])
                        else:
                            self.assertEqual(
                                (overrides["csv_path"], overrides["md_path"]), worlds.seed_paths(world_id)
                            )
                            self.assertIn(world_id, overrides["personality"]["profile_path"])

    def test_injection_is_city_wide_and_scheduled(self):
        scenario = self._scenario()
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = os.path.join(tmp, "s1-shock")
            fsim.inject_shock(tmp, world_dir, scenario)
            path = os.path.join(world_dir, "life_events", "events.json")
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            events = payload["events"] if isinstance(payload, dict) else payload
            self.assertEqual(len(events), 1)
            event = events[0]
            self.assertEqual(event["scope"], "city")
            self.assertEqual(event["agent_ids"], [])
            self.assertEqual(event["day"], scenario.event_day)
            self.assertEqual(event["schedule_mode"], "scheduled")
            self.assertIn(scenario.event.name, event["title"])

    def test_injection_carries_no_hard_coded_state_effects(self):
        """The delta must come from the model's appraisal, not from us."""
        scenario = self._scenario()
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = os.path.join(tmp, "s1-shock")
            fsim.inject_shock(tmp, world_dir, scenario)
            path = os.path.join(world_dir, "life_events", "events.json")
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            events = payload["events"] if isinstance(payload, dict) else payload
            self.assertEqual(events[0]["state_effects"], {})

    def test_read_world_only_counts_the_detection_window(self):
        scenario = self._scenario()
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = os.path.join(tmp, "s1-baseline")
            os.makedirs(os.path.join(world_dir, "environment"))
            lines = [
                {
                    "scope": "day",
                    "day": 1,
                    "events": [{"name": "晴朗", "type": "natural", "topic": "weather", "severity": 0.1}],
                },
                {
                    "scope": "day",
                    "day": 3,
                    "events": [{"name": "寒潮来袭", "type": "natural", "topic": "extreme", "severity": 0.7}],
                },
                {
                    "scope": "day",
                    "day": 12,
                    "events": [
                        {"name": "第二轮寒潮", "type": "natural", "topic": "extreme", "severity": 0.8}
                    ],
                },
            ]
            Path(world_dir, "environment", "timeline.jsonl").write_text(
                "\n".join(json.dumps(item, ensure_ascii=False) for item in lines), encoding="utf-8"
            )
            result = fsim.WorldResult(world_id="s1-baseline", seed=7, role="baseline", directory=world_dir)
            result.timeline = os.path.join(world_dir, "environment", "timeline.jsonl")
            fsim.read_world(tmp, result, scenario)
            # The third line is after the target day, so it cannot be the answer.
            self.assertTrue(result.matched["hit"])
            self.assertEqual(result.matched["first_day"], 3)
            self.assertEqual(len(result.matched["matches"]), 1)

    def test_run_seed_injects_only_the_shocked_world(self):
        """The runner is mocked: no world runs and no model is called."""
        scenario = self._scenario()
        seen: dict[str, Any] = {}

        def fake_prepare(spec, repo_root, **kwargs):
            seen["spec"] = spec
            seen["kwargs"] = kwargs
            return {
                "root": "run/s1",
                "worlds": {
                    "s1-baseline": {
                        "dir": "run/s1/worlds/s1-baseline",
                        "overrides": {},
                        "state_csv": "run/s1/worlds/s1-baseline/state/agent_state_history.csv",
                    },
                    "s1-shock": {
                        "dir": "run/s1/worlds/s1-shock",
                        "overrides": {},
                        "state_csv": "run/s1/worlds/s1-shock/state/agent_state_history.csv",
                    },
                },
            }

        class FakeRunner:
            def __init__(self, manifest, repo_root, **kwargs):
                seen["runner"] = kwargs
                seen["manifest"] = manifest

            def run(self, on_progress=None):
                seen["ran"] = True

        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.object(fsim, "prepare_experiment", fake_prepare),
                patch.object(fsim, "ExperimentRunner", FakeRunner),
            ):
                baseline, shock = fsim.run_seed(
                    scenario,
                    seed_index=1,
                    seed=7,
                    agent_ids=[1],
                    repo_root=tmp,
                    run_dir="run",
                )
            quiet_events = os.path.join(
                tmp, "run", "s1", "worlds", "s1-baseline", "life_events", "events.json"
            )
            loud_events = os.path.join(tmp, "run", "s1", "worlds", "s1-shock", "life_events", "events.json")
            self.assertFalse(os.path.exists(quiet_events))
            payload = json.loads(Path(loud_events).read_text(encoding="utf-8"))
            events = payload["events"] if isinstance(payload, dict) else payload
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["scope"], "city")

        self.assertTrue(seen["ran"])
        # The reset is skipped: it would wipe the life-event file just written.
        self.assertFalse(seen["runner"]["reset"])
        self.assertEqual(baseline.role, fsim.BASELINE)
        self.assertEqual(shock.role, fsim.SHOCK)
        self.assertEqual(baseline.world_id, "s1-baseline")
        self.assertEqual(shock.world_id, "s1-shock")
        # The impact plugin owns its own namespace under the world, so its
        # appraisal records live there — not directly in the world directory.
        self.assertTrue(shock.responses_dir.endswith("event_impact"))
        self.assertTrue(shock.timeline.endswith("environment/timeline.jsonl"))
        # The step unit the scenario chose reached the manifest.
        overrides = seen["manifest"]["worlds"]["s1-shock"]["overrides"]
        self.assertTrue(overrides["long_run"]["enabled"])
        self.assertEqual(overrides["long_run"]["unit"], scenario.unit)


if __name__ == "__main__":
    unittest.main()
