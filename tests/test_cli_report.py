import contextlib
import io
import json
import os
import tempfile
import unittest

from agentcost.cli import main
from agentcost.report import headline, plural, render_markdown, usd, usd_task, pct
from agentcost.analyze import analyze, read_jsonl, round_floats
from agentcost.pricing import load_prices
from tests.helpers import PRICES, SAMPLE, row


def run_cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(list(args))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def test_generate_and_analyze(self):
        with tempfile.TemporaryDirectory() as d:
            u = os.path.join(d, "u.jsonl")
            code, out, _ = run_cli("generate", "--days", "5", "--seed", "3", "--out", u)
            self.assertEqual(code, 0)
            self.assertIn("rows", out)
            code, out, _ = run_cli("analyze", u, "--out-dir", os.path.join(d, "o"))
            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists(os.path.join(d, "o", "summary.json")))
            self.assertTrue(os.path.exists(os.path.join(d, "o", "report.md")))
            self.assertIn("total cost", out)

    def test_summary_is_valid_json(self):
        with tempfile.TemporaryDirectory() as d:
            run_cli("analyze", SAMPLE, "--out-dir", d)
            with open(os.path.join(d, "summary.json"), encoding="utf-8") as fh:
                s = json.load(fh)
        self.assertEqual(s["schema_version"], 1)

    def test_no_command(self):
        code, out, _ = run_cli()
        self.assertEqual(code, 2)

    def test_missing_usage_file(self):
        code, _, err = run_cli("analyze", "/nonexistent/none.jsonl")
        self.assertEqual(code, 2)
        self.assertIn("error", err)

    def test_missing_prices_file(self):
        code, _, err = run_cli("analyze", SAMPLE, "--prices", "/nonexistent/p.json")
        self.assertEqual(code, 2)

    def test_empty_usage_file(self):
        with tempfile.TemporaryDirectory() as d:
            u = os.path.join(d, "e.jsonl")
            open(u, "w").close()
            code, _, err = run_cli("analyze", u, "--out-dir", d)
        self.assertEqual(code, 1)
        self.assertIn("no valid rows", err)

    def test_days_zero(self):
        code, _, err = run_cli("generate", "--days", "0")
        self.assertEqual(code, 2)

    def test_bad_fraction_option(self):
        code, _, _ = run_cli("analyze", SAMPLE, "--cache-hit", "2")
        self.assertEqual(code, 2)

    def test_custom_prices(self):
        with tempfile.TemporaryDirectory() as d:
            p = load_prices(PRICES)
            for m in p["models"].values():
                m["input"] = 0
                m["output"] = 0
            pp = os.path.join(d, "p.json")
            with open(pp, "w") as fh:
                json.dump(p, fh)
            run_cli("analyze", SAMPLE, "--prices", pp, "--out-dir", d)
            with open(os.path.join(d, "summary.json")) as fh:
                self.assertEqual(json.load(fh)["totals"]["cost"], 0)

    def test_version(self):
        code, out, _ = run_cli("--version")
        self.assertEqual(code, 0)

    def test_skipped_rows_reported(self):
        with tempfile.TemporaryDirectory() as d:
            u = os.path.join(d, "m.jsonl")
            with open(u, "w") as fh:
                fh.write("garbage\n")
                with open(SAMPLE) as src:
                    fh.write(src.readline())
            run_cli("analyze", u, "--out-dir", d)
            with open(os.path.join(d, "summary.json")) as fh:
                self.assertEqual(json.load(fh)["meta"]["skipped_rows"], 1)


class CliErrorTests(unittest.TestCase):
    def _write(self, d, name, data):
        p = os.path.join(d, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return p

    def test_bom_file_matches_plain_file(self):
        line = (json.dumps(row()) + "\n").encode("utf-8")
        with tempfile.TemporaryDirectory() as d:
            plain = self._write(d, "p.jsonl", line)
            bom = self._write(d, "b.jsonl", b"\xef\xbb\xbf" + line)
            c1, o1, _ = run_cli("analyze", plain, "--out-dir", os.path.join(d, "o1"))
            c2, o2, _ = run_cli("analyze", bom, "--out-dir", os.path.join(d, "o2"))
            self.assertEqual((c1, c2), (0, 0))
            with open(os.path.join(d, "o2", "summary.json")) as fh:
                self.assertEqual(json.load(fh)["meta"]["skipped_rows"], 0)

    def test_invalid_utf8_gives_error_not_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, "bad.jsonl", b'{"a": "\xff\xfe"}\n')
            code, _, err = run_cli("analyze", p, "--out-dir", os.path.join(d, "o"))
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("error:"))
        self.assertNotIn("Traceback", err)

    def test_unwritable_out_dir_gives_error(self):
        with tempfile.TemporaryDirectory() as d:
            blocker = self._write(d, "file", b"x")
            code, _, err = run_cli("analyze", SAMPLE, "--out-dir", os.path.join(blocker, "sub"))
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("error:"))
        self.assertNotIn("Traceback", err)

    def test_generate_unwritable_out_gives_error(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = run_cli("generate", "--days", "1", "--out", os.path.join(d, "no", "such", "u.jsonl"))
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("error:"))

    def test_unpriced_warning_next_to_total_in_cli_output_and_report(self):
        lines = [json.dumps(row()), json.dumps(row(model="mystery-model", task_id="t2")),
                 json.dumps(row(model="mystery-model", task_id="t3"))]
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, "u.jsonl", ("\n".join(lines) + "\n").encode("utf-8"))
            code, out, _ = run_cli("analyze", p, "--out-dir", d)
            with open(os.path.join(d, "report.md")) as fh:
                md = fh.read()
        self.assertEqual(code, 0)
        first = out.splitlines()[0]
        self.assertRegex(first, r"^total cost \$[0-9.]+ \(WARNING: 2 calls on unpriced models")
        total_line = [l for l in md.splitlines() if l.startswith("- Total cost")][0]
        self.assertIn("across 3 API calls and 3 tasks", total_line)
        idx = md.index(total_line)
        self.assertIn("WARNING: 2 calls on 1 model not in prices.json", md[idx:idx + 400])
        self.assertIn("mystery-model", md[idx:idx + 400])
        self.assertIn("(WARNING: 2 calls unpriced)", md)

    def test_no_warning_when_all_priced(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run_cli("analyze", SAMPLE, "--out-dir", d)
            with open(os.path.join(d, "report.md")) as fh:
                md = fh.read()
        self.assertNotIn("WARNING", out)
        self.assertNotIn("WARNING", md)

    def test_singular_grammar(self):
        self.assertEqual(plural(1, "row"), "1 row")
        self.assertEqual(plural(2, "row"), "2 rows")
        self.assertEqual(plural(0, "call"), "0 calls")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "o.jsonl")
            code, out, _ = run_cli("generate", "--days", "1", "--out", p)
            self.assertNotIn(" 1 rows", out)

    def test_report_singular_grammar(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, "one.jsonl", (json.dumps(row()) + "\n").encode())
            code, out, _ = run_cli("analyze", p, "--out-dir", d)
            with open(os.path.join(d, "report.md")) as fh:
                md = fh.read()
        self.assertIn("across 1 API call and 1 task.", md)

    def test_cost_per_task_four_decimals_under_one_dollar(self):
        self.assertEqual(usd_task(0.0522), "$0.0522")
        self.assertEqual(usd_task(0.5), "$0.5000")
        self.assertEqual(usd_task(1.5), "$1.50")
        self.assertEqual(usd_task(None), "n/a")


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows, sk, ex = read_jsonl(SAMPLE)
        cls.summary = round_floats(analyze(rows, load_prices(PRICES), skipped=sk, skip_examples=ex))
        cls.md = render_markdown(cls.summary)

    def test_sections(self):
        for h in ("## Headline", "## Cost per day", "## Cost per workflow", "## Cost per agent",
                  "## Cost per model", "## Tokens", "## Most expensive runs", "## What if"):
            self.assertIn(h, self.md)

    def test_check_current_pricing(self):
        self.assertIn("Check current pricing", self.md)

    def test_headline_values(self):
        h = headline(self.summary)
        self.assertEqual(h["top_workflow"], self.summary["by_workflow"][0]["workflow"])
        self.assertIn(usd(h["total_cost"]), self.md)

    def test_usd_format(self):
        self.assertEqual(usd(1234.5), "$1,234.50")
        self.assertEqual(usd(0.0077), "$0.0077")
        self.assertEqual(usd(None), "n/a")
        self.assertEqual(usd(0), "$0.00")

    def test_pct_format(self):
        self.assertEqual(pct(0.2071), "20.7%")

    def test_unpriced_note(self):
        s = analyze([{"timestamp": "2026-11-01T00:00:00Z", "workflow": "w", "agent": "a", "model": "zzz",
                      "input_tokens": 1, "output_tokens": 1, "cache_read_tokens": 0,
                      "cache_write_tokens": 0, "success": True, "task_id": "t", "latency_ms": 0}],
                    load_prices(PRICES))
        self.assertIn("zzz", render_markdown(s))

    def test_every_workflow_listed(self):
        for w in self.summary["by_workflow"]:
            self.assertIn(w["workflow"], self.md)


if __name__ == "__main__":
    unittest.main()
