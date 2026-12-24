"""Rebuild docs/sample/* and docs/prices.json from the generator and prices.json.

Run from the repo root:  python3 scripts/build_sample.py
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agentcost.analyze import analyze, read_jsonl, round_floats  # noqa: E402
from agentcost.generator import generate_rows, write_jsonl  # noqa: E402
from agentcost.pricing import load_prices  # noqa: E402
from agentcost.report import render_markdown  # noqa: E402


def main():
    docs = os.path.join(ROOT, "docs")
    sample = os.path.join(docs, "sample")
    os.makedirs(sample, exist_ok=True)
    usage = os.path.join(sample, "usage.jsonl")
    write_jsonl(generate_rows(30, 1), usage)
    prices = load_prices(os.path.join(ROOT, "prices.json"))
    rows, skipped, ex = read_jsonl(usage)
    summary = round_floats(analyze(rows, prices, skipped=skipped, skip_examples=ex))
    with open(os.path.join(sample, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
        fh.write("\n")
    with open(os.path.join(sample, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(render_markdown(summary))
    shutil.copyfile(os.path.join(ROOT, "prices.json"), os.path.join(docs, "prices.json"))
    print("rebuilt docs/sample and docs/prices.json")


if __name__ == "__main__":
    main()
