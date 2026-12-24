import copy
import json
import unittest

from agentcost.pricing import (PricingError, batch_discount, call_cost, load_prices,
                               priced_models, validate_prices)
from tests.helpers import PRICES


class PricingTests(unittest.TestCase):
    def setUp(self):
        self.p = load_prices(PRICES)

    def test_loads(self):
        self.assertIn("claude-opus-5-5", self.p["models"])

    def test_has_source_and_as_of(self):
        self.assertTrue(self.p["source"])
        self.assertRegex(self.p["as_of"], r"^\d{4}-\d{2}-\d{2}$")

    def test_as_of_is_today_or_later_than_old_cache(self):
        self.assertGreaterEqual(self.p["as_of"], "2026-12-25")

    def test_source_names_the_pricing_page(self):
        self.assertIn("https://platform.claude.com/docs/en/about-claude/pricing", self.p["source"])

    def test_current_models_present_with_published_prices(self):
        expect = {
            "claude-fable-5-2": (8, 40, 0.025), "claude-mythos-5-2": (8, 40, 0.025),
            "claude-fable-5-1": (10, 50, 0.025), "claude-mythos-5-1": (10, 50, 0.025),
            "claude-fable-5": (10, 50, 0.1), "claude-mythos-5": (10, 50, 0.1),
            "claude-opus-5-6": (4, 20, 0.05), "claude-opus-5-5": (4, 20, 0.05),
            "claude-opus-5": (5, 25, 0.1), "claude-opus-4-8": (5, 25, 0.1),
            "claude-opus-4-7": (5, 25, 0.1), "claude-opus-4-6": (5, 25, 0.1),
            "claude-opus-4-5": (5, 25, 0.1),
            "claude-sonnet-5-6": (2, 10, 0.05), "claude-sonnet-5-5": (2, 10, 0.05),
            "claude-sonnet-5": (2, 10, 0.1), "claude-sonnet-4-6": (3, 15, 0.1),
            "claude-haiku-5-5": (0.1, 0.5, 0.1), "claude-haiku-4-5": (1, 5, 0.1),
        }
        for name, (i, o, r) in expect.items():
            m = self.p["models"][name]
            self.assertEqual((m["input"], m["output"], m["cache_read_multiplier"]), (i, o, r), name)
            self.assertEqual(m["cache_write_multiplier"], 1.25, name)

    def test_cache_read_dollar_figures_match_multipliers(self):
        # page: Fable 5.2 $0.20, Opus 5.6 $0.20, Sonnet 5.6 $0.10, Haiku 5.5 $0.01 per MTok
        m = self.p["models"]
        self.assertAlmostEqual(m["claude-fable-5-2"]["input"] * m["claude-fable-5-2"]["cache_read_multiplier"], 0.20)
        self.assertAlmostEqual(m["claude-opus-5-6"]["input"] * m["claude-opus-5-6"]["cache_read_multiplier"], 0.20)
        self.assertAlmostEqual(m["claude-sonnet-5-6"]["input"] * m["claude-sonnet-5-6"]["cache_read_multiplier"], 0.10)
        self.assertAlmostEqual(m["claude-haiku-5-5"]["input"] * m["claude-haiku-5-5"]["cache_read_multiplier"], 0.01)

    def test_no_stale_verify_notes(self):
        for name, m in self.p["models"].items():
            self.assertNotIn("verify", m.get("note", "").lower(), name)

    def test_notes_mention_batch_cache_and_data_residency(self):
        self.assertIn("50%", self.p["batch_note"])
        self.assertIn("1.25x", self.p["cache_note"])
        self.assertIn("1.1x", self.p["data_residency_note"])

    def test_label_says_check_current_pricing(self):
        self.assertIn("check current pricing", self.p["label"].lower())

    def test_batch_discount_is_half(self):
        self.assertEqual(batch_discount(self.p), 0.5)

    def test_batch_discount_default(self):
        self.assertEqual(batch_discount({}), 0.5)

    def test_placeholder_marked(self):
        ph = self.p["models"]["other-provider/example-model"]
        self.assertTrue(ph["placeholder"])
        self.assertIn("PLACEHOLDER", ph["note"])

    def test_priced_models_excludes_placeholder(self):
        names = priced_models(self.p)
        self.assertNotIn("other-provider/example-model", names)
        self.assertIn("claude-haiku-5-5", names)

    def test_call_cost_input_output(self):
        m = {"input": 2.0, "output": 10.0, "cache_write_multiplier": 1.25, "cache_read_multiplier": 0.05}
        self.assertAlmostEqual(call_cost(m, 1_000_000, 1_000_000, 0, 0), 12.0)

    def test_call_cost_cache(self):
        m = {"input": 2.0, "output": 10.0, "cache_write_multiplier": 1.25, "cache_read_multiplier": 0.05}
        self.assertAlmostEqual(call_cost(m, 0, 0, 1_000_000, 0), 0.1)
        self.assertAlmostEqual(call_cost(m, 0, 0, 0, 1_000_000), 2.5)

    def test_call_cost_zero(self):
        m = self.p["models"]["claude-opus-5-5"]
        self.assertEqual(call_cost(m, 0, 0, 0, 0), 0)

    def test_opus_cache_read_is_20_cents(self):
        m = self.p["models"]["claude-opus-5-5"]
        self.assertAlmostEqual(call_cost(m, 0, 0, 1_000_000, 0), 0.20)

    def test_validate_rejects_missing_models(self):
        with self.assertRaises(PricingError):
            validate_prices({"source": "x", "as_of": "2026-01-01"})

    def test_validate_rejects_missing_field(self):
        d = copy.deepcopy(self.p)
        del d["models"]["claude-opus-5-5"]["output"]
        with self.assertRaises(PricingError):
            validate_prices(d)

    def test_validate_rejects_negative(self):
        d = copy.deepcopy(self.p)
        d["models"]["claude-opus-5-5"]["input"] = -1
        with self.assertRaises(PricingError):
            validate_prices(d)

    def test_validate_rejects_bad_discount(self):
        d = copy.deepcopy(self.p)
        d["batch_discount"] = 1.5
        with self.assertRaises(PricingError):
            validate_prices(d)

    def test_validate_rejects_non_object(self):
        with self.assertRaises(PricingError):
            validate_prices([])

    def test_prices_file_is_valid_json(self):
        with open(PRICES, encoding="utf-8") as fh:
            json.load(fh)


if __name__ == "__main__":
    unittest.main()
