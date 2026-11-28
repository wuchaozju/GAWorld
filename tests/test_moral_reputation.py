"""Layer D — the reputation a caught dark act costs.

The layers below this one (A: the trait, B: the trade-off, and the moral
credit that comes with it) all punish the resident *against themselves*. This
file pins the part that punishes them against their **neighbours**: the
betrayal is written onto the tie, the news travels through the social graph,
and the people who were told cost the actor less trust than the people who
saw it.

Three things make this layer easy to get wrong, and each has a test here:

* **The effect has to land somewhere the decision loop already reads.** It
  does — trust, friction and closeness are the three scalars
  ``_social_relationship_snapshot`` hands to ``choose_action``. A reputation
  layer that wrote to a new place would be inert.
* **The news has to be bounded.** Unbounded gossip turns one betrayal into
  the destruction of every tie the actor has, which is a different and much
  more violent world than the one being modelled.
* **The same news must not count twice.** A resident told the same thing by
  two people, or told it secondhand and then shown the evidence, has not been
  hurt twice.
"""

from __future__ import annotations

import copy
import os
import tempfile
import unittest
from copy import deepcopy

from gaworld.moral.reputation import (
    REPUTATION_DEFAULTS,
    SOURCE_DIRECT,
    SOURCE_HEARSAY,
    apply_betrayal,
    betrayal_of,
    decay_betrayal,
    ensure_reputation_fields,
    history_of,
    signature_for,
    witness_candidates,
)
from gaworld.moral.traits import DIMENSIONS
from gaworld.settings import CONFIG


def _tie(closeness=0.5, trust=0.5, friction=0.5, obligation=0.5, **extra):
    item = {
        "closeness": closeness,
        "trust": trust,
        "friction": friction,
        "obligation": obligation,
    }
    item.update(extra)
    return item


def _agent(agent_id, relationships=None, traits=None, **state):
    agent = {
        "id": agent_id,
        "name": f"resident{agent_id}",
        "state": {
            "stress": 0.5,
            "emotion": 0.55,
            "econ_security": 0.5,
            "self_control": 0.6,
            "moral_credit": 0.0,
            **state,
        },
        "relationships": relationships or {},
    }
    if traits is not None:
        record = {"v": 1, "source": "test", "channels": ["rules", "prompt", "voice"]}
        record.update(dict.fromkeys(DIMENSIONS, 0.0))
        record.update(traits)
        agent["ext"] = {"moral": record}
    return agent


_DARK = {"mach": 1.6, "narc": 1.4, "psych": 1.5, "communal": -1.0}


class TestBetrayalBookkeeping(unittest.TestCase):
    """What one betrayal does to one tie."""

    def test_trust_falls_and_friction_rises(self):
        tie = _tie(trust=0.6, friction=0.3, closeness=0.8)
        record = apply_betrayal(
            tie,
            day=3,
            action="插队占便宜",
            severity=1.0,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 3, "插队占便宜"),
        )
        self.assertIsNotNone(record)
        self.assertLess(tie["trust"], 0.6)
        self.assertGreater(tie["friction"], 0.3)

    def test_closeness_barely_moves(self):
        """One betrayal damages a tie; it does not delete it."""
        tie = _tie(closeness=0.8, trust=0.6, friction=0.3)
        apply_betrayal(
            tie,
            day=3,
            action="占便宜",
            severity=1.0,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 3, "占便宜"),
        )
        self.assertGreater(tie["closeness"], 0.7)

    def test_a_bigger_advantage_costs_more(self):
        small = _tie(trust=0.6, friction=0.3)
        large = _tie(trust=0.6, friction=0.3)
        apply_betrayal(
            small,
            day=1,
            action="小便宜",
            severity=0.2,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 1, "小便宜"),
        )
        apply_betrayal(
            large,
            day=1,
            action="大便宜",
            severity=0.9,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 1, "大便宜"),
        )
        self.assertLess(large["trust"], small["trust"])

    def test_the_same_news_is_not_banked_twice(self):
        tie = _tie(trust=0.6, friction=0.3)
        signature = signature_for(1, 3, "占便宜")
        first = apply_betrayal(
            tie,
            day=3,
            action="占便宜",
            severity=1.0,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature,
        )
        trust_after_first = tie["trust"]
        second = apply_betrayal(
            tie,
            day=3,
            action="占便宜",
            severity=1.0,
            source=SOURCE_HEARSAY,
            from_id=1,
            signature=signature,
        )
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(tie["trust"], trust_after_first)
        self.assertEqual(len(history_of(tie)), 1)

    def test_a_harmless_act_is_not_recorded(self):
        tie = _tie(trust=0.6)
        record = apply_betrayal(
            tie,
            day=1,
            action="小事",
            severity=0.0,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 1, "小事"),
        )
        self.assertIsNone(record)
        self.assertEqual(history_of(tie), [])

    def test_the_history_is_capped(self):
        tie = _tie()
        for day in range(1, 12):
            apply_betrayal(
                tie,
                day=day,
                action=f"占便宜{day}",
                severity=0.5,
                source=SOURCE_DIRECT,
                from_id=1,
                signature=signature_for(1, day, f"占便宜{day}"),
                max_history=4,
            )
        self.assertEqual(len(history_of(tie)), 4)

    def test_the_score_cools_but_the_history_stays(self):
        tie = _tie()
        apply_betrayal(
            tie,
            day=1,
            action="占便宜",
            severity=1.0,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 1, "占便宜"),
        )
        before = betrayal_of(tie)
        decay_betrayal(tie, 0.5, 1)
        self.assertLess(betrayal_of(tie), before)
        self.assertEqual(len(history_of(tie)), 1)

    def test_the_fade_is_proportional_not_a_flat_cutoff(self):
        tie = _tie()
        apply_betrayal(
            tie,
            day=1,
            action="占便宜",
            severity=1.0,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 1, "占便宜"),
        )
        decay_betrayal(tie, 0.5, 1)
        first = betrayal_of(tie)
        decay_betrayal(tie, 0.5, 1)
        self.assertLess(betrayal_of(tie), first)
        self.assertGreater(betrayal_of(tie), 0.0)

    def test_the_fields_are_added_without_touching_what_is_there(self):
        tie = _tie(trust=0.7)
        ensure_reputation_fields(tie)
        ensure_reputation_fields(tie)
        self.assertEqual(tie["trust"], 0.7)
        self.assertEqual(betrayal_of(tie), 0.0)
        self.assertEqual(history_of(tie), [])


class TestWitnessSelection(unittest.TestCase):
    """Who was in a position to see it."""

    def test_the_closest_ties_come_first(self):
        agent = _agent(
            1,
            relationships={
                "2": _tie(closeness=0.3),
                "3": _tie(closeness=0.9),
                "4": _tie(closeness=0.6),
            },
        )
        keys = [key for key, _closeness in witness_candidates(agent)]
        self.assertEqual(keys[:2], ["3", "4"])

    def test_the_limit_is_respected(self):
        agent = _agent(
            1,
            relationships={"2": _tie(closeness=0.9), "3": _tie(closeness=0.8), "4": _tie(closeness=0.7)},
        )
        keys = witness_candidates(agent, max_witnesses=2)
        self.assertEqual(len(keys), 2)

    def test_a_tie_with_no_interaction_history_is_not_a_witness(self):
        agent = _agent(1, relationships={"2": {"trust": 0.5}})
        self.assertEqual(witness_candidates(agent), [])

    def test_a_resident_with_no_ties_has_no_witnesses(self):
        self.assertEqual(witness_candidates(_agent(1)), [])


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


class TestPropagation(unittest.TestCase):
    """The news travelling through the social graph."""

    def _world(self):
        """A small social graph.

        ``1`` acts. ``2`` is close to ``1`` and sees it. ``4`` is close to
        ``2`` and hears about it. ``3`` is close to ``1`` but has no tie to
        ``2``, so ``3`` is a direct witness only.
        """
        actor = _agent(
            1,
            relationships={"2": _tie(closeness=0.9), "3": _tie(closeness=0.7)},
            traits=_DARK,
        )
        witness = _agent(
            2,
            relationships={"1": _tie(closeness=0.9), "4": _tie(closeness=0.8)},
        )
        other_witness = _agent(3, relationships={"1": _tie(closeness=0.7)})
        bystander = _agent(4, relationships={"1": _tie(closeness=0.2)})
        return actor, witness, other_witness, bystander

    def _plugin(self, agents, reputation=None):
        from gaworld.moral.plugin import MoralPlugin

        config = deepcopy(CONFIG)
        config["moral"] = deepcopy(CONFIG["moral"])
        config["moral"]["enabled"] = True
        config["moral"]["profile_path"] = ""
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        config["moral"]["output_dir"] = os.path.join(scratch.name, "moral")
        if reputation:
            config["moral"]["reputation"] = deepcopy(config["moral"]["reputation"])
            config["moral"]["reputation"].update(reputation)
        ctx = _Ctx(config)
        plugin = MoralPlugin()
        plugin.setup(ctx)
        ctx.agents = agents
        ctx.bus.emit("agents.built", {"sim": ctx, "agents": agents})
        return ctx, plugin

    def test_a_witness_loses_trust_in_the_actor(self):
        actor, witness, _other, _bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness])
        arrivals = plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        self.assertTrue(arrivals)
        tie = witness["relationships"]["1"]
        self.assertLess(tie["trust"], 0.5)
        self.assertGreater(tie["friction"], 0.5)
        self.assertEqual(len(history_of(tie)), 1)
        self.assertEqual(history_of(tie)[0]["source"], SOURCE_DIRECT)

    def test_the_news_reaches_somebody_who_was_not_there(self):
        actor, witness, _other, bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness, bystander], {"gossip_probability": 1.0})
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        tie = bystander["relationships"]["1"]
        self.assertLess(tie["trust"], 0.5)
        self.assertEqual(history_of(tie)[0]["source"], SOURCE_HEARSAY)

    def test_hearsay_costs_less_than_seeing_it(self):
        actor, witness, _other, bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness, bystander], {"gossip_probability": 1.0})
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        seen = witness["relationships"]["1"]["trust"]
        heard = bystander["relationships"]["1"]["trust"]
        self.assertGreater(heard, seen)

    def test_the_news_stops_after_the_hop_limit(self):
        actor, witness, _other, bystander = self._world()
        _ctx, plugin = self._plugin(
            [actor, witness, bystander],
            {"gossip_probability": 1.0, "max_hops": 1},
        )
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        self.assertEqual(history_of(bystander["relationships"]["1"]), [])

    def test_a_witness_who_keeps_it_to_themselves_spreads_nothing(self):
        actor, witness, _other, bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness, bystander], {"gossip_probability": 0.0})
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        self.assertEqual(history_of(bystander["relationships"]["1"]), [])

    def test_a_private_act_has_no_witnesses(self):
        actor, witness, _other, _bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness])
        arrivals = plugin._spread_reputation(actor, "插队占便宜", 4, 0.0)
        self.assertEqual(arrivals, [])
        self.assertEqual(history_of(witness["relationships"]["1"]), [])

    def test_a_witness_who_kept_it_to_themselves_does_not_close_off_the_target(self):
        """One person staying quiet must not stop anybody else from telling.

        The reachability mark belongs *after* the draw, not before it: if a
        holder who kept it to themselves marked the target as "already
        handled", every other path to that target would be closed off and
        the news would silently die on the way.
        """
        from gaworld.moral.traits import uniform

        actor = _agent(
            1,
            relationships={"2": _tie(closeness=0.9), "3": _tie(closeness=0.8)},
            traits=_DARK,
        )
        # Each of them has the target as their closest tie, so the target is
        # the first name on their gossip list.
        first = _agent(2, relationships={"1": _tie(closeness=0.3), "4": _tie(closeness=0.7)})
        second = _agent(3, relationships={"1": _tie(closeness=0.3), "4": _tie(closeness=0.7)})
        target = _agent(4, relationships={"1": _tie(closeness=0.2)})

        day, action = 5, "插队占便宜"
        key = "4"
        draws = [(uniform(who, f"moral:gossip:{day}:{action}:{key}"), who) for who in (first, second)]
        draws.sort(key=lambda pair: pair[0])
        talk_u, talkative = draws[0]
        quiet_u, quiet = draws[1]
        # A probability strictly between the two draws: the smaller one tells,
        # the larger one keeps it to themselves.
        probability = (talk_u + quiet_u) / 2.0

        _ctx, plugin = self._plugin(
            [actor, quiet, talkative, target],
            {"gossip_probability": probability},
        )
        plugin._spread_reputation(actor, action, day, 1.0)
        self.assertEqual(len(history_of(target["relationships"]["1"])), 1)

    def test_the_same_news_travels_only_once(self):
        actor, witness, _other, bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness, bystander], {"gossip_probability": 1.0})
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        trust_after_first = bystander["relationships"]["1"]["trust"]
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        self.assertEqual(bystander["relationships"]["1"]["trust"], trust_after_first)
        self.assertEqual(len(history_of(bystander["relationships"]["1"])), 1)

    def test_the_reputation_layer_can_be_switched_off_on_its_own(self):
        actor, witness, _other, _bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness], {"enabled": False})
        before = copy.deepcopy(witness["relationships"]["1"])
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        self.assertEqual(witness["relationships"]["1"], before)

    def test_the_tie_is_what_the_decision_loop_reads(self):
        """The whole point: trust and friction are the scalars the loop uses."""
        actor, witness, _other, _bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness])
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        tie = witness["relationships"]["1"]
        snapshot = {
            "obligation": tie["obligation"],
            "friction": tie["friction"],
            "support": tie["closeness"],
        }
        self.assertGreater(snapshot["friction"], 0.5)

    def test_the_arrivals_are_written_out_for_the_operator(self):
        actor, witness, _other, bystander = self._world()
        _ctx, plugin = self._plugin([actor, witness, bystander], {"gossip_probability": 1.0})
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        plugin._flush_reputation()
        path = os.path.join(plugin._cfg["output_dir"], "reputation.csv")
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as handle:
            rows = handle.read().strip().split("\n")
        self.assertEqual(len(rows), 3)
        self.assertIn("source", rows[0])

    def test_the_day_end_cools_the_betrayal(self):
        actor, witness, _other, _bystander = self._world()
        ctx, plugin = self._plugin([actor, witness])
        plugin._spread_reputation(actor, "插队占便宜", 4, 1.0)
        tie = witness["relationships"]["1"]
        hot = betrayal_of(tie)
        ctx.bus.emit("on_day_end", {"agents": [actor, witness], "period_days": 1})
        self.assertLess(betrayal_of(tie), hot)
        self.assertEqual(len(history_of(tie)), 1)


class TestTheDecisionLoopActuallySeesIt(unittest.TestCase):
    """The point of landing the effect on the tie.

    This is the test that would fail if the reputation layer had been
    written somewhere the decision loop never reads — a new state key, a new
    prompt segment, a counter on the actor. It builds a tie the way the
    social subsystem builds it and then reads the snapshot back the way
    ``choose_action`` reads it.
    """

    def _real_tie(self, actor_id):
        from gaworld.social.network import ensure_relationship_schema

        item = ensure_relationship_schema(
            {"closeness": 0.62, "trust": 0.55, "obligation": 0.48, "friction": 0.30},
            role="colleague",
            current_day=3,
        )
        return item

    def test_the_snapshot_the_decision_loop_reads_moves(self):
        from gaworld.sim._memory_recall import _social_relationship_snapshot

        holder = _agent(2)
        holder["relationships"]["1"] = self._real_tie(1)
        holder["_recent_social_partners"] = [1]

        before = _social_relationship_snapshot(holder)
        apply_betrayal(
            holder["relationships"]["1"],
            day=4,
            action="插队占便宜",
            severity=0.8,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 4, "插队占便宜"),
        )
        after = _social_relationship_snapshot(holder)

        self.assertGreater(after["friction"], before["friction"])
        self.assertLess(after["support"], before["support"])

    def test_the_rest_of_the_relationship_survives(self):
        """The social subsystem owns the tie; the moral layer borrows two keys."""
        holder = _agent(2)
        holder["relationships"]["1"] = self._real_tie(1)
        tie = holder["relationships"]["1"]
        apply_betrayal(
            tie,
            day=4,
            action="插队占便宜",
            severity=0.8,
            source=SOURCE_DIRECT,
            from_id=1,
            signature=signature_for(1, 4, "插队占便宜"),
        )
        for key in ("kind", "role", "tie_origin", "channels", "decay_rate", "last_contact_day"):
            self.assertIn(key, tie)
        self.assertEqual(tie["role"], "colleague")
        self.assertEqual(tie["obligation"], 0.48)


class TestTheContractThatMatters(unittest.TestCase):
    """Off means off, byte for byte."""

    def test_the_reputation_defaults_are_sane(self):
        self.assertGreater(REPUTATION_DEFAULTS["max_witnesses"], 0)
        self.assertLessEqual(REPUTATION_DEFAULTS["max_hops"], 3)
        self.assertLess(REPUTATION_DEFAULTS["hearsay_factor"], 1.0)
        self.assertLess(REPUTATION_DEFAULTS["closeness_hit"], REPUTATION_DEFAULTS["trust_hit"])

    def test_the_reputation_layer_rides_the_rules_channel(self):
        config = deepcopy(CONFIG)
        self.assertIn("reputation", config["moral"])
        self.assertTrue(config["moral"]["reputation"]["enabled"])
        self.assertIn("rules", config["moral"]["channels"])
        self.assertFalse(config["moral"]["enabled"])

    def test_the_whole_subsystem_is_off_by_default(self):
        """A run without the moral layer must not grow a betrayal field."""
        self.assertFalse(CONFIG["moral"]["enabled"])


if __name__ == "__main__":
    unittest.main()
