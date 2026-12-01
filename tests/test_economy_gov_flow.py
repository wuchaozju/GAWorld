"""The government pool's books: one way in, one way out, and a flow record.

The public sector's ledger needs revenue and outlay *separated* — a balance
that only moves tells you nothing about whether the government is solvent.
So every path that touches the pool books its flow, and the arithmetic is
unchanged.
"""

from __future__ import annotations

import os
import tempfile
import unittest

from gaworld.economy import finance
from gaworld.economy.plugin import EconomyPlugin
from gaworld.kernel import build_kernel


class GovernmentPoolFlowTests(unittest.TestCase):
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
        }
        self.ctx = build_kernel(config, load_entry_points=False)
        EconomyPlugin().setup(self.ctx)
        self.ext = {}
        self.ctx.bus.emit(
            "on_simulation_start",
            config=self.ctx.config,
            agents=[],
            extension_state=self.ext,
        )
        self.runtime = self.ext["economy_module"]

    def test_a_move_books_the_flow_and_moves_the_balance(self):
        finance.move_government_pool(self.runtime, 500.0, "tax", day=1)
        self.assertEqual(500.0, self.runtime["sectors"]["government"])
        flow = self.runtime["gov_flow"]["1"]
        self.assertEqual(500.0, flow["in"])
        self.assertEqual(0.0, flow["out"])
        self.assertEqual(500.0, flow["by_reason"]["tax"])

    def test_an_outflow_is_booked_as_an_outflow(self):
        finance.move_government_pool(self.runtime, -120.0, "pension", day=2)
        self.assertEqual(-120.0, self.runtime["sectors"]["government"])
        flow = self.runtime["gov_flow"]["2"]
        self.assertEqual(0.0, flow["in"])
        self.assertEqual(120.0, flow["out"])
        self.assertEqual(-120.0, flow["by_reason"]["pension"])

    def test_the_pool_still_totals_out(self):
        before = finance._system_total([], self.runtime["sectors"])
        finance.move_government_pool(self.runtime, 100.0, "tax", day=1)
        finance.move_government_pool(self.runtime, -40.0, "welfare", day=1)
        after = finance._system_total([], self.runtime["sectors"])
        self.assertAlmostEqual(before + 60.0, after, places=2)

    def test_two_reasons_on_the_same_day_are_kept_apart(self):
        finance.move_government_pool(self.runtime, 300.0, "tax", day=1)
        finance.move_government_pool(self.runtime, -100.0, "welfare", day=1)
        flow = self.runtime["gov_flow"]["1"]
        self.assertEqual(300.0, flow["in"])
        self.assertEqual(100.0, flow["out"])
        self.assertEqual(300.0, flow["by_reason"]["tax"])
        self.assertEqual(-100.0, flow["by_reason"]["welfare"])


if __name__ == "__main__":
    unittest.main()
