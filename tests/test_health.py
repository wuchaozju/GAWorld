"""健康子系统（``gaworld/health/``）的测试。

覆盖四件事：

1. **模型**：基线、随时间的漂移、事件的即时影响、医疗决策；
2. **通道**：健康落在 ``agent["state"]`` 里，所以提示词、状态 CSV、并行世界
   分析都能直接读到；事件插件直接写 ``state`` 时不会被健康明细覆盖；
3. **联动**：看病、买药、体检、请假，以及医疗支出进经济的守恒闭环；
4. **可复现**：同一颗种子必然得到同一份健康历史。
"""

from __future__ import annotations

import random
import unittest

from gaworld.health import model as m
from gaworld.health.plugin import HealthPlugin
from gaworld.kernel import build_kernel


def _agent(agent_id: int = 1, age: int = 40, **state) -> dict:
    base = {"stress": 0.5, "fatigue_debt": 0.3, "social_need": 0.4, "emotion": 0.5}
    base.update(state)
    return {"id": agent_id, "name": f"居民{agent_id}", "age": age, "state": base}


class TestBaseline(unittest.TestCase):
    def test_baseline_lands_in_state_and_in_range(self):
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        self.assertIn(m.PHYS_KEY, agent["state"])
        self.assertIn(m.MENTAL_KEY, agent["state"])
        for key in (m.PHYS_KEY, m.MENTAL_KEY, m.CHRONIC_KEY):
            self.assertTrue(0.0 <= agent["state"][key] <= 1.0)

    def test_age_lowers_the_physical_baseline(self):
        young = m.phys_baseline(25, m.DEFAULT_CONFIG)
        old = m.phys_baseline(75, m.DEFAULT_CONFIG)
        self.assertGreater(young, old)

    def test_same_seed_gives_the_same_chronic_set(self):
        one, two = _agent(7), _agent(7)
        m.initial_health(one, random.Random("health:42:7"), m.DEFAULT_CONFIG)
        m.initial_health(two, random.Random("health:42:7"), m.DEFAULT_CONFIG)
        self.assertEqual(m.health_ext(one)["chronic"], m.health_ext(two)["chronic"])

    def test_neuroticism_lowers_the_mental_baseline(self):
        calm = _agent()
        anxious = _agent()
        anxious["traits"] = {"neuroticism": 2.0}
        m.initial_health(calm, random.Random("a"), m.DEFAULT_CONFIG)
        m.initial_health(anxious, random.Random("a"), m.DEFAULT_CONFIG)
        self.assertLess(
            m.health_ext(anxious)["mental"],
            m.health_ext(calm)["mental"],
        )


class TestTime(unittest.TestCase):
    def test_health_relaxes_toward_its_target(self):
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        agent["state"][m.PHYS_KEY] = 0.30  # 突然垮下来
        for day in range(1, 61):
            m.daily_update(agent, day, m.DEFAULT_CONFIG, random.Random(f"{day}"))
        self.assertGreater(agent["state"][m.PHYS_KEY], 0.30)

    def test_stress_drags_the_mental_target_down(self):
        calm, tense = _agent(1), _agent(2)
        tense["state"]["stress"] = 0.95
        for agent in (calm, tense):
            m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        for day in range(1, 31):
            m.daily_update(calm, day, m.DEFAULT_CONFIG, random.Random(f"{day}"))
            m.daily_update(tense, day, m.DEFAULT_CONFIG, random.Random(f"{day}"))
        self.assertGreater(calm["state"][m.MENTAL_KEY], tense["state"][m.MENTAL_KEY])

    def test_a_chronic_condition_appears_over_a_long_horizon(self):
        agent = _agent(age=65)
        config = dict(m.DEFAULT_CONFIG)
        config["chronic_onset_daily_probability"] = 0.05
        m.initial_health(agent, random.Random("x"), config)
        found = False
        for day in range(1, 366):
            changes = m.daily_update(agent, day, config, random.Random(f"seed:{day}"))
            if any(e["kind"] == "chronic_onset" for e in changes["events"]):
                found = True
        self.assertTrue(found, "一年之内应该有人新发慢性病")
        self.assertTrue(m.health_ext(agent)["chronic"])
        self.assertGreater(agent["state"][m.CHRONIC_KEY], 0.0)

    def test_values_stay_inside_the_unit_interval(self):
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        for day in range(1, 101):
            m.daily_update(agent, day, m.DEFAULT_CONFIG, random.Random(f"{day}"))
            m.apply_deltas(agent, {m.PHYS_KEY: -0.9, m.MENTAL_KEY: -0.9})
            for key in (m.PHYS_KEY, m.MENTAL_KEY):
                self.assertTrue(0.0 <= agent["state"][key] <= 1.0)


class TestEvents(unittest.TestCase):
    def test_bereavement_hits_the_mind(self):
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        before = agent["state"][m.MENTAL_KEY]
        deltas = m.event_health_deltas({"template_key": "bereavement", "severity": 0.8})
        m.apply_deltas(agent, deltas)
        self.assertLess(agent["state"][m.MENTAL_KEY], before)

    def test_illness_hits_the_body(self):
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        before = agent["state"][m.PHYS_KEY]
        deltas = m.event_health_deltas({"template_key": "illness", "severity": 0.7})
        m.apply_deltas(agent, deltas)
        self.assertLess(agent["state"][m.PHYS_KEY], before)

    def test_severity_scales_the_effect(self):
        mild = m.event_health_deltas({"template_key": "illness", "severity": 0.3})
        severe = m.event_health_deltas({"template_key": "illness", "severity": 0.95})
        self.assertLess(abs(mild[m.PHYS_KEY]), abs(severe[m.PHYS_KEY]))

    def test_an_event_that_carries_its_own_health_effect_is_not_doubled(self):
        event = {
            "template_key": "custom",
            "severity": 0.7,
            "impact_tags": ["health"],
            "state_effects": {m.PHYS_KEY: -0.30},
        }
        deltas = m.event_health_deltas(event)
        self.assertNotIn(m.PHYS_KEY, deltas)

    def test_an_unknown_event_without_health_tags_changes_nothing(self):
        self.assertEqual(m.event_health_deltas({"template_key": "lottery", "severity": 0.8}), {})

    def test_state_written_by_another_subsystem_is_not_overwritten(self):
        """事件插件会直接写 ``state["phys_health"]``；健康明细不能把它吃掉。"""
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        agent["state"][m.PHYS_KEY] = 0.42  # 别人写的
        m.sync_detail(agent)
        self.assertAlmostEqual(agent["state"][m.PHYS_KEY], 0.42, places=6)


class TestCarePlan(unittest.TestCase):
    def test_a_sick_resident_goes_to_the_clinic_and_pays_for_it(self):
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        m.health_ext(agent)["sick"] = {"label": "感冒", "severity": 0.6}
        actions = m.care_plan(agent, 10, m.DEFAULT_CONFIG, random.Random("x"))
        kinds = {a["kind"] for a in actions}
        self.assertIn("clinic", kinds)
        clinic = next(a for a in actions if a["kind"] == "clinic")
        self.assertGreater(clinic["cost"], 0)

    def test_chronic_patients_buy_medication_after_the_first_month(self):
        agent = _agent(age=60)
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        m.add_chronic(agent, "hypertension")
        early = m.care_plan(agent, 3, m.DEFAULT_CONFIG, random.Random("x"))
        self.assertNotIn("medicine", {a["kind"] for a in early})
        later = m.care_plan(agent, 40, m.DEFAULT_CONFIG, random.Random("x"))
        self.assertIn("medicine", {a["kind"] for a in later})

    def test_a_frail_body_means_sick_leave(self):
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        agent["state"][m.PHYS_KEY] = 0.2
        actions = m.care_plan(agent, 5, m.DEFAULT_CONFIG, random.Random("x"))
        self.assertIn("sick_leave", {a["kind"] for a in actions})

    def test_a_checkup_is_not_charged_on_day_zero(self):
        agent = _agent()
        m.initial_health(agent, random.Random("x"), m.DEFAULT_CONFIG)
        actions = m.care_plan(agent, 0, m.DEFAULT_CONFIG, random.Random("x"))
        self.assertNotIn("checkup", {a["kind"] for a in actions})


class TestPlugin(unittest.TestCase):
    def _ctx(self, tmpdir: str):
        config = {
            "health": {"enabled": True, "output_dir": tmpdir},
            "random_seed": 42,
            "records": {"output_dir": tmpdir},
        }
        ctx = build_kernel(config, load_entry_points=False)
        ctx.registry.register(HealthPlugin())
        ctx.registry.setup_all(ctx)
        return ctx

    def test_agents_built_gets_a_health_baseline(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._ctx(tmp)
            agent = _agent(3)
            ctx.bus.emit("agents.built", agents=[agent], config=ctx.config)
            self.assertIn(m.PHYS_KEY, agent["state"])
            self.assertIn(m.MENTAL_KEY, agent["state"])

    def test_a_life_event_moves_health(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._ctx(tmp)
            agent = _agent(4)
            ctx.bus.emit("agents.built", agents=[agent], config=ctx.config)
            before = agent["state"][m.PHYS_KEY]
            ctx.bus.emit(
                "state.effects",
                agent=agent,
                step={
                    "life_events": [{"template_key": "illness", "severity": 0.8, "impact_tags": ["health"]}]
                },
                day=2,
            )
            self.assertLess(agent["state"][m.PHYS_KEY], before)

    def test_a_sick_day_books_a_medical_expense(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._ctx(tmp)
            agent = _agent(5)
            agent["economy"] = {
                "daily_expense": 0.0,
                "lifetime_expense": 0.0,
                "daily_expense_by_category": {},
                "accounts": {"checking": 1000.0, "savings": 0.0},
            }
            ctx.bus.emit("agents.built", agents=[agent], config=ctx.config)
            m.health_ext(agent)["sick"] = {"label": "感冒", "severity": 0.6}
            ctx.bus.emit(
                "on_day_start",
                sim=ctx,
                agents=[agent],
                day=3,
                schedule_map={5: [("09:00", "工作"), ("12:00", "吃饭")]},
                daily_logs={},
            )
            # 钱在日结**之后**记（经济的日结会清零重记当天的分类账）。
            ctx.bus.emit(
                "on_day_end",
                sim=ctx,
                agents=[agent],
                day=3,
                daily_logs={},
            )
            self.assertGreater(agent["economy"]["daily_expense"], 0.0)
            self.assertIn("healthcare", agent["economy"]["daily_expense_by_category"])
            self.assertLess(agent["economy"]["accounts"]["checking"], 1000.0)

    def test_sick_leave_replaces_the_work_slot_but_not_meals(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._ctx(tmp)
            agent = _agent(6)
            ctx.bus.emit("agents.built", agents=[agent], config=ctx.config)
            # 身体偏弱但还没到要跑医院的程度：请假，而不是看病。
            agent["state"][m.PHYS_KEY] = 0.35
            schedule_map = {6: [("09:00", "工作"), ("12:00", "吃饭"), ("23:00", "睡觉")]}
            ctx.bus.emit(
                "on_day_start",
                sim=ctx,
                agents=[agent],
                day=4,
                schedule_map=schedule_map,
                daily_logs={},
            )
            activities = dict(schedule_map[6])
            self.assertEqual(activities["09:00"], "请假休息")
            self.assertEqual(activities["12:00"], "吃饭")
            self.assertEqual(activities["23:00"], "睡觉")

    def test_an_acute_illness_takes_the_resident_to_the_hospital(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._ctx(tmp)
            agent = _agent(11)
            ctx.bus.emit("agents.built", agents=[agent], config=ctx.config)
            m.health_ext(agent)["sick"] = {"label": "感冒", "severity": 0.6}
            schedule_map = {11: [("09:00", "工作"), ("12:00", "吃饭")]}
            ctx.bus.emit(
                "on_day_start",
                sim=ctx,
                agents=[agent],
                day=4,
                schedule_map=schedule_map,
                daily_logs={},
            )
            activities = dict(schedule_map[11])
            self.assertEqual(activities["09:00"], "就医")
            self.assertEqual(activities["12:00"], "吃饭")

    def test_perception_carries_the_health_line_only_when_it_matters(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._ctx(tmp)
            agent = _agent(8)
            ctx.bus.emit("agents.built", agents=[agent], config=ctx.config)
            m.health_ext(agent)["chronic"] = []  # 什么都没发生的健康
            healthy = ctx.bus.collect("perception.compose", sim=ctx, agent=agent)
            self.assertFalse([s for s in healthy if "健康状况" in str(s)])
            agent["state"][m.PHYS_KEY] = 0.25
            m.health_ext(agent)["phys"] = 0.25
            sick = ctx.bus.collect("perception.compose", sim=ctx, agent=agent)
            self.assertTrue([s for s in sick if "健康状况" in str(s)])


class TestComparability(unittest.TestCase):
    def test_the_health_change_has_its_own_epoch(self):
        from gaworld.core.comparability import EPOCHS

        numbers = [e.number for e in EPOCHS]
        self.assertEqual(numbers, sorted(numbers))
        self.assertEqual(len(numbers), len(set(numbers)))
        latest = EPOCHS[-1]
        self.assertEqual(latest.number, 15)
        self.assertIn("health", latest.affects)


if __name__ == "__main__":
    unittest.main()
