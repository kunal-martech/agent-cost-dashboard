import json
import os
import re
import shutil
import subprocess
import unittest

from agentcost.analyze import analyze, read_jsonl, round_floats
from agentcost.generator import generate_rows
from agentcost.pricing import load_prices
from agentcost.report import render_markdown
from tests.helpers import PRICES, ROOT, SAMPLE, SAMPLE_SUMMARY

DOCS = os.path.join(ROOT, "docs")
BAD = "s" + "eo"
USERS = "/" + "Users" + "/"


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class SampleConsistencyTests(unittest.TestCase):
    def test_sample_matches_generator(self):
        rows = generate_rows(30, 1)
        with open(SAMPLE, encoding="utf-8") as fh:
            self.assertEqual(len(rows), sum(1 for _ in fh))

    def test_sample_first_row_matches_generator(self):
        with open(SAMPLE, encoding="utf-8") as fh:
            first = json.loads(fh.readline())
        self.assertEqual(first, {k: v for k, v in generate_rows(30, 1)[0].items()})

    def test_committed_summary_is_fresh(self):
        rows, sk, ex = read_jsonl(SAMPLE)
        fresh = round_floats(analyze(rows, load_prices(PRICES), skipped=sk, skip_examples=ex))
        with open(SAMPLE_SUMMARY, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), fresh)

    def test_committed_report_is_fresh(self):
        with open(SAMPLE_SUMMARY, encoding="utf-8") as fh:
            s = json.load(fh)
        self.assertEqual(read("docs", "sample", "report.md"), render_markdown(s))

    def test_docs_prices_copy_identical(self):
        self.assertEqual(read("prices.json"), read("docs", "prices.json"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class JsParityTests(unittest.TestCase):
    def test_js_matches_python_totals(self):
        script = (
            "const A=require(%s),fs=require('fs');"
            "const p=JSON.parse(fs.readFileSync(%s,'utf8'));"
            "const s=A.analyzeText(fs.readFileSync(%s,'utf8'),p);"
            "console.log(JSON.stringify(s));"
            % (json.dumps(os.path.join(DOCS, "cost.js")), json.dumps(PRICES), json.dumps(SAMPLE))
        )
        out = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout
        js = json.loads(out)
        with open(SAMPLE_SUMMARY, encoding="utf-8") as fh:
            py = json.load(fh)
        self.assertAlmostEqual(js["totals"]["cost"], py["totals"]["cost"], places=5)
        self.assertEqual(js["totals"]["calls"], py["totals"]["calls"])
        self.assertEqual(js["totals"]["tokens"], py["totals"]["tokens"])
        self.assertEqual(js["totals"]["tasks"], py["totals"]["tasks"])
        self.assertEqual(js["totals"]["successful_tasks"], py["totals"]["successful_tasks"])
        self.assertAlmostEqual(js["what_if"]["prompt_caching"]["total_savings"],
                               py["what_if"]["prompt_caching"]["total_savings"], places=5)
        self.assertEqual([w["workflow"] for w in js["by_workflow"]], [w["workflow"] for w in py["by_workflow"]])
        self.assertEqual([r["task_id"] for r in js["top_runs"]], [r["task_id"] for r in py["top_runs"]])
        for a, b in zip(js["by_day"], py["by_day"]):
            self.assertEqual(a["date"], b["date"])
            self.assertAlmostEqual(a["cost"], b["cost"], places=5)


class ReadmeTests(unittest.TestCase):
    def test_readme_notes_dated_model_ids_and_residency(self):
        t = read("README.md")
        self.assertIn("response.model", t)
        self.assertIn("-YYYYMMDD", t)
        self.assertIn("1.1x", t)


class DocsStaticTests(unittest.TestCase):
    def test_csp_present_and_strict(self):
        html = read("docs", "index.html")
        m = re.search(r'Content-Security-Policy" content="([^"]+)"', html)
        self.assertIsNotNone(m)
        csp = m.group(1)
        self.assertIn("default-src 'none'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("unsafe", csp)
        self.assertIn("connect-src 'self'", csp)

    def test_no_inline_script_or_style(self):
        html = read("docs", "index.html")
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")
        self.assertNotIn("<style", html)
        self.assertNotRegex(html, r'\sstyle="')
        self.assertNotRegex(html, r"\son[a-z]+=")

    def test_no_external_urls_in_page_code(self):
        for f in ("index.html", "app.js", "cost.js", "style.css"):
            text = read("docs", f)
            text = text.replace("http://www.w3.org/2000/svg", "")
            self.assertNotRegex(text, r"https?://", f)

    def test_no_unsafe_dom_apis(self):
        for f in ("app.js", "cost.js"):
            t = read("docs", f)
            for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
                        "new Function", "XMLHttpRequest", "WebSocket", "sendBeacon", "localStorage"):
                self.assertNotIn(bad, t, f + " uses " + bad)

    def test_fetches_are_same_origin_relative(self):
        t = read("docs", "app.js")
        urls = re.findall(r'fetch\("([^"]+)"', t)
        self.assertEqual(sorted(urls), ["prices.json", "sample/usage.jsonl"])

    def test_no_chart_library(self):
        html = read("docs", "index.html")
        self.assertEqual(re.findall(r'<script src="([^"]+)"', html), ["cost.js", "app.js"])

    def test_html_has_lang_and_title(self):
        html = read("docs", "index.html")
        self.assertIn('<html lang="en">', html)
        self.assertIn("<title>", html)

    def test_status_is_live_region(self):
        self.assertIn('aria-live="polite"', read("docs", "index.html"))

    def test_charts_have_table_view(self):
        self.assertGreaterEqual(read("docs", "app.js").count("tableView("), 3)

    def test_failed_load_hides_old_results(self):
        t = read("docs", "app.js")
        self.assertIn("function failLoad", t)
        self.assertIn('$("dash").hidden = true', t)
        # the only setStatus(..., true) call is the one inside failLoad
        self.assertEqual(len(re.findall(r"setStatus\([^;]*, true\)", t)), 1)

    def test_long_labels_truncated_with_full_title(self):
        t = read("docs", "app.js")
        self.assertIn("shorten(d[key])", t)
        self.assertIn('lbl.appendChild(sv("title", null, d[key]))', t)

    def test_css_select_and_kpi_clamp(self):
        css = read("docs", "style.css")
        self.assertRegex(css, r"select \{[^}]*max-width: 100%")
        self.assertRegex(css, r"\.kpi \.value \{[^}]*line-clamp: 2")

    def test_unpriced_warning_in_total_cost_kpi(self):
        t = read("docs", "app.js")
        self.assertRegex(t, r'kpi\("Total cost",[^\n]*warning\)')
        self.assertIn("kpi-warning", t)

    def test_cost_per_task_uses_four_decimals_and_plural_helper(self):
        t = read("docs", "app.js")
        self.assertIn("usdTask(t.cost_per_successful_task)", t)
        self.assertIn("plural(s.meta.rows", t)

    def test_forced_colors_and_dark_css(self):
        css = read("docs", "style.css")
        self.assertIn("prefers-color-scheme: dark", css)
        self.assertIn("forced-colors", css)


class RepoRuleTests(unittest.TestCase):
    def _files(self):
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", ".work", "__pycache__")]
            for f in files:
                yield os.path.join(base, f)

    def test_banned_word_absent(self):
        for p in self._files():
            with open(p, encoding="utf-8", errors="ignore") as fh:
                self.assertNotIn(BAD, fh.read().lower(), p)

    def test_no_user_paths(self):
        for p in self._files():
            if p.endswith(".pyc"):
                continue
            with open(p, encoding="utf-8", errors="ignore") as fh:
                self.assertNotIn(USERS, fh.read(), p)

    def test_license(self):
        t = read("LICENSE")
        self.assertIn("MIT License", t)
        self.assertIn("Copyright (c) 2026 Kunal Yadav", t)

    def test_gitignore_has_work(self):
        self.assertIn(".work/", read(".gitignore"))

    def test_python_files_have_no_third_party_imports(self):
        stdlib = {"argparse", "datetime", "json", "os", "random", "re", "sys", "shutil"}
        for f in os.listdir(os.path.join(ROOT, "agentcost")):
            if not f.endswith(".py"):
                continue
            for m in re.findall(r"^(?:import|from)\s+([A-Za-z_]+)", read("agentcost", f), re.M):
                self.assertTrue(m in stdlib or m in ("agentcost",), f + " imports " + m)


if __name__ == "__main__":
    unittest.main()
