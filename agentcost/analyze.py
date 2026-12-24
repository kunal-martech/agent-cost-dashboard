"""Parse a usage log and build the summary used by the report and dashboard.

The JavaScript twin of this file is docs/cost.js. Both must give the same
totals on the same input; tests/test_parity_and_docs.py and tests/js_cost.test.js
check that.
"""
import datetime
import json
import re

from .pricing import batch_discount, call_cost, priced_models

SCHEMA_VERSION = 1
REQUIRED = (
    "timestamp",
    "workflow",
    "agent",
    "model",
    "input_tokens",
    "output_tokens",
    "success",
    "task_id",
)
INT_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "latency_ms",
)
STR_FIELDS = ("workflow", "agent", "model", "task_id")
OPTIONAL_INT = ("cache_read_tokens", "cache_write_tokens", "latency_ms")
TS_RE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})")
DATED_ID_RE = re.compile(r"-[0-9]{8}$")
TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
LARGE_TOKENS = 100000000

DEFAULT_PREFIX_SHARE = 0.6
DEFAULT_CACHE_HIT = 0.9
DEFAULT_MIN_PREFIX = 1024
TOP_RUNS = 10
MAX_SKIP_EXAMPLES = 5


def _is_int(v):
    """Non-negative whole number. 12.0 counts (JavaScript cannot tell it from 12)."""
    if isinstance(v, bool):
        return False
    if isinstance(v, float):
        return v >= 0 and v.is_integer()
    return isinstance(v, int) and v >= 0


def valid_date_prefix(ts):
    """True if the first 10 characters are a real calendar date."""
    m = TS_RE.match(ts)
    if not m:
        return False
    try:
        datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return False
    return True


def normalize_model(name):
    """Strip a trailing -YYYYMMDD (response.model may be a dated snapshot ID)."""
    return DATED_ID_RE.sub("", name)


def find_model(models, name):
    """Price entry for a model id: exact match first, then without a date suffix."""
    if name in models:
        return models[name]
    return models.get(normalize_model(name))


def parse_row(obj):
    """Validate one decoded JSON value. Returns (row, None) or (None, reason)."""
    if not isinstance(obj, dict):
        return None, "not a JSON object"
    for f in REQUIRED:
        if f not in obj:
            return None, "missing field " + f
    ts = obj["timestamp"]
    if not isinstance(ts, str) or not valid_date_prefix(ts):
        return None, "bad timestamp"
    for f in STR_FIELDS:
        if not isinstance(obj[f], str) or obj[f] == "":
            return None, "bad " + f
    if not isinstance(obj["success"], bool):
        return None, "success must be true or false"
    row = {
        "timestamp": ts,
        "workflow": obj["workflow"],
        "agent": obj["agent"],
        "model": obj["model"],
        "task_id": obj["task_id"],
        "success": obj["success"],
    }
    for f in INT_FIELDS:
        if f in obj:
            if not _is_int(obj[f]):
                return None, "bad " + f
            row[f] = int(obj[f])
        elif f in OPTIONAL_INT:
            row[f] = 0
        else:
            return None, "missing field " + f
    return row, None


def parse_jsonl(lines):
    """Parse an iterable of text lines. Returns (rows, skipped_count, examples)."""
    rows = []
    skipped = 0
    examples = []
    for n, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            row, why = None, "invalid JSON"
        else:
            row, why = parse_row(obj)
        if row is None:
            skipped += 1
            if len(examples) < MAX_SKIP_EXAMPLES:
                examples.append("line %d: %s" % (n, why))
        else:
            rows.append(row)
    return rows, skipped, examples


def read_jsonl(path):
    # utf-8-sig drops a leading byte order mark, like the dashboard does
    with open(path, "r", encoding="utf-8-sig") as fh:
        return parse_jsonl(fh)


def _zero_tokens():
    return {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}


def _bucket():
    return {"cost": 0.0, "calls": 0, "tokens": _zero_tokens()}


def _add(b, row, cost):
    b["cost"] += cost
    b["calls"] += 1
    t = b["tokens"]
    t["input"] += row["input_tokens"]
    t["output"] += row["output_tokens"]
    t["cache_read"] += row["cache_read_tokens"]
    t["cache_write"] += row["cache_write_tokens"]


def hit_rate(t):
    total = t["input"] + t["cache_read"] + t["cache_write"]
    return t["cache_read"] / total if total else 0.0


def _per_success(cost, successes):
    return cost / successes if successes else None


def _sorted_buckets(d, key):
    items = []
    for name, b in d.items():
        e = {key: name}
        e.update(b)
        e["cache_hit_rate"] = hit_rate(b["tokens"])
        items.append(e)
    items.sort(key=lambda e: (-e["cost"], e[key]))
    return items


def analyze(rows, prices, prefix_share=DEFAULT_PREFIX_SHARE,
            cache_hit=DEFAULT_CACHE_HIT, min_prefix=DEFAULT_MIN_PREFIX,
            skipped=0, skip_examples=None):
    models = prices["models"]
    disc = batch_discount(prices)
    days, wfs, agents, mods = {}, {}, {}, {}
    total = _bucket()
    tasks = {}
    unpriced = set()
    unpriced_calls = 0
    large_rows = 0
    wasted = 0.0
    cache_save = {}
    first_ts = last_ts = None

    for row in rows:
        m = find_model(models, row["model"])
        if any(row[f] > LARGE_TOKENS for f in TOKEN_FIELDS):
            large_rows += 1
        if m is None:
            unpriced.add(row["model"])
            unpriced_calls += 1
            cost = 0.0
        else:
            cost = call_cost(m, row["input_tokens"], row["output_tokens"],
                             row["cache_read_tokens"], row["cache_write_tokens"])
        day = row["timestamp"][:10]
        for d, k in ((days, day), (wfs, row["workflow"]),
                     (agents, row["agent"]), (mods, row["model"])):
            if k not in d:
                d[k] = _bucket()
            _add(d[k], row, cost)
        _add(total, row, cost)
        if not row["success"]:
            wasted += cost
        ts = row["timestamp"]
        if first_ts is None or ts < first_ts:
            first_ts = ts
        if last_ts is None or ts > last_ts:
            last_ts = ts
        t = tasks.get(row["task_id"])
        if t is None:
            t = {"task_id": row["task_id"], "workflow": row["workflow"],
                 "cost": 0.0, "calls": 0, "success": False,
                 "first_timestamp": ts}
            tasks[row["task_id"]] = t
        t["cost"] += cost
        t["calls"] += 1
        if row["success"]:
            t["success"] = True
        if ts < t["first_timestamp"]:
            t["first_timestamp"] = ts
        # caching what-if: only calls that used no caching, with a big enough prefix
        if (m is not None and row["cache_read_tokens"] == 0
                and row["cache_write_tokens"] == 0):
            prefix = row["input_tokens"] * prefix_share
            if prefix >= min_prefix:
                keep = (cache_hit * m["cache_read_multiplier"]
                        + (1 - cache_hit) * m["cache_write_multiplier"])
                saved = prefix * m["input"] * (1 - keep) / 1e6
                s = cache_save.setdefault(row["workflow"], {"savings": 0.0, "calls": 0})
                s["savings"] += saved
                s["calls"] += 1

    # per-workflow / total task counts
    wf_tasks = {}
    for t in tasks.values():
        e = wf_tasks.setdefault(t["workflow"], {"tasks": 0, "ok": 0, "cost": 0.0})
        e["tasks"] += 1
        e["cost"] += t["cost"]
        if t["success"]:
            e["ok"] += 1
    ok_tasks = sum(1 for t in tasks.values() if t["success"])
    failed_task_cost = sum(t["cost"] for t in tasks.values() if not t["success"])

    by_workflow = _sorted_buckets(wfs, "workflow")
    for e in by_workflow:
        wt = wf_tasks.get(e["workflow"], {"tasks": 0, "ok": 0})
        e["tasks"] = wt["tasks"]
        e["successful_tasks"] = wt["ok"]
        e["cost_per_successful_task"] = _per_success(e["cost"], wt["ok"])

    total_out = {
        "cost": total["cost"],
        "calls": total["calls"],
        "tokens": total["tokens"],
        "cache_hit_rate": hit_rate(total["tokens"]),
        "tasks": len(tasks),
        "successful_tasks": ok_tasks,
        "failed_tasks": len(tasks) - ok_tasks,
        "cost_per_successful_task": _per_success(total["cost"], ok_tasks),
        "wasted_cost_failed_calls": wasted,
        "cost_of_failed_tasks": failed_task_cost,
    }

    by_day = []
    for k in sorted(days):
        e = {"date": k}
        e.update(days[k])
        by_day.append(e)

    top = sorted(tasks.values(), key=lambda t: (-t["cost"], t["task_id"]))[:TOP_RUNS]

    # model-switch what-if: reprice each workflow's tokens on every priced model
    targets = priced_models(prices)
    model_switch = []
    for e in by_workflow:
        tk = e["tokens"]
        alts = []
        for name in targets:
            c = call_cost(models[name], tk["input"], tk["output"],
                          tk["cache_read"], tk["cache_write"])
            alts.append({"model": name, "cost": c, "savings": e["cost"] - c})
        alts.sort(key=lambda a: (-a["savings"], a["model"]))
        model_switch.append({"workflow": e["workflow"],
                             "current_cost": e["cost"], "alternatives": alts})

    caching = []
    for e in by_workflow:
        s = cache_save.get(e["workflow"], {"savings": 0.0, "calls": 0})
        caching.append({"workflow": e["workflow"], "eligible_calls": s["calls"],
                        "savings": s["savings"]})
    batch = [{"workflow": e["workflow"], "cost": e["cost"],
              "savings": e["cost"] * disc} for e in by_workflow]

    return {
        "schema_version": SCHEMA_VERSION,
        "totals": total_out,
        "by_day": by_day,
        "by_workflow": by_workflow,
        "by_agent": _sorted_buckets(agents, "agent"),
        "by_model": _sorted_buckets(mods, "model"),
        "top_runs": top,
        "what_if": {
            "model_switch": model_switch,
            "prompt_caching": {
                "assumptions": {"prefix_share": prefix_share,
                                "cache_hit_rate": cache_hit,
                                "min_prefix_tokens": min_prefix},
                "by_workflow": caching,
                "total_savings": sum(c["savings"] for c in caching),
            },
            "batch": {
                "discount": disc,
                "by_workflow": batch,
                "total_savings_if_all": sum(b["savings"] for b in batch),
            },
        },
        "prices": prices,
        "meta": {
            "rows": len(rows),
            "skipped_rows": skipped,
            "skipped_examples": list(skip_examples or []),
            "unpriced_models": sorted(unpriced),
            "unpriced_calls": unpriced_calls,
            "large_token_rows": large_rows,
            "first_timestamp": first_ts,
            "last_timestamp": last_ts,
            "days_with_usage": len(days),
        },
    }


def round_floats(obj, places=6):
    if isinstance(obj, float):
        return round(obj, places)
    if isinstance(obj, dict):
        return {k: round_floats(v, places) for k, v in obj.items()}
    if isinstance(obj, list):
        return [round_floats(v, places) for v in obj]
    return obj
