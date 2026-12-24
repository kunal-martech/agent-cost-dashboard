import json
import os
import tempfile
import unittest

from agentcost.generator import FIELDS, WORKFLOWS, generate_rows, write_jsonl


class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = generate_rows(30, 1)

    def test_deterministic(self):
        self.assertEqual(self.rows, generate_rows(30, 1))

    def test_seed_changes_output(self):
        self.assertNotEqual(self.rows, generate_rows(30, 2))

    def test_fields(self):
        for r in self.rows[:50]:
            self.assertEqual(set(r), set(FIELDS))

    def test_sorted_by_timestamp(self):
        ts = [r["timestamp"] for r in self.rows]
        self.assertEqual(ts, sorted(ts))

    def test_all_workflows_present(self):
        names = {r["workflow"] for r in self.rows}
        self.assertEqual(names, {w["name"] for w in WORKFLOWS})

    def test_named_workflows(self):
        names = {r["workflow"] for r in self.rows}
        for n in ("blog drafts", "meta descriptions", "client reports", "ad copy", "QA review"):
            self.assertIn(n, names)

    def test_several_models(self):
        self.assertGreaterEqual(len({r["model"] for r in self.rows}), 4)

    def test_has_failures_and_retries(self):
        self.assertTrue(any(not r["success"] for r in self.rows))
        counts = {}
        for r in self.rows:
            counts[(r["task_id"], r["agent"])] = counts.get((r["task_id"], r["agent"]), 0) + 1
        self.assertTrue(any(c > 1 for c in counts.values()))

    def test_has_failed_tasks(self):
        ok = {}
        for r in self.rows:
            ok[r["task_id"]] = ok.get(r["task_id"], False) or r["success"]
        self.assertTrue(any(not v for v in ok.values()))

    def test_has_cache_usage(self):
        self.assertTrue(any(r["cache_read_tokens"] > 0 for r in self.rows))
        self.assertTrue(any(r["cache_write_tokens"] > 0 for r in self.rows))
        self.assertTrue(any(r["cache_read_tokens"] == 0 and r["cache_write_tokens"] == 0 for r in self.rows))

    def test_token_values_non_negative_ints(self):
        for r in self.rows:
            for f in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "latency_ms"):
                self.assertIsInstance(r[f], int)
                self.assertGreaterEqual(r[f], 0)

    def test_days_span(self):
        days = {r["timestamp"][:10] for r in self.rows}
        self.assertEqual(len(days), 30)
        self.assertEqual(min(days), "2026-11-01")

    def test_fewer_days(self):
        rows = generate_rows(3, 5)
        self.assertLessEqual(len({r["timestamp"][:10] for r in rows}), 3)

    def test_zero_days_rejected(self):
        with self.assertRaises(ValueError):
            generate_rows(0, 1)

    def test_bad_start_rejected(self):
        with self.assertRaises(ValueError):
            generate_rows(2, 1, "not-a-date")

    def test_weekend_lighter(self):
        import datetime
        wk, we = [], []
        for r in self.rows:
            d = datetime.datetime.strptime(r["timestamp"][:10], "%Y-%m-%d")
            (we if d.weekday() >= 5 else wk).append(r)
        self.assertLess(len(we) / 8, len(wk) / 22)

    def test_write_jsonl_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "u.jsonl")
            write_jsonl(self.rows[:20], p)
            with open(p, encoding="utf-8") as fh:
                back = [json.loads(line) for line in fh]
        self.assertEqual(back, self.rows[:20])

    def test_no_real_paths_or_ids(self):
        blob = json.dumps(self.rows[:200])
        self.assertNotIn("/" + "Users" + "/", blob)


if __name__ == "__main__":
    unittest.main()
