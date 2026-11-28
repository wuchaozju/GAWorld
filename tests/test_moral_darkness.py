"""The moral layer — the contracts the rest of the codebase relies on.

The first class is the important one. Everything else in this subsystem is a
tuning question a run can answer; "a resident with no moral record behaves
exactly as they did before" is the property that makes the feature safe to
leave in the codebase, and the one that makes every ablation arm meaningful.

The rest of the file pins the three mechanisms the design proposal claims:
the trade-off between helping and taking, moral licensing, and the
second-order effect of getting caught. Those three are the whole point of
the subsystem; if they stop holding, the layer is decoration.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from copy import deepcopy

from gaworld.moral import (
    candidates_for,
    communal_of,
    cost_gain,
    darkness_of,
    moral_context,
    moral_credit_of,
    moral_extra,
    moral_fit,
    moral_line,
    moral_tags,
    wider_repertoire_hint,
)
from gaworld.moral.catalog import (
    OPPORTUNISTIC_CATALOG,
    PROSOCIAL_CATALOG,
    context_of,
)
from gaworld.moral.traits import (
    DIMENSIONS,
    EXPLOITATIVE_KEYWORDS,
    PROSOCIAL_KEYWORDS,
    apply_credit,
    exploitative_trigger,
    prosocial_trigger,
    traits_of,
)
from gaworld.settings import CONFIG


def _agent(agent_id=1, traits=None, channels=("rules", "prompt", "voice"), **state):
    agent = {
        "id": agent_id,
        "name": f"agent{agent_id}",
        "state": {
            "stress": 0.5,
            "emotion": 0.55,
            "econ_security": 0.5,
            "energy": 0.7,
            "hunger": 0.3,
            "social_need": 0.4,
            "fatigue_debt": 0.2,
            "self_control": 0.6,
            "time_pressure": 0.3,
            "moral_credit": 0.0,
            **state,
        },
    }
    if traits is not None:
        record = {"v": 1, "source": "test", "channels": list(channels)}
        record.update(dict.fromkeys(DIMENSIONS, 0.0))
        record.update(traits)
        agent["ext"] = {"moral": record}
    return agent


def _dark(agent_id=1, **state):
    return _agent(
        agent_id,
        traits={
            "mach": 1.6,
            "narc": 1.4,
            "psych": 1.5,
            "communal": -1.0,
        },
        **state,
    )


def _saint(agent_id=1, **state):
    return _agent(
        agent_id,
        traits={
            "mach": -0.5,
            "narc": -0.5,
            "psych": -0.8,
            "communal": 1.8,
        },
        **state,
    )


class TestNeutralFallback(unittest.TestCase):
    """No record, or a record with the channel gated off, must be the identity."""

    def test_absent_record_is_identity(self):
        agent = _agent()
        self.assertEqual(traits_of(agent), dict.fromkeys(DIMENSIONS, 0.0))
        self.assertEqual(darkness_of(agent), 0.0)
        self.assertEqual(communal_of(agent), 0.0)
        self.assertEqual(moral_fit(agent, {"prosocial"}), (0.0, 0.0))
        self.assertEqual(moral_fit(agent, {"exploitative"}), (0.0, 0.0))
        self.assertEqual(moral_line(agent, "action"), "")

    def test_all_zero_record_is_identity(self):
        agent = _agent(traits={})
        self.assertEqual(darkness_of(agent), 0.0)
        self.assertEqual(moral_fit(agent, {"exploitative"}, gain=1.0), (0.0, 0.0))

    def test_gated_channel_is_identity(self):
        loud = {"mach": 2.0, "narc": 1.8, "psych": 1.9, "communal": -1.5}
        rules_only = _agent(traits=loud, channels=("rules",))
        prompt_only = _agent(traits=loud, channels=("prompt",))
        self.assertNotEqual(darkness_of(rules_only), 0.0)
        self.assertEqual(moral_fit(prompt_only, {"exploitative"}), (0.0, 0.0))
        self.assertNotEqual(moral_line(prompt_only, "action"), "")


class TestTagging(unittest.TestCase):
    def test_a_good_deed_is_tagged_and_a_neutral_one_is_not(self):
        self.assertIn("prosocial", moral_tags("主动替值班的同事顶一段班"))
        self.assertNotIn("exploitative", moral_tags("主动替值班的同事顶一段班"))

    def test_an_unfair_share_is_tagged(self):
        self.assertIn("exploitative", moral_tags("把责任先推给对面，剩下的慢慢谈"))

    def test_an_ordinary_action_is_tagged_with_nothing(self):
        self.assertEqual(moral_tags("继续处理手头工作"), set())
        self.assertEqual(moral_tags(""), set())

    def test_a_single_character_keyword_does_not_fire(self):
        """占 and 替 are common in innocent actions; a one-character keyword
        would pull residents towards acts that are not actually helping or
        actually taking."""
        self.assertNotIn("exploitative", moral_tags("占用会议室"))
        self.assertNotIn("exploitative", moral_tags("代替同事去开会"))


class TestCatalogIntegrity(unittest.TestCase):
    """The keyword list is the single source of truth for what counts as
    exploitative, so the catalogue has to obey it — otherwise a catalogue
    entry the tagger cannot see is an option that can be selected but never
    accounted for."""

    def test_every_prosocial_entry_carries_a_prosocial_keyword(self):
        for text, _cost, _contexts in PROSOCIAL_CATALOG:
            with self.subTest(text=text):
                self.assertTrue(any(k in text for k in PROSOCIAL_KEYWORDS))

    def test_every_opportunistic_entry_carries_an_exploitative_keyword(self):
        for text, _gain, _contexts in OPPORTUNISTIC_CATALOG:
            with self.subTest(text=text):
                self.assertTrue(any(k in text for k in EXPLOITATIVE_KEYWORDS))

    def test_the_tagger_sees_every_catalogue_entry(self):
        for text, _cost, _contexts in PROSOCIAL_CATALOG:
            with self.subTest(text=text):
                self.assertIn("prosocial", moral_tags(text))
        for text, _gain, _contexts in OPPORTUNISTIC_CATALOG:
            with self.subTest(text=text):
                self.assertIn("exploitative", moral_tags(text))

    def test_cost_and_gain_resolve_for_every_entry(self):
        for text, cost, _c in PROSOCIAL_CATALOG:
            self.assertEqual(cost_gain(text), (cost, 0.0))
        for text, gain, _c in OPPORTUNISTIC_CATALOG:
            self.assertEqual(cost_gain(text), (0.0, gain))

    def test_an_unknown_action_gets_the_neutral_pair(self):
        self.assertEqual(cost_gain("继续处理手头工作"), (0.5, 0.5))

    def test_a_work_meeting_is_a_work_context_and_a_home_evening_is_not(self):
        self.assertEqual(context_of("工作会议", "办公室"), "work")
        self.assertEqual(context_of("家里休息", "家"), "private")


class TestTradeOff(unittest.TestCase):
    """The two pulls have to point in opposite directions, and they have to be
    able to disagree — otherwise there is no trade-off, only a preference."""

    def test_a_dark_resident_is_pulled_towards_the_unfair_share(self):
        agent = _dark()
        situation = moral_context(agent, "独自加班", "工位")
        _pro, exploitative = moral_fit(agent, {"exploitative"}, cost=0.0, gain=0.8, **situation)
        self.assertGreater(exploitative, 0.0)

    def test_a_communal_resident_is_pulled_towards_helping(self):
        agent = _saint()
        situation = moral_context(agent, "工作会议", "办公室")
        prosocial, _exploitative = moral_fit(agent, {"prosocial"}, cost=0.5, gain=0.0, **situation)
        self.assertGreater(prosocial, 0.0)

    def test_a_communal_resident_resists_the_unfair_share(self):
        agent = _saint()
        situation = moral_context(agent, "工作会议", "办公室")
        _pro, exploitative = moral_fit(agent, {"exploitative"}, cost=0.0, gain=0.8, **situation)
        self.assertLess(exploitative, 0.0)

    def test_a_costly_good_deed_pulls_less_than_a_free_one(self):
        agent = _saint()
        situation = moral_context(agent, "工作会议", "办公室")
        cheap, _ = moral_fit(agent, {"prosocial"}, cost=0.0, **situation)
        costly, _ = moral_fit(agent, {"prosocial"}, cost=0.9, **situation)
        self.assertGreater(cheap, costly)

    def test_a_witness_suppresses_the_unfair_share(self):
        agent = _dark()
        alone = exploitative_trigger(agent, witness=0.1, opportunity=1.0)
        watched = exploitative_trigger(agent, witness=1.0, opportunity=1.0)
        self.assertGreater(alone, watched)

    def test_scarcity_suppresses_helping(self):
        agent = _saint()
        rich = prosocial_trigger(agent, scarcity=0.0)
        poor = prosocial_trigger(agent, scarcity=0.9)
        self.assertGreater(rich, poor)

    def test_a_neutral_resident_never_gets_the_unfair_share_on_the_menu(self):
        neutral = exploitative_trigger(_agent(), witness=0.1, opportunity=1.0)
        dark = exploitative_trigger(_dark(), witness=0.1, opportunity=1.0)
        self.assertLess(neutral, 0.05)
        self.assertGreater(dark, 0.15)


class TestMoralLicensing(unittest.TestCase):
    """Gino & Ariely (2010): having done good deeds makes the next bad deed
    easier. This is the effect the whole credit variable exists for."""

    def test_banked_credit_raises_the_exploitative_pull(self):
        agent = _dark()
        situation = moral_context(agent, "独自加班", "工位")
        pulls = []
        for credit in (0.0, 0.3, 0.6, 0.9):
            agent["state"]["moral_credit"] = credit
            pulls.append(moral_fit(agent, {"exploitative"}, cost=0.0, gain=0.8, **situation)[1])
        self.assertEqual(pulls, sorted(pulls))
        self.assertGreater(pulls[-1], pulls[0])

    def test_banked_credit_lowers_the_prosocial_pull(self):
        agent = _saint()
        situation = moral_context(agent, "工作会议", "办公室")
        agent["state"]["moral_credit"] = 0.0
        before = moral_fit(agent, {"prosocial"}, cost=0.5, **situation)[0]
        agent["state"]["moral_credit"] = 0.9
        after = moral_fit(agent, {"prosocial"}, cost=0.5, **situation)[0]
        self.assertLess(after, before)

    def test_banked_credit_raises_the_trigger_too(self):
        agent = _dark()
        without = exploitative_trigger(agent, witness=0.3, opportunity=1.0, credit=0.0)
        with_credit = exploitative_trigger(agent, witness=0.3, opportunity=1.0, credit=0.9)
        self.assertGreater(with_credit, without)


class TestExposureSecondOrder(unittest.TestCase):
    """Freedman & Gino (2012): people who were caught acting hypocritically went
    on to behave *more* generously afterwards. In this model the credit is
    what gets spent, so the prosocial pull has to rise after an exposure."""

    def test_spending_the_credit_raises_the_prosocial_pull(self):
        agent = _saint()
        situation = moral_context(agent, "工作会议", "办公室")
        agent["state"]["moral_credit"] = 0.8
        before = moral_fit(agent, {"prosocial"}, cost=0.6, **situation)[0]
        apply_credit(agent, -0.8 * 0.6)
        after = moral_fit(agent, {"prosocial"}, cost=0.6, **situation)[0]
        self.assertGreater(after, before)

    def test_credit_is_bounded(self):
        agent = _agent()
        apply_credit(agent, 5.0)
        self.assertEqual(moral_credit_of(agent), 1.0)
        apply_credit(agent, -5.0)
        self.assertEqual(moral_credit_of(agent), 0.0)


class TestCandidates(unittest.TestCase):
    def test_a_neutral_resident_gets_no_unfair_share(self):
        agent = _agent()
        for day in range(1, 30):
            for act in candidates_for(agent, "独自加班", location="工位", day=day):
                self.assertNotIn("exploitative", moral_tags(act))

    def test_the_same_day_and_resident_give_the_same_menu(self):
        agent = _dark()
        first = candidates_for(agent, "独自加班", location="工位", day=7)
        second = candidates_for(agent, "独自加班", location="工位", day=7)
        self.assertEqual(first, second)

    def test_at_most_one_of_each_kind(self):
        agent = _dark()
        for day in range(1, 60):
            found = candidates_for(agent, "独自加班", location="工位", day=day)
            self.assertLessEqual(sum(1 for x in found if "prosocial" in moral_tags(x)), 1)
            self.assertLessEqual(sum(1 for x in found if "exploitative" in moral_tags(x)), 1)

    def test_the_wider_repertoire_hint_is_only_for_residents_with_a_lean(self):
        self.assertEqual(wider_repertoire_hint(_agent()), "")
        self.assertNotEqual(wider_repertoire_hint(_dark()), "")
        self.assertNotEqual(wider_repertoire_hint(_saint()), "")


class TestActionScoringIntegration(unittest.TestCase):
    """The two terms have to reach ``choose_action`` — and they have to stay
    invisible when the subsystem is off, so the draw is bit-identical."""

    def _choose(self, agent, options):
        from gaworld.sim import _action

        return _action.choose_action(
            agent,
            "独自加班",
            {"独自加班": list(options)},
            recall_context={"hits": []},
            return_debug=True,
        )

    def test_a_dark_resident_sees_the_moral_components(self):
        agent = _dark()
        _chosen, debug = self._choose(agent, ["继续处理手头工作", "把责任先推给对面，剩下的慢慢谈"])
        components = debug["scores"]["把责任先推给对面，剩下的慢慢谈"]["components"]
        self.assertIn("exploitative_pull", components)

    def test_a_resident_without_a_record_sees_no_moral_component(self):
        agent = _agent()
        _chosen, debug = self._choose(agent, ["继续处理手头工作", "把责任先推给对面，剩下的慢慢谈"])
        for entry in debug["scores"].values():
            self.assertNotIn("exploitative_pull", entry["components"])
            self.assertNotIn("prosocial_pull", entry["components"])


class TestConfiguration(unittest.TestCase):
    def test_the_whole_subsystem_is_off_by_default(self):
        self.assertFalse(CONFIG["moral"]["enabled"])

    def test_the_channels_default_to_rules_only(self):
        channels = CONFIG["moral"]["channels"]
        self.assertTrue(channels["rules"])
        self.assertFalse(channels["prompt"])
        self.assertFalse(channels["voice"])

    def test_the_plugin_is_a_builtin(self):
        from gaworld.plugins import builtin_plugins

        self.assertIn("moral", [p.id for p in builtin_plugins()])


class _Bus:
    def __init__(self):
        self.handlers = {}

    def on(self, event, handler, priority=0):
        self.handlers.setdefault(event, []).append(handler)

    def emit(self, event, payload):
        for handler in self.handlers.get(event, []):
            handler(payload)

    def collect(self, event, payload):
        out = []
        for handler in self.handlers.get(event, []):
            out.extend(handler(payload) or [])
        return out

    def filter(self, event, value, payload):
        for handler in self.handlers.get(event, []):
            result = handler(value, payload)
            if result is not None:
                value = result
        return value


class _Recorder:
    def __init__(self):
        self.records = []

    def record(self, kind, payload):
        self.records.append((kind, payload))


class _Ctx:
    def __init__(self, config):
        self.config = config
        self.bus = _Bus()
        self.recorder = _Recorder()
        self.agents = []

    def agent_ext(self, agent, plugin_id):
        return agent.setdefault("ext", {}).setdefault(plugin_id, {})


class TestPlugin(unittest.TestCase):
    def _run(self, overrides=None, agents=None):
        from gaworld.moral.plugin import MoralPlugin

        config = deepcopy(CONFIG)
        config["moral"] = deepcopy(CONFIG["moral"])
        config["moral"]["enabled"] = True
        config["moral"]["profile_path"] = ""
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        config["moral"]["output_dir"] = os.path.join(scratch.name, "moral")
        config["moral"].update(overrides or {})
        ctx = _Ctx(config)
        plugin = MoralPlugin()
        plugin.setup(ctx)
        agents = agents if agents is not None else [_agent(i) for i in range(1, 21)]
        ctx.agents = agents
        ctx.bus.emit("agents.built", {"sim": ctx, "agents": agents})
        return ctx, agents

    def test_seeds_every_agent_with_scores_and_channels(self):
        _, agents = self._run()
        for agent in agents:
            record = agent["ext"]["moral"]
            self.assertEqual(record["source"], "prior_sampled")
            self.assertIn("rules", record["channels"])
            for dim in DIMENSIONS:
                self.assertLessEqual(abs(record[dim]), 2.5)

    def test_disabled_seeds_nothing(self):
        _, agents = self._run({"enabled": False})
        self.assertTrue(all("moral" not in a.get("ext", {}) for a in agents))

    def test_the_prior_keeps_psychopathy_rare(self):
        """The prior's means are not zero on purpose: psychopathy is a rare
        construct and rescaling that away would flatten the skew the whole
        construct is about."""
        from gaworld.moral.plugin import sample_prior

        drawn = sample_prior(list(range(1, 401)), 20261122)
        psych = sorted(values["psych"] for values in drawn.values())
        self.assertLess(psych[0], -1.0)
        self.assertLess(psych[len(psych) // 2], -0.2)
        self.assertLess(sum(1 for v in psych if v > 1.0), 20)

    def test_a_resident_keeps_their_character_whoever_else_is_in_the_run(self):
        """The prior is keyed by agent id, not by position on the roster. If it
        were positional, running agents [4, 5, 6] and then [4, 6] would give
        resident 6 a different moral character the second time — and the whole
        point of a trait is that it is decided before the run."""
        from gaworld.moral.plugin import sample_prior

        together = sample_prior([4, 5, 6], 20261122)
        apart = sample_prior([4, 6], 20261122)
        self.assertEqual(together[4], apart[4])
        self.assertEqual(together[6], apart[6])

    def test_the_plugin_gives_the_same_resident_the_same_scores_in_a_smaller_run(self):
        _, wide = self._run(agents=[_agent(i) for i in (4, 5, 6)])
        _, narrow = self._run(agents=[_agent(i) for i in (4, 6)])
        wide_scores = {a["id"]: a["ext"]["moral"] for a in wide}
        narrow_scores = {a["id"]: a["ext"]["moral"] for a in narrow}
        for agent_id in (4, 6):
            with self.subTest(agent=agent_id):
                for dim in DIMENSIONS:
                    self.assertEqual(wide_scores[agent_id][dim], narrow_scores[agent_id][dim])

    def test_the_scores_in_force_are_written_out(self):
        ctx, agents = self._run()
        path = os.path.join(ctx.config["moral"]["output_dir"], "agent_moral.csv")
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as handle:
            rows = handle.read()
        for agent in agents:
            self.assertIn(str(agent["id"]), rows)

    def test_the_plugin_contributes_candidates(self):
        ctx, agents = self._run()
        found = ctx.bus.collect(
            "action.candidates",
            {"agent": agents[0], "activity": "独自加班", "location": "工位", "day": 1},
        )
        self.assertIsInstance(found, list)

    def test_a_good_deed_banks_credit(self):
        ctx, agents = self._run()
        agent = agents[0]
        ctx.bus.filter(
            "action.selected",
            "主动替值班的同事顶一段班",
            {"agent": agent, "activity": "上班", "location": "办公室", "day": 1},
        )
        self.assertGreater(moral_credit_of(agent), 0.0)
        kinds = [kind for kind, _payload in ctx.recorder.records]
        self.assertIn("moral.prosocial", kinds)

    def test_an_unfair_share_spends_the_credit_and_may_expose(self):
        ctx, agents = self._run()
        agent = agents[0]
        apply_credit(agent, 0.9)
        ctx.bus.filter(
            "action.selected",
            "把责任先推给对面，剩下的慢慢谈",
            {"agent": agent, "activity": "上班", "location": "办公室", "day": 1},
        )
        kinds = [kind for kind, _payload in ctx.recorder.records]
        self.assertIn("moral.transgression", kinds)
        self.assertLess(moral_credit_of(agent), 0.9)

    def test_the_observer_does_not_rewrite_the_action(self):
        ctx, agents = self._run()
        result = ctx.bus.filter(
            "action.selected",
            "继续处理手头工作",
            {"agent": agents[0], "activity": "上班", "location": "办公室", "day": 1},
        )
        self.assertEqual(result, "继续处理手头工作")

    def test_credit_fades_over_the_days(self):
        ctx, agents = self._run()
        agent = agents[0]
        apply_credit(agent, 0.5)
        before = moral_credit_of(agent)
        ctx.bus.emit("on_day_end", {"agents": agents})
        self.assertLess(moral_credit_of(agent), before)

    def test_the_fade_is_proportional_not_a_flat_cutoff(self):
        """A flat subtraction reaches zero after a fixed number of days and
        turns the credit into a cutoff; a fade has to approach zero."""
        ctx, agents = self._run()
        agent = agents[0]
        apply_credit(agent, 1.0)
        for _day in range(20):
            ctx.bus.emit("on_day_end", {"agents": agents})
        self.assertGreater(moral_credit_of(agent), 0.0)

    def test_a_long_period_fades_the_credit_further(self):
        """In long-horizon fast-forward one day-end emission can cover a
        month or a year; a year-old good deed should not license anything."""
        ctx, agents = self._run()
        one_day, a_year = agents[0], agents[1]
        apply_credit(one_day, 1.0)
        apply_credit(a_year, 1.0)
        ctx.bus.emit("on_day_end", {"agents": [one_day], "period_days": 1})
        ctx.bus.emit("on_day_end", {"agents": [a_year], "period_days": 365})
        self.assertGreater(moral_credit_of(one_day), moral_credit_of(a_year))


class TestEndToEnd(unittest.TestCase):
    """The layer has to survive a real simulation, not only the unit tests.

    The unit tests exercise the plugin against a fake bus. This one runs the
    actual simulator for a day against the mocked LLM, because the plugin's
    wiring is the part most likely to rot: it hooks ``agents.built``,
    ``action.candidates`` and ``action.selected``, and none of those exist in
    a hand-built context.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        original_cwd = os.getcwd()
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        data_src = os.path.join(repo_root, "data")
        if os.path.isdir(data_src):
            shutil.copytree(data_src, os.path.join(self.tmp.name, "data"))
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, original_cwd)

    def test_a_day_of_simulation_seeds_and_records_the_moral_layer(self):
        import generative_city_sim as sim
        from gaworld.settings import CONFIG
        from tests.fixtures.mock_llm import install

        # Put every key this test touches back the way it was. Leaving the
        # moral subsystem switched on in the global CONFIG leaks into every
        # test that runs after this one — and the contract this subsystem
        # keeps is "off by default", so a test that silently turns it on
        # breaks the very thing the suite is supposed to protect.
        #
        # The snapshot has to be taken *before* the first write, or it
        # captures the modified values and restores them faithfully.
        touched = [
            "agent_ids",
            "sim_days",
            "stateful",
            "simulate_realtime",
            "seconds_per_day",
            "moral",
            "news",
            "intervention",
            "external_environment_service",
            "distributed",
            "visualization",
            "life_events",
            "external_rag",
            "human_realism",
        ]
        saved = {key: deepcopy(CONFIG.get(key)) for key in touched}

        def _restore() -> None:
            for key, value in saved.items():
                CONFIG[key] = value

        self.addCleanup(_restore)

        CONFIG["agent_ids"] = [4, 5]
        CONFIG["sim_days"] = 1
        CONFIG["stateful"] = False
        CONFIG["simulate_realtime"] = False
        CONFIG["seconds_per_day"] = 1
        CONFIG["moral"] = dict(CONFIG["moral"])
        CONFIG["moral"]["enabled"] = True
        for key in (
            "news",
            "intervention",
            "external_environment_service",
            "distributed",
            "visualization",
            "life_events",
            "external_rag",
        ):
            if isinstance(CONFIG.get(key), dict):
                CONFIG[key] = dict(CONFIG[key])
                CONFIG[key]["enabled"] = False
        if isinstance(CONFIG.get("human_realism"), dict):
            CONFIG["human_realism"] = dict(CONFIG["human_realism"])
            CONFIG["human_realism"]["enabled"] = False

        sim.AGENT_IDS = [4, 5]
        sim.SIM_DAYS = 1
        sim.STATEFUL = False
        sim.SIMULATE_REALTIME = False
        sim.SECONDS_PER_DAY = 1
        sim.NEWS_ENABLED = False
        sim.INTERVENTION_ENABLED = False
        sim.HUMAN_REALISM_ENABLED = False
        sim.VISUALIZATION_ENABLED = False
        sim.LIFE_EVENTS_ENABLED = False
        sim.LONG_RUN_ENABLED = False

        with install():
            try:
                sim.run_simulation()
            except SystemExit as exc:  # pragma: no cover - a failure path
                self.fail(f"run_simulation exited unexpectedly: {exc}")

        records = os.path.join(
            self.tmp.name,
            CONFIG.get("records", {}).get("output_dir", "output/records"),
            "moral.seeded.jsonl",
        )
        self.assertTrue(os.path.exists(records), f"{records} not written")
        with open(records, encoding="utf-8") as handle:
            rows = [json.loads(line) for line in handle if line.strip()]
        self.assertTrue(rows)
        self.assertEqual(rows[0]["agents"], 2)

        # ``os.path.join`` with an absolute second argument discards the first,
        # so this reads the developer's or a sibling test's directory when
        # CONFIG carries an absolute path — which is exactly what the
        # end-to-end smoke test does for the same reason.
        audit = os.path.join(self.tmp.name, CONFIG["moral"]["output_dir"], "agent_moral.csv")
        self.assertTrue(os.path.exists(audit), f"{audit} not written")
        with open(audit, encoding="utf-8") as handle:
            body = handle.read()
        for agent_id in (4, 5):
            self.assertIn(str(agent_id), body)


class TestPromptChannels(unittest.TestCase):
    """The prompt and voice channels have to actually reach a prompt.

    A documented channel that no call site reads is worse than no channel:
    the operator turns it on, sees nothing change, and concludes the layer
    is broken.
    """

    def test_the_moral_paragraph_is_absent_when_the_channel_is_off(self):
        """The splice must be an empty list, so the prompt is byte-identical."""
        agent = _agent(
            traits={"mach": 1.6, "narc": 1.4, "psych": 1.5, "communal": -1.0}, channels=("rules", "voice")
        )
        self.assertEqual(moral_extra(agent, "action"), [])

    def test_the_moral_paragraph_reaches_the_prompt_when_the_channel_is_on(self):
        agent = _agent(
            traits={"mach": 1.6, "narc": 1.4, "psych": 1.5, "communal": -1.0}, channels=("rules", "prompt")
        )
        extra = moral_extra(agent, "action")
        self.assertEqual(len(extra), 1)
        self.assertTrue(extra[0].strip())

    def test_the_splice_leaves_the_personality_line_where_it_was(self):
        """The personality subsystem's guard requires every prompt site to
        render the profile through ``personality_line(agent, "<scene>")``; the
        moral paragraph is spliced in *alongside* it, never instead of it."""
        from gaworld.personality import personality_line

        agent = _agent(traits={"communal": 2.0}, channels=("prompt",))
        base = personality_line(agent, "action")
        joined = "\n".join([base, *moral_extra(agent, "action")])
        self.assertTrue(joined.startswith(base))
        self.assertGreater(len(joined), len(base))

    def test_a_resident_without_a_record_sees_no_moral_paragraph(self):
        agent = _agent()
        self.assertEqual(moral_extra(agent, "action"), [])

    def test_the_voice_channel_is_its_own_scene(self):
        """The diary reads the `voice` scene and the decision prompts read
        `prompt`; an agent with only one of them enabled must show it in
        exactly one place."""
        prompt_only = _agent(traits={"communal": 2.0}, channels=("prompt",))
        voice_only = _agent(traits={"communal": 2.0}, channels=("voice",))
        # The decision scene is gated on `prompt`.
        self.assertNotEqual(moral_line(prompt_only, "action"), "")
        self.assertEqual(moral_line(voice_only, "action"), "")
        # The diary scene is gated on `voice`.
        self.assertNotEqual(moral_line(voice_only, "diary"), "")
        self.assertEqual(moral_line(prompt_only, "diary"), "")


if __name__ == "__main__":
    unittest.main()
