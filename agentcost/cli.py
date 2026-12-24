"""Command line: python3 -m agentcost generate | analyze."""
import argparse
import json
import os
import sys

from . import __version__
from .analyze import (DEFAULT_CACHE_HIT, DEFAULT_MIN_PREFIX, DEFAULT_PREFIX_SHARE,
                      analyze, read_jsonl, round_floats)
from .generator import DEFAULT_START, generate_rows, write_jsonl
from .pricing import PricingError, load_prices
from .report import headline, plural, render_markdown, unpriced_warning, usd


def _frac(text):
    v = float(text)
    if not 0 <= v <= 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return v


def build_parser():
    p = argparse.ArgumentParser(prog="agentcost",
                                description="Cost analysis for AI agent usage logs.")
    p.add_argument("--version", action="version", version="agentcost " + __version__)
    sub = p.add_subparsers(dest="command")

    g = sub.add_parser("generate", help="write a synthetic usage log")
    g.add_argument("--days", type=int, default=30)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--start", default=DEFAULT_START, help="first day, YYYY-MM-DD")
    g.add_argument("--out", default="usage.jsonl")

    a = sub.add_parser("analyze", help="analyze a usage log")
    a.add_argument("usage", help="usage JSONL file")
    a.add_argument("--prices", default=None, help="prices.json (default: the repo copy)")
    a.add_argument("--out-dir", default=".", help="where to write summary.json and report.md")
    a.add_argument("--prefix-share", type=_frac, default=DEFAULT_PREFIX_SHARE)
    a.add_argument("--cache-hit", type=_frac, default=DEFAULT_CACHE_HIT)
    a.add_argument("--min-prefix", type=int, default=DEFAULT_MIN_PREFIX)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    if args.command == "generate":
        if args.days < 1:
            print("error: --days must be at least 1", file=sys.stderr)
            return 2
        try:
            rows = generate_rows(args.days, args.seed, args.start)
        except ValueError as e:
            print("error: %s" % e, file=sys.stderr)
            return 2
        try:
            write_jsonl(rows, args.out)
        except OSError as e:
            print("error: cannot write %s: %s" % (args.out, e), file=sys.stderr)
            return 2
        print("wrote %s to %s" % (plural(len(rows), "row"), args.out))
        return 0
    # analyze
    try:
        prices = load_prices(args.prices)
    except (OSError, ValueError) as e:
        print("error: cannot load prices: %s" % e, file=sys.stderr)
        return 2
    try:
        rows, skipped, examples = read_jsonl(args.usage)
    except UnicodeDecodeError as e:
        print("error: %s is not valid UTF-8 text: %s" % (args.usage, e), file=sys.stderr)
        return 2
    except OSError as e:
        print("error: cannot read usage file: %s" % e, file=sys.stderr)
        return 2
    if not rows:
        print("error: no valid rows in %s (%d skipped)" % (args.usage, skipped),
              file=sys.stderr)
        return 1
    summary = round_floats(analyze(rows, prices, args.prefix_share, args.cache_hit,
                                   args.min_prefix, skipped, examples))
    spath = os.path.join(args.out_dir, "summary.json")
    rpath = os.path.join(args.out_dir, "report.md")
    try:
        os.makedirs(args.out_dir, exist_ok=True)
        with open(spath, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
            fh.write("\n")
        with open(rpath, "w", encoding="utf-8") as fh:
            fh.write(render_markdown(summary))
    except OSError as e:
        print("error: cannot write output: %s" % e, file=sys.stderr)
        return 2
    h = headline(summary)
    print("total cost %s%s, top workflow %s, caching what-if saves %s"
          % (usd(h["total_cost"]), unpriced_warning(summary, short=True),
             h["top_workflow"], usd(h["caching_savings"])))
    print("wrote %s and %s" % (spath, rpath))
    return 0
