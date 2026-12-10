"""The public sector: governments, their policies, and what they do to a run.

What is covered, and why each matters:

* **Policies land on the rules the economy actually runs.** A government that
  only shows up in a prompt would be a label, not a policy. The derivation is
  checked against the economy's own tax and insurance functions.
* **Transfers are booked on both sides.** Benefits paid out of thin air would
  break the money-conservation audit the currency panel reports.
* **A change of government re-derives from the base.** Deriving from the
  previous government's economy would compound: welfare → minimal → welfare
  would not land back where the first welfare term was.
* **A misnamed government stops the run.** Falling back to another government
  would quietly run a different experiment.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from copy import deepcopy

from gaworld.economy import finance
from gaworld.economy.plugin import EconomyPlugin
from gaworld.kernel import build_kernel
from gaworld.public_sector import offices, policy
from gaworld.public_sector.plugin import PublicSectorPlugin
from gaworld.settings.public_sector import public_sector_settings


def _governments():
    return deepcopy(public_sector_settings()["public_sector"]["governments"])


def _agent(agent_id, job, age=35, employment=None):
    agent = {
        "id": agent_id,
        "name": f"A{agent_id}",
        "age": age,
        "job": job,
        "personality": "务实",
        "values": "稳定",
        "daily_life": "规律",
        "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5, "risk_preference": 0.5},
    }
    if employment:
        agent["employment"] = employment
    return agent


class DeriveEconomyTests(unittest.TestCase):
    def setUp(self):
        self.base = deepcopy(finance.DEFAULT_ECONOMY_CONFIG)

    def test_neutral_policies_change_nothing(self):
        derived = policy.derive_economy(self.base, _governments()["baseline"]["policies"])
        self.assertEqual(self.base, derived)

    def test_the_rate_scale_scales_the_tax_owed_exactly(self):
        derived = policy.derive_economy(self.base, {"income_tax_rate_scale": 1.3})
        for gross in (8000, 20000, 60000, 150000):
            with self.subTest(gross=gross):
                before = finance.calc_income_tax(gross, 0, self.base)
                after = finance.calc_income_tax(gross, 0, derived)
                self.assertAlmostEqual(after, before * 1.3, delta=0.02)

    def test_the_threshold_moves(self):
        derived = policy.derive_economy(self.base, {"income_tax_exemption": 9000})
        self.assertEqual(9000, derived["tax"]["monthly_exemption"])
        # 9000 gross - 1500 special deduction is under the new threshold.
        self.assertEqual(0.0, finance.calc_income_tax(10000, 0, derived))
        self.assertGreater(finance.calc_income_tax(10000, 0, self.base), 0.0)

    def test_insurance_scale_leaves_the_housing_fund_alone(self):
        derived = policy.derive_economy(self.base, {"social_insurance_rate_scale": 0.5})
        si = derived["social_insurance"]
        self.assertAlmostEqual(0.04, si["pension_rate"])
        self.assertAlmostEqual(0.01, si["medical_rate"])
        self.assertEqual(self.base["social_insurance"]["housing_fund_rate"], si["housing_fund_rate"])

    def test_reimbursement_is_clamped_and_ordered(self):
        derived = policy.derive_economy(self.base, {"medical_reimbursement": [1.4, 0.3]})
        self.assertEqual([0.3, 1.0], derived["social_insurance"]["medical_reimbursement_range"])

    def test_minimum_wage(self):
        derived = policy.derive_economy(self.base, {"min_hourly_wage": 15})
        self.assertEqual(15.0, derived["min_hourly_income"])

    def test_the_base_is_never_mutated(self):
        snapshot = deepcopy(self.base)
        policy.derive_economy(self.base, _governments()["welfare"]["policies"])
        self.assertEqual(snapshot, self.base)


class BriefTests(unittest.TestCase):
    def test_a_neutral_government_states_no_policy(self):
        text = policy.brief(_governments()["baseline"])
        self.assertIn("现行体制", text)
        self.assertNotIn("现行政策", text)

    def test_every_departure_from_neutral_is_stated(self):
        text = policy.brief(_governments()["welfare"])
        for fragment in (
            "个税起征点 6000 元/月",
            "130%",
            "医保报销 70%–95%",
            "失业救济 80 元/天",
            "养老金 120 元/天",
        ):
            self.assertIn(fragment, text)
        self.assertNotIn("。。", text)


class ValidateConfigTests(unittest.TestCase):
    def _config(self, **section):
        return {
            "public_sector": {
                "enabled": True,
                "government": "welfare",
                "governments": _governments(),
                **section,
            }
        }

    def test_off_is_never_checked(self):
        policy.validate_config({"public_sector": {"enabled": False, "government": "nope"}})

    def test_a_known_government_passes(self):
        policy.validate_config(self._config(schedule=[{"day": 3, "government": "minimal"}]))

    def test_an_unknown_government_stops_the_run(self):
        with self.assertRaisesRegex(ValueError, "nope"):
            policy.validate_config(self._config(government="nope"))
        with self.assertRaisesRegex(ValueError, "ghost"):
            policy.validate_config(self._config(schedule=[{"day": 3, "government": "ghost"}]))

    def test_the_runtime_preflight_runs_it(self):
        from gaworld.plugins import validate_runtime_config

        with self.assertRaises(ValueError):
            validate_runtime_config(self._config(government="nope"))


class OfficeExecutionTests(unittest.TestCase):
    """处室与执行度：政策不是瞬间生效的。"""

    def setUp(self):
        self.base = deepcopy(finance.DEFAULT_ECONOMY_CONFIG)

    def test_a_rule_lever_climbs_toward_its_target(self):
        start = offices.base_value("min_hourly_wage", self.base)
        self.assertEqual(8.0, start)
        value = start
        for _ in range(40):
            value = offices.advance(value, 12.0, 0.25)
        self.assertAlmostEqual(12.0, value, places=2)

    def test_a_pair_lever_moves_both_ends(self):
        start = offices.base_value("medical_reimbursement", self.base)
        self.assertEqual([0.5, 0.85], start)
        value = offices.advance(start, [0.7, 0.95], 0.5)
        self.assertEqual([0.6, 0.9], value)

    def test_an_inherited_lever_stays_inherited(self):
        self.assertIsNone(offices.advance(None, None, 0.25))

    def test_the_welfare_office_capacity_is_the_registration_rate(self):
        government = {"offices": {"welfare": 0.6}}
        self.assertAlmostEqual(0.6, offices.registration_rate(government))
        self.assertAlmostEqual(1.0, offices.registration_rate({}))

    def test_a_missing_office_capacity_is_full(self):
        self.assertAlmostEqual(1.0, offices.capacity_for({}, "min_hourly_wage"))


class LedgerTests(unittest.TestCase):
    """政府的账本：进多少、出多少、欠多少。"""

    def test_the_annualized_revenue_scales_a_short_window(self):
        from gaworld.public_sector import ledger

        flows = [{"revenue": 100.0} for _ in range(10)]
        # 100 a day for ten days is 100 a day for a year.
        self.assertAlmostEqual(36500.0, ledger.annualized_revenue(flows), places=2)

    def test_an_empty_window_has_no_revenue(self):
        from gaworld.public_sector import ledger

        self.assertEqual(0.0, ledger.annualized_revenue([]))

    def test_the_deficit_ratio_is_the_debt_over_the_annualized_revenue(self):
        from gaworld.public_sector import ledger

        self.assertAlmostEqual(0.5, ledger.deficit_ratio(1000.0, 2000.0), places=4)
        self.assertEqual(0.0, ledger.deficit_ratio(0.0, 2000.0))

    def test_the_austerity_brace_solves_for_the_spend_that_survives(self):
        from gaworld.public_sector import ledger

        # Debt 1000, revenue 2000, limit 0.30 -> the shortfall is 1000 - 600.
        self.assertAlmostEqual(0.5, ledger.austerity_factor(1000.0, 2000.0, 0.30, 800.0), places=4)
        # Under the limit nothing is cut.
        self.assertEqual(1.0, ledger.austerity_factor(100.0, 2000.0, 0.30, 800.0))
        # A hole too big to close cuts as much as it is allowed to.
        self.assertEqual(0.5, ledger.austerity_factor(9000.0, 2000.0, 0.30, 800.0))

    def test_the_deficit_policy_decides_today(self):
        from gaworld.public_sector import ledger

        self.assertEqual("", ledger.policy_response("debt", debt=9000.0, annualized=2000.0, limit=0.3))
        self.assertEqual(
            "austerity", ledger.policy_response("austerity", debt=9000.0, annualized=2000.0, limit=0.3)
        )
        self.assertEqual(
            "freeze", ledger.policy_response("freeze", debt=9000.0, annualized=2000.0, limit=0.3)
        )
        self.assertEqual("", ledger.policy_response("austerity", debt=100.0, annualized=2000.0, limit=0.3))

    def test_the_gini_of_equal_incomes_is_zero(self):
        from gaworld.public_sector import ledger

        self.assertEqual(0.0, ledger.gini_of([100.0, 100.0, 100.0]))


class CommitmentGrammarTests(unittest.TestCase):
    """承诺的资格条件只支持两种写法。"""

    def test_the_predicate_only_speaks_two_languages(self):
        from gaworld.public_sector import commitments

        self.assertEqual(("all", 0), commitments.parse_eligible("all"))
        self.assertEqual(("age", 60), commitments.parse_eligible("age>=60"))
        self.assertEqual(("all", 0), commitments.parse_eligible(None))
        with self.assertRaises(ValueError):
            commitments.parse_eligible("income>20000")

    def test_the_promise_holds_the_floor_for_the_eligible(self):
        from gaworld.public_sector import commitments

        row = {"lever": "pension_daily", "floor": 120.0, "eligible": "age>=60"}
        self.assertTrue(commitments.eligible(row, {"age": 68}))
        self.assertFalse(commitments.eligible(row, {"age": 40}))
        self.assertEqual(120.0, commitments.floors_for([row], "pension_daily"))
        # Per resident, the promise only speaks for the ones it names.
        self.assertEqual(120.0, commitments.floors_for([row], "pension_daily", {"age": 68}))
        self.assertIsNone(commitments.floors_for([row], "pension_daily", {"age": 40}))

    def test_a_breached_promise_stops_holding(self):
        from gaworld.public_sector import commitments

        row = {"lever": "pension_daily", "floor": 120.0, "eligible": "all", "breached": True}
        self.assertIsNone(commitments.floors_for([row], "pension_daily"))

    def test_a_promise_without_a_floor_is_refused(self):
        from gaworld.public_sector import commitments

        with self.assertRaises(ValueError):
            commitments.validate([{"lever": "pension_daily", "eligible": "all"}])
        with self.assertRaises(ValueError):
            commitments.validate([{"floor": 10.0, "eligible": "all"}])


class _FiscalRecords:
    def _records(self, table):
        path = os.path.join(self.tmp.name, "records", f"{table}.jsonl")
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]


class GovernmentStateTests(_FiscalRecords, unittest.TestCase):
    """跨插件的合法出口：其它插件读政府状态只能走这里。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        config = {
            "stateful": False,
            "random_seed": 3,
            "memory_dir": os.path.join(root, "memory"),
            "log_dir": os.path.join(root, "logs"),
            "records": {"output_dir": os.path.join(root, "records")},
            "economy": {
                "enabled": True,
                "output_dir": os.path.join(root, "economy"),
                "shocks": {"enabled": False},
            },
            "public_sector": {
                "enabled": True,
                "government": "welfare",
                "announce": True,
                "schedule": [],
                "options": {"execution_rate": 0.25},
                "governments": _governments(),
            },
        }
        self.ctx = build_kernel(config, load_entry_points=False)
        EconomyPlugin().setup(self.ctx)
        PublicSectorPlugin().setup(self.ctx)
        self.agents = [
            _agent(1, "软件工程师"),
            _agent(2, "待业中", employment="unemployed"),
            _agent(3, "退休教师", age=68, employment="retired"),
        ]
        self.ctx.set_agents(self.agents)
        self.ext = {}
        self.ctx.bus.emit(
            "on_simulation_start",
            config=self.ctx.config,
            agents=self.agents,
            extension_state=self.ext,
        )

    def _day(self, day):
        self.ctx.clock.day = day
        common = {
            "config": self.ctx.config,
            "day": day,
            "agents": self.agents,
            "daily_logs": {a["id"]: "" for a in self.agents},
            "extension_state": self.ext,
        }
        self.ctx.bus.emit("on_day_start", **common)
        self.ctx.bus.emit("on_day_end", **common)

    def _records(self, table):
        path = os.path.join(self.tmp.name, "records", f"{table}.jsonl")
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_the_state_interface_exposes_the_government_in_office(self):
        from gaworld.public_sector import state

        current = state.current(self.ctx)
        self.assertEqual("welfare", current["id"])
        self.assertEqual("福利型政府", current["name"])
        self.assertEqual(0, current["since_day"])
        self.assertTrue(state.target_policies(self.ctx))
        self.assertTrue(state.effective_policies(self.ctx))
        self.assertEqual([], state.commitments(self.ctx))
        self.assertIn("today", state.ledger(self.ctx))

    def test_the_announced_and_the_effective_value_are_different_things(self):
        from gaworld.public_sector import state

        target = state.target_policies(self.ctx)
        effective = state.effective_policies(self.ctx)
        self.assertEqual(12.0, target["min_hourly_wage"])
        self.assertEqual(8.0, effective["min_hourly_wage"])

    def test_the_metrics_are_computed_from_the_residents(self):
        from gaworld.public_sector import ledger

        for agent in self.agents:
            agent.setdefault("economy", {}).setdefault("accounts", {})["checking"] = 100.0
        row = ledger.metrics(self.agents)
        self.assertIn("unemployment_rate", row)
        self.assertIn("gini", row)
        self.assertIn("median_income", row)
        self.assertGreaterEqual(row["gini"], 0.0)
        self.assertLessEqual(row["gini"], 1.0)
        self.assertEqual(3, row["residents"])

    def test_the_fiscal_row_reports_what_came_in_and_what_went_out(self):
        self._day(1)
        rows = self._records("public_sector.fiscal")
        self.assertTrue(rows)
        row = rows[-1]
        # Benefits, administration, and the interest on today's borrowing.
        self.assertEqual(0.02, row["interest"])
        self.assertAlmostEqual(200.0 + row["admin_cost"] + row["interest"], row["outlay"])
        self.assertEqual(4.0, row["admin_cost"])
        self.assertEqual(0.0, row["revenue"])
        self.assertEqual(1, row["day"])
        metrics = self._records("public_sector.metrics")
        self.assertTrue(metrics)
        self.assertIn("gini", metrics[-1])

    def test_the_dossier_says_what_the_resident_was_owed(self):
        from gaworld.public_sector import state

        self._day(1)
        # agents[1] is the unemployed one, agents[2] the retiree.
        unemployed = state.resident_dossier(self.ctx, self.agents[1])
        self.assertEqual(80.0, unemployed["paid"].get("unemployment_benefit_daily"))
        self.assertTrue(unemployed["registered"].get("unemployment_benefit_daily"))
        retired = state.resident_dossier(self.ctx, self.agents[2])
        self.assertEqual(120.0, retired["paid"].get("pension_daily"))


class PluginRunTests(_FiscalRecords, unittest.TestCase):
    """The plugin against the real economy, driven through the kernel bus."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _world(self, government="welfare", schedule=None, enabled=True, announce=True, options=None):
        root = self.tmp.name
        config = {
            "stateful": False,
            "random_seed": 3,
            "memory_dir": os.path.join(root, "memory"),
            "log_dir": os.path.join(root, "logs"),
            "records": {"output_dir": os.path.join(root, "records")},
            "economy": {
                "enabled": True,
                "output_dir": os.path.join(root, "economy"),
                "shocks": {"enabled": False},
            },
            "public_sector": {
                "enabled": enabled,
                "government": government,
                "announce": announce,
                "schedule": schedule or [],
                "options": options or {},
                "governments": _governments(),
            },
        }
        self.base_economy = deepcopy(config["economy"])
        ctx = build_kernel(config, load_entry_points=False)
        EconomyPlugin().setup(ctx)
        PublicSectorPlugin().setup(ctx)
        agents = [
            _agent(1, "软件工程师"),
            _agent(2, "待业中", employment="unemployed"),
            _agent(3, "退休教师", age=68, employment="retired"),
        ]
        ctx.set_agents(agents)
        self.ext = {}
        ctx.bus.emit("on_simulation_start", config=ctx.config, agents=agents, extension_state=self.ext)
        return ctx, agents

    def _day(self, ctx, agents, day):
        ctx.clock.day = day
        common = {
            "config": ctx.config,
            "day": day,
            "agents": agents,
            "daily_logs": {a["id"]: "" for a in agents},
            "extension_state": self.ext,
        }
        ctx.bus.emit("on_day_start", **common)
        ctx.bus.emit("on_day_end", **common)

    def test_a_policy_phases_in_over_several_days(self):
        ctx, _agents = self._world("welfare", options={"execution_rate": 0.25, "execution_delay_days": 1})
        self.assertEqual(8.0, ctx.config["economy"]["min_hourly_income"])
        ctx.clock.day = 1
        ctx.bus.emit("on_day_start", config=ctx.config, day=1, agents=[], extension_state=self.ext)
        self.assertAlmostEqual(9.0, ctx.config["economy"]["min_hourly_income"], places=3)

    def test_the_austerity_brace_cuts_the_next_day_s_benefits(self):
        ctx, agents = self._world("welfare", options={"deficit_policy": "austerity", "deficit_limit": 0.0})
        # Day one: the benefits open a hole, and the books show it.
        self._day(ctx, agents, 1)
        self.assertEqual("austerity", ctx.plugin_state("public_sector")["deficit_response"])
        # Day two: the brake bites.
        before = {a["id"]: a["economy"]["lifetime_income"] for a in agents}
        self._day(ctx, agents, 2)
        gained = {a["id"]: round(a["economy"]["lifetime_income"] - before[a["id"]], 2) for a in agents}
        self.assertLess(gained[2], 80.0)
        self.assertGreater(gained[2], 0.0)

    def test_the_freeze_stops_new_decrees(self):
        ctx, agents = self._world("welfare", options={"deficit_policy": "freeze", "deficit_limit": 0.0})
        self._day(ctx, agents, 1)
        self.assertEqual("freeze", ctx.plugin_state("public_sector")["deficit_response"])
        with self.assertRaisesRegex(ValueError, "财政冻结"):
            ctx.controller.intervene("public_sector.decree", ctx, lever="min_hourly_wage", value=18)

    def test_a_change_of_government_keeps_the_promise(self):
        ctx, agents = self._world("welfare", schedule=[{"day": 2, "government": "minimal"}])
        ctx.controller.intervene(
            "public_sector.add_commitment",
            ctx,
            lever="pension_daily",
            floor=120,
            eligible="age>=60",
            note="不削减养老金",
        )
        self._day(ctx, agents, 2)
        row = self._records("public_sector.commitment")[-1]
        self.assertEqual("inherited", row["event"])
        self.assertEqual(120.0, row["floor"])
        # The retiree is 68: the promise covers them, so the pension survives.
        before = {a["id"]: a["economy"]["lifetime_income"] for a in agents}
        self._day(ctx, agents, 3)
        gained = {a["id"]: round(a["economy"]["lifetime_income"] - before[a["id"]], 2) for a in agents}
        self.assertEqual(120.0, gained[3])

    def test_a_breach_has_to_be_explicit(self):
        ctx, _agents = self._world("welfare")
        ctx.controller.intervene(
            "public_sector.add_commitment", ctx, lever="pension_daily", floor=120, eligible="all"
        )
        with self.assertRaises(ValueError):
            ctx.controller.intervene("public_sector.breach_commitment", ctx, lever="min_hourly_wage")
        ctx.controller.intervene(
            "public_sector.breach_commitment", ctx, lever="pension_daily", reason="财政不允许"
        )
        rows = self._records("public_sector.commitment")
        self.assertEqual("breached", rows[-1]["event"])
        self.assertEqual("财政不允许", rows[-1]["reason"])

    def test_the_government_rewrites_the_live_economy(self):
        ctx, _ = self._world("welfare")
        # The government announced these; the economy keeps running the old
        # rules until the ministries have carried the programme out.
        target = ctx.plugin_state("public_sector")["target_policies"]
        self.assertEqual(6000.0, target["income_tax_exemption"])
        self.assertEqual(12.0, target["min_hourly_wage"])
        self.assertEqual([0.7, 0.95], target["medical_reimbursement"])
        # What the residents bear on the first day is what the economy already
        # said — the announced value is still on its way.
        self.assertEqual(5000.0, ctx.config["economy"]["tax"]["monthly_exemption"])
        self.assertEqual(8.0, ctx.config["economy"]["min_hourly_income"])
        self.assertEqual(
            [0.5, 0.85], ctx.config["economy"]["social_insurance"]["medical_reimbursement_range"]
        )

    def test_transfers_reach_the_right_people_and_conserve_money(self):
        ctx, agents = self._world("welfare")
        runtime = self.ext["economy_module"]
        initial = runtime["initial_system_total"]
        before = {a["id"]: a["economy"]["lifetime_income"] for a in agents}
        self._day(ctx, agents, 1)
        gained = {a["id"]: round(a["economy"]["lifetime_income"] - before[a["id"]], 2) for a in agents}
        # Only the 待业 resident gets unemployment benefit, only the retiree a pension.
        self.assertEqual(80.0, gained[2])
        self.assertEqual(120.0, gained[3])
        self.assertEqual(0.0, gained[1])
        self.assertAlmostEqual(initial, finance._system_total(agents, runtime["sectors"]), places=2)
        row = self._records("public_sector.daily")[-1]
        self.assertEqual(200.0, row["transfers_total"])
        self.assertEqual(
            {"unemployment_benefit_daily": 1, "pension_daily": 1, "basic_income_daily": 0}, row["recipients"]
        )

    def test_a_government_in_the_hole_still_pays_but_the_hole_is_on_record(self):
        ctx, agents = self._world("welfare")
        self.ext["economy_module"]["sectors"]["government"] = -100.0
        before = {a["id"]: a["economy"]["lifetime_income"] for a in agents}
        self._day(ctx, agents, 1)
        gained = {a["id"]: round(a["economy"]["lifetime_income"] - before[a["id"]], 2) for a in agents}
        # Borrowing is what a negative treasury means, so the benefits are
        # still paid — but the hole is on the record, not hidden.
        self.assertEqual(80.0, gained[2])
        deficits = self._records("public_sector.deficit")
        self.assertTrue(deficits)
        self.assertEqual(-100.0, deficits[-1]["pool"])
        self.assertEqual("in_debt", deficits[-1]["reason"])
        # And the books show the debt it now owes.
        fiscal = self._records("public_sector.fiscal")[-1]
        self.assertGreater(fiscal["debt"], 0.0)

    def test_the_fast_forward_pipeline_also_reaches_residents(self):
        ctx, agents = self._world("welfare")
        ctx.clock.day = 1
        sections = ctx.bus.collect(
            "fast_forward.perception.sections",
            agent=agents[0],
            day=1,
            time_str="fast_forward",
        )
        self.assertTrue(any("公共部门" in str(s) for s in sections))

    def test_an_announcement_reaches_the_fast_forward_pipeline(self):
        ctx, agents = self._world("welfare")
        ctx.clock.day = 1
        ctx.controller.intervene("public_sector.broadcast", ctx, message="明日起停水。")
        sections = ctx.bus.collect(
            "fast_forward.perception.sections",
            agent=agents[0],
            day=1,
            time_str="fast_forward",
        )
        self.assertTrue(any("市政府公告" in str(s) for s in sections))

    def test_a_resident_left_off_the_roll_gets_nothing(self):
        ctx, agents = self._world("welfare")
        ctx.config["public_sector"]["governments"]["welfare"]["offices"] = {"welfare": 0.0}
        ctx.controller.intervene("public_sector.set_government", ctx, government="welfare")
        before = {a["id"]: a["economy"]["lifetime_income"] for a in agents}
        self._day(ctx, agents, 1)
        gained = {a["id"]: round(a["economy"]["lifetime_income"] - before[a["id"]], 2) for a in agents}
        self.assertEqual(0.0, gained[2])
        self.assertEqual(0.0, gained[3])
        roll = agents[2].get("ext", {}).get("public_sector", {}).get("registered", {})
        self.assertFalse(roll.get("unemployment_benefit_daily"))

    def test_basic_income_goes_to_everyone(self):
        ctx, agents = self._world("basic_income")
        self._day(ctx, agents, 1)
        self.assertEqual(150.0, self._records("public_sector.daily")[-1]["transfers_total"])

    def test_a_scheduled_change_rederives_from_the_base(self):
        ctx, agents = self._world(
            "welfare", schedule=[{"day": 2, "government": "minimal"}, {"day": 3, "government": "welfare"}]
        )
        self._day(ctx, agents, 1)
        self._day(ctx, agents, 2)
        # Minimal announces 5; the economy still runs what it ran before.
        target = ctx.plugin_state("public_sector")["target_policies"]
        self.assertEqual(5.0, target["min_hourly_wage"])
        self._day(ctx, agents, 3)
        # The announced target is back where it was ...
        target = ctx.plugin_state("public_sector")["target_policies"]
        self.assertEqual(12.0, target["min_hourly_wage"])
        # ... and the live value climbs back toward it rather than snapping.
        self.assertGreater(ctx.config["economy"]["min_hourly_income"], 5.0)
        self.assertLess(ctx.config["economy"]["min_hourly_income"], 12.0)
        sources = [row["source"] for row in self._records("public_sector.change")]
        self.assertEqual(["config", "schedule", "schedule"], sources)

    def test_the_effective_value_climbs_back_toward_the_target(self):
        ctx, agents = self._world(
            "welfare",
            schedule=[{"day": 2, "government": "minimal"}, {"day": 3, "government": "welfare"}],
            options={"execution_rate": 0.25, "execution_delay_days": 1},
        )
        self._day(ctx, agents, 1)
        climbed = ctx.config["economy"]["min_hourly_income"]
        self.assertGreater(climbed, 8.0)
        self.assertLess(climbed, 12.0)
        self._day(ctx, agents, 2)
        self._day(ctx, agents, 3)
        back = ctx.config["economy"]["min_hourly_income"]
        self.assertGreater(back, 5.0)
        self.assertLess(back, 12.0)

    def test_the_dashboard_switch_is_a_registered_intervention(self):
        ctx, _agents = self._world("welfare")
        ctx.clock.day = 4
        result = ctx.controller.intervene(
            "public_sector.set_government", ctx, government="austerity", note="选举"
        )
        self.assertEqual("austerity", result["government"])
        # The new programme is announced; the economy still runs the old
        # rules until the ministries carry it out.
        target = ctx.plugin_state("public_sector")["target_policies"]
        self.assertEqual(4000.0, target["income_tax_exemption"])
        self.assertEqual(5000.0, ctx.config["economy"]["tax"]["monthly_exemption"])
        with self.assertRaises(ValueError):
            ctx.controller.intervene("public_sector.set_government", ctx, government="nope")

    def test_residents_are_briefed_once_a_day_and_told_of_a_change(self):
        ctx, agents = self._world("welfare")
        self._day(ctx, agents, 1)
        retiree = agents[2]
        first = ctx.bus.collect("perception.compose", agent=retiree, day=2, time_str="08:00")
        self.assertEqual(1, len(first))
        self.assertIn("福利型政府", first[0])
        self.assertIn("养老金 120 元", first[0])  # what they were paid
        self.assertEqual([], ctx.bus.collect("perception.compose", agent=retiree, day=2, time_str="09:00"))
        ctx.controller.intervene("public_sector.set_government", ctx, government="minimal", note="")
        told = ctx.bus.collect("perception.compose", agent=retiree, day=2, time_str="10:00")
        self.assertIn("本市政府更迭：小政府上任", told[0])

    # -- decrees: a policy promulgated while the city is running --------------

    def test_a_decree_does_not_mutate_the_config_it_reads(self):
        ctx, _agents = self._world("welfare")
        before = deepcopy(ctx.config["public_sector"]["governments"]["welfare"]["policies"])
        ctx.clock.day = 2
        ctx.controller.intervene("public_sector.decree", ctx, lever="min_hourly_wage", value=18, note="上调")
        after = ctx.config["public_sector"]["governments"]["welfare"]["policies"]
        self.assertEqual(before, after)
        row = self._records("public_sector.decree")[-1]
        self.assertEqual(18.0, row["to"])

    def test_a_decree_changes_the_running_economy(self):
        ctx, _agents = self._world("welfare")
        ctx.clock.day = 5
        result = ctx.controller.intervene(
            "public_sector.decree", ctx, lever="min_hourly_wage", value=18, note="上调最低工资"
        )
        self.assertEqual(18.0, ctx.config["economy"]["min_hourly_income"])
        self.assertEqual("min_hourly_wage", result["lever"])
        self.assertEqual(12.0, result["from"])  # what the welfare government set
        # The residents' wage went from what they actually had to the new
        # figure — the announced 12 was never in force.
        self.assertEqual([{"path": "min_hourly_income", "from": 8.0, "to": 18.0}], result["effect"])

    def test_a_decree_lands_on_the_government_in_office(self):
        ctx, agents = self._world("welfare")
        ctx.controller.intervene("public_sector.decree", ctx, lever="pension_daily", value=200)
        # The decree sits beside the government, not inside its archive.
        government = ctx.config["public_sector"]["governments"]["welfare"]
        self.assertEqual(120.0, government["policies"]["pension_daily"])
        overrides = ctx.plugin_state("public_sector")["overrides"]["welfare"]
        self.assertEqual(200.0, overrides["pension_daily"])
        # And the transfer it pays out follows.
        self._day(ctx, agents, 1)
        self.assertEqual(200.0, self._records("public_sector.daily")[-1]["transfers"]["pension_daily"])

    def test_a_decree_is_derived_from_the_base_not_from_the_last_decree(self):
        ctx, _agents = self._world("welfare")
        ctx.controller.intervene("public_sector.decree", ctx, lever="income_tax_rate_scale", value=1.6)
        ctx.controller.intervene("public_sector.decree", ctx, lever="income_tax_rate_scale", value=0.8)
        base_rate = finance.DEFAULT_ECONOMY_CONFIG["tax"]["brackets"][0][1]
        live_rate = ctx.config["economy"]["tax"]["brackets"][0][1]
        self.assertAlmostEqual(base_rate * 0.8, live_rate, places=4)

    def test_an_unknown_lever_is_refused(self):
        ctx, _agents = self._world("welfare")
        with self.assertRaisesRegex(ValueError, "没有这项政策"):
            ctx.controller.intervene("public_sector.decree", ctx, lever="raise_the_moon", value=1)

    def test_a_decree_is_recorded(self):
        ctx, _agents = self._world("welfare")
        ctx.controller.intervene(
            "public_sector.decree", ctx, lever="min_hourly_wage", value=18, note="上调最低工资"
        )
        row = self._records("public_sector.decree")[-1]
        self.assertEqual("min_hourly_wage", row["lever"])
        self.assertEqual("最低时薪", row["label"])
        self.assertEqual(12.0, row["from"])
        self.assertEqual(18.0, row["to"])
        self.assertEqual("上调最低工资", row["note"])
        self.assertEqual("welfare", row["government"])

    # -- announcements -------------------------------------------------------

    def test_a_broadcast_reaches_every_resident_once(self):
        ctx, agents = self._world("welfare")
        ctx.clock.day = 3
        ctx.controller.intervene("public_sector.broadcast", ctx, message="明日起最低时薪上调到 18 元。")
        for agent in agents:
            lines = ctx.bus.collect("perception.compose", agent=agent, day=3, time_str="09:00")
            self.assertTrue(any("市政府公告：明日起最低时薪上调到 18 元。" in line for line in lines))
            # The second perception of the day has nothing new to say.
            again = ctx.bus.collect("perception.compose", agent=agent, day=3, time_str="10:00")
            self.assertFalse(any("市政府公告" in line for line in again))

    def test_the_delivery_count_is_recorded(self):
        ctx, agents = self._world("welfare")
        ctx.clock.day = 3
        ctx.controller.intervene("public_sector.broadcast", ctx, message="全体居民请注意。")
        for agent in agents:
            ctx.bus.collect("perception.compose", agent=agent, day=3, time_str="09:00")
        self._day(ctx, agents, 3)
        rows = self._records("public_sector.broadcast")
        self.assertEqual("全体居民请注意。", rows[0]["message"])
        self.assertEqual(3, rows[-1]["delivered"])
        self.assertEqual(3, rows[-1]["audience"])

    def test_an_announcement_is_read_even_when_the_daily_brief_is_off(self):
        ctx, agents = self._world("welfare", announce=False)
        ctx.controller.intervene("public_sector.broadcast", ctx, message="停水通知。")
        lines = ctx.bus.collect("perception.compose", agent=agents[0], day=1, time_str="09:00")
        self.assertTrue(any("市政府公告：停水通知。" in line for line in lines))

    def test_a_decree_can_announce_itself(self):
        ctx, agents = self._world("welfare")
        ctx.clock.day = 2
        ctx.controller.intervene(
            "public_sector.decree", ctx, lever="min_hourly_wage", value=18, broadcast=True
        )
        lines = ctx.bus.collect("perception.compose", agent=agents[0], day=2, time_str="09:00")
        self.assertTrue(any("市政府公告" in line and "最低时薪" in line for line in lines))

    def test_the_base_economy_is_restored_at_the_end(self):
        ctx, agents = self._world("welfare")
        ctx.bus.emit("on_simulation_end", config=ctx.config, agents=agents, extension_state=self.ext)
        self.assertEqual(self.base_economy, ctx.config["economy"])

    def test_off_means_inert(self):
        ctx, agents = self._world("welfare", enabled=False)
        self.assertEqual(self.base_economy, ctx.config["economy"])
        self.assertNotIn("public_sector.set_government", ctx.controller.intervention_names())
        self.assertEqual([], ctx.bus.collect("perception.compose", agent=agents[0], day=1, time_str="08:00"))


if __name__ == "__main__":
    unittest.main()
