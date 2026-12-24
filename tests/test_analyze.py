import unittest

from agentcost.analyze import (analyze, normalize_model, parse_jsonl, parse_row, read_jsonl,
                               round_floats)
from agentcost.pricing import call_cost, load_prices
from tests.helpers import PRICES, row


def run(rows, **kw):
    return analyze(rows, load_prices(PRICES), **kw)


class ParseTests(unittest.TestCase):
    def test_valid(self):
        r, why = parse_row(row())
        self.assertIsNone(why)
        self.assertEqual(r["input_tokens"], 1000)

    def test_missing_required(self):
        d = row()
        del d["model"]
        self.assertEqual(parse_row(d)[1], "missing field model")

    def test_optional_default_zero(self):
        d = row()
        for f in ("cache_read_tokens", "cache_write_tokens", "latency_ms"):
            del d[f]
        r, why = parse_row(d)
        self.assertIsNone(why)
        self.assertEqual((r["cache_read_tokens"], r["cache_write_tokens"], r["latency_ms"]), (0, 0, 0))

    def test_negative_tokens(self):
        self.assertIsNotNone(parse_row(row(input_tokens=-1))[1])

    def test_string_tokens(self):
        self.assertIsNotNone(parse_row(row(output_tokens="5"))[1])

    def test_bool_tokens_rejected(self):
        self.assertIsNotNone(parse_row(row(input_tokens=True))[1])

    def test_float_whole_accepted(self):
        r, why = parse_row(row(input_tokens=12.0))
        self.assertIsNone(why)
        self.assertIsInstance(r["input_tokens"], int)

    def test_float_fraction_rejected(self):
        self.assertIsNotNone(parse_row(row(input_tokens=1.5))[1])

    def test_success_must_be_bool(self):
        self.assertIsNotNone(parse_row(row(success="yes"))[1])
        self.assertIsNotNone(parse_row(row(success=1))[1])

    def test_bad_timestamp(self):
        self.assertEqual(parse_row(row(timestamp="yesterday"))[1], "bad timestamp")

    def test_empty_string_field(self):
        self.assertEqual(parse_row(row(workflow=""))[1], "bad workflow")

    def test_not_object(self):
        self.assertIsNotNone(parse_row([1, 2])[1])

    def test_parse_jsonl_skips_bad(self):
        import json
        lines = [json.dumps(row()), "not json", "", json.dumps({"a": 1}), json.dumps(row(task_id="t2"))]
        rows, skipped, ex = parse_jsonl(lines)
        self.assertEqual(len(rows), 2)
        self.assertEqual(skipped, 2)
        self.assertEqual(ex[0], "line 2: invalid JSON")


class AnalyzeTests(unittest.TestCase):
    def test_single_row_cost(self):
        s = run([row()])
        p = load_prices(PRICES)["models"]["claude-sonnet-5-5"]
        self.assertAlmostEqual(s["totals"]["cost"], call_cost(p, 1000, 100, 0, 0))

    def test_cost_with_cache(self):
        s = run([row(cache_read_tokens=5000, cache_write_tokens=2000)])
        p = load_prices(PRICES)["models"]["claude-sonnet-5-5"]
        self.assertAlmostEqual(s["totals"]["cost"], call_cost(p, 1000, 100, 5000, 2000))

    def test_unpriced_model(self):
        s = run([row(model="mystery")])
        self.assertEqual(s["totals"]["cost"], 0)
        self.assertEqual(s["meta"]["unpriced_models"], ["mystery"])

    def test_hit_rate(self):
        s = run([row(input_tokens=100, cache_read_tokens=300, cache_write_tokens=100)])
        self.assertAlmostEqual(s["totals"]["cache_hit_rate"], 300 / 500)

    def test_hit_rate_zero_when_no_tokens(self):
        s = run([row(input_tokens=0, output_tokens=5)])
        self.assertEqual(s["totals"]["cache_hit_rate"], 0)

    def test_task_success_any_call(self):
        s = run([row(success=False), row(success=True, timestamp="2026-11-01T10:01:00Z")])
        self.assertEqual(s["totals"]["successful_tasks"], 1)
        self.assertEqual(s["totals"]["tasks"], 1)

    def test_failed_task(self):
        s = run([row(success=False)])
        self.assertEqual(s["totals"]["failed_tasks"], 1)
        self.assertIsNone(s["totals"]["cost_per_successful_task"])
        self.assertAlmostEqual(s["totals"]["cost_of_failed_tasks"], s["totals"]["cost"])

    def test_cost_per_successful_task_includes_failures(self):
        rows = [row(task_id="a"), row(task_id="b", success=False)]
        s = run(rows)
        self.assertAlmostEqual(s["totals"]["cost_per_successful_task"], s["totals"]["cost"])

    def test_wasted_cost_failed_calls(self):
        rows = [row(success=False), row(success=True)]
        s = run(rows)
        self.assertAlmostEqual(s["totals"]["wasted_cost_failed_calls"], s["totals"]["cost"] / 2)

    def test_by_day(self):
        s = run([row(), row(timestamp="2026-11-02T01:00:00Z", task_id="t2")])
        self.assertEqual([d["date"] for d in s["by_day"]], ["2026-11-01", "2026-11-02"])

    def test_by_workflow_sorted_desc(self):
        s = run([row(workflow="cheap", output_tokens=1), row(workflow="dear", output_tokens=99999, task_id="t2")])
        self.assertEqual([w["workflow"] for w in s["by_workflow"]], ["dear", "cheap"])

    def test_group_sums_equal_total(self):
        rows = [row(workflow="a", agent="x"), row(workflow="b", agent="y", model="claude-opus-5-5", task_id="t2")]
        s = run(rows)
        for k in ("by_day", "by_workflow", "by_agent", "by_model"):
            self.assertAlmostEqual(sum(e["cost"] for e in s[k]), s["totals"]["cost"], places=9)

    def test_token_totals(self):
        s = run([row(), row(task_id="t2", cache_read_tokens=7)])
        self.assertEqual(s["totals"]["tokens"]["input"], 2000)
        self.assertEqual(s["totals"]["tokens"]["cache_read"], 7)

    def test_top_runs_by_task(self):
        rows = [row(task_id="big", output_tokens=50000), row(task_id="big", output_tokens=50000),
                row(task_id="small")]
        s = run(rows)
        self.assertEqual(s["top_runs"][0]["task_id"], "big")
        self.assertEqual(s["top_runs"][0]["calls"], 2)

    def test_top_runs_limit(self):
        rows = [row(task_id="t%d" % i) for i in range(30)]
        self.assertEqual(len(run(rows)["top_runs"]), 10)

    def test_per_workflow_task_counts(self):
        rows = [row(task_id="a"), row(task_id="b", success=False), row(task_id="c", workflow="other")]
        s = run(rows)
        wf = {w["workflow"]: w for w in s["by_workflow"]}
        self.assertEqual((wf["wf"]["tasks"], wf["wf"]["successful_tasks"]), (2, 1))

    def test_model_switch_math(self):
        s = run([row(model="claude-opus-5-5", input_tokens=1_000_000, output_tokens=0)])
        alts = {a["model"]: a for a in s["what_if"]["model_switch"][0]["alternatives"]}
        self.assertAlmostEqual(s["what_if"]["model_switch"][0]["current_cost"], 4.0)
        self.assertAlmostEqual(alts["claude-sonnet-5-5"]["cost"], 2.0)
        self.assertAlmostEqual(alts["claude-sonnet-5-5"]["savings"], 2.0)
        self.assertAlmostEqual(alts["claude-opus-5-5"]["savings"], 0.0)

    def test_model_switch_excludes_placeholder(self):
        s = run([row()])
        models = [a["model"] for a in s["what_if"]["model_switch"][0]["alternatives"]]
        self.assertNotIn("other-provider/example-model", models)

    def test_model_switch_sorted_by_savings(self):
        s = run([row(model="claude-opus-5-5")])
        sv = [a["savings"] for a in s["what_if"]["model_switch"][0]["alternatives"]]
        self.assertEqual(sv, sorted(sv, reverse=True))

    def test_caching_whatif_math(self):
        # 1M input on sonnet-5-5: prefix 600k; keep = .9*.05+.1*1.25 = .17; save 600k*2/1e6*.83
        s = run([row(input_tokens=1_000_000, output_tokens=0)])
        self.assertAlmostEqual(s["what_if"]["prompt_caching"]["total_savings"], 0.6 * 2.0 * 0.83)

    def test_caching_skips_already_cached(self):
        s = run([row(input_tokens=1_000_000, cache_read_tokens=10)])
        self.assertEqual(s["what_if"]["prompt_caching"]["total_savings"], 0)

    def test_caching_skips_small_prefix(self):
        s = run([row(input_tokens=1000)])
        self.assertEqual(s["what_if"]["prompt_caching"]["by_workflow"][0]["eligible_calls"], 0)

    def test_caching_params(self):
        a = run([row(input_tokens=1_000_000)], prefix_share=0.5)
        b = run([row(input_tokens=1_000_000)], prefix_share=1.0)
        self.assertAlmostEqual(b["what_if"]["prompt_caching"]["total_savings"],
                               2 * a["what_if"]["prompt_caching"]["total_savings"])

    def test_batch_whatif(self):
        s = run([row()])
        b = s["what_if"]["batch"]
        self.assertAlmostEqual(b["total_savings_if_all"], s["totals"]["cost"] * 0.5)

    def test_meta_counts(self):
        s = run([row()], skipped=3, skip_examples=["x"])
        self.assertEqual(s["meta"]["skipped_rows"], 3)
        self.assertEqual(s["meta"]["rows"], 1)

    def test_dated_model_id_is_priced_like_the_base_id(self):
        dated = run([row(model="claude-sonnet-5-5-20261201")])
        plain = run([row()])
        self.assertEqual(dated["totals"]["cost"], plain["totals"]["cost"])
        self.assertGreater(dated["totals"]["cost"], 0)
        self.assertEqual(dated["meta"]["unpriced_models"], [])

    def test_dated_id_of_unknown_model_stays_unpriced_with_raw_name(self):
        s = run([row(model="zzz-20261201")])
        self.assertEqual(s["meta"]["unpriced_models"], ["zzz-20261201"])

    def test_normalize_model_only_strips_eight_digit_suffix(self):
        self.assertEqual(normalize_model("claude-haiku-4-5-20251001"), "claude-haiku-4-5")
        self.assertEqual(normalize_model("claude-opus-5-6"), "claude-opus-5-6")
        self.assertEqual(normalize_model("m-2026"), "m-2026")

    def test_unpriced_calls_counted(self):
        s = run([row(model="a"), row(model="a", task_id="t2"), row(model="b", task_id="t3"), row(task_id="t4")])
        self.assertEqual(s["meta"]["unpriced_calls"], 3)
        self.assertEqual(s["meta"]["unpriced_models"], ["a", "b"])

    def test_no_unpriced_calls_on_priced_models(self):
        self.assertEqual(run([row()])["meta"]["unpriced_calls"], 0)

    def test_newer_models_are_priced(self):
        for m in ("claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2", "claude-opus-4-6"):
            s = run([row(model=m)])
            self.assertEqual(s["meta"]["unpriced_models"], [], m)
            self.assertGreater(s["totals"]["cost"], 0, m)

    def test_large_token_rows_flagged_not_skipped(self):
        s = run([row(input_tokens=100000001), row(task_id="t2", output_tokens=100000000)])
        self.assertEqual(s["meta"]["large_token_rows"], 1)
        self.assertEqual(s["meta"]["rows"], 2)

    def test_impossible_calendar_dates_rejected(self):
        for ts in ("2026-02-30T10:00:00Z", "2026-13-01T00:00:00Z", "2026-00-10", "2025-02-29",
                   "2026-04-31", "0000-01-01"):
            self.assertEqual(parse_row(row(timestamp=ts))[1], "bad timestamp", ts)

    def test_real_calendar_dates_accepted(self):
        for ts in ("2024-02-29T00:00:00Z", "2026-12-31", "2026-11-01T10:00:00Z"):
            self.assertIsNone(parse_row(row(timestamp=ts))[1], ts)

    def test_read_jsonl_strips_bom(self):
        import json, os, tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bom.jsonl")
            with open(p, "w", encoding="utf-8-sig") as fh:
                fh.write(json.dumps(row()) + "\n")
            rows, skipped, _ = read_jsonl(p)
        self.assertEqual((len(rows), skipped), (1, 0))

    def test_round_floats(self):
        self.assertEqual(round_floats({"a": [1.23456789, 2]}), {"a": [1.234568, 2]})


if __name__ == "__main__":
    unittest.main()
