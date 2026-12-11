"""Splash's memory plan for Inkling 2 Mini adds up (M2 correction of M1's record), model-free."""
import json
import os
import unittest
from pathlib import Path

os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from dsink import catalog, runtime_control  # noqa: E402

PLAN = json.loads((Path(__file__).parent / "fixtures/splash-plan-inkling2-mini-m1.json").read_text())
GIB = 2**30


class MemoryAccounting(unittest.TestCase):
    def test_fixed_runtime_is_weights_plus_reserved_buffers_exactly(self):
        parts = runtime_control.fixed_runtime_breakdown(PLAN["budget"])
        self.assertTrue(parts["exact"], parts)
        self.assertEqual(parts["fixed_runtime_bytes"], 21_626_634_752)
        self.assertEqual(parts["buffers_bytes"], 1_641_431_040)
        self.assertNotIn("lane_state_bytes", parts["buffers"])  # lane state is dynamic, not fixed

    def test_the_catalog_matches_the_recorded_plan(self):
        memory = catalog.model("inkling2-mini")["memory"]
        budget, tables = PLAN["budget"], PLAN["model"]["memory"]
        self.assertAlmostEqual(memory["resident_model_gib"], budget["target_weights_bytes"] / GIB, places=2)
        self.assertAlmostEqual(memory["draft_gib"], budget["draft_weights_bytes"] / GIB, places=2)
        wider = (runtime_control.fixed_runtime_breakdown(budget)["buffers_bytes"] + budget["lane_state_bytes"]
                 + tables["page_table_bytes"] + tables["window_table_bytes"])
        self.assertAlmostEqual(memory["buffers_gib"], wider / GIB, places=2)
        per_token = PLAN["model"]["kv_page_bytes"] / PLAN["model"]["kv_page_tokens"]
        self.assertEqual(per_token, catalog.policy()["model_defaults"]["cache"]["kv_bytes_per_token"])
        self.assertAlmostEqual(memory["kv_gib"], per_token * 131072 / GIB, places=2)
        fixed = memory["resident_model_gib"] + memory["draft_gib"] + runtime_control.fixed_runtime_breakdown(budget)["buffers_bytes"] / GIB
        self.assertAlmostEqual(fixed, budget["fixed_runtime_bytes"] / GIB, delta=0.01)

    def test_the_plan_is_three_passes(self):
        self.assertEqual(PLAN["model"]["attention_layers"], 48)


if __name__ == "__main__":
    unittest.main()
