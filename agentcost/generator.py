"""Synthetic usage-log generator: a made-up month for a marketing agency.

Nothing here reads real data. Every number comes from a seeded random
generator, so the same seed always produces the same file.
"""
import datetime
import json
import random

FIELDS = (
    "timestamp",
    "workflow",
    "agent",
    "model",
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "success",
    "task_id",
    "latency_ms",
)

# Each step: (agent, model, (input lo, hi), (output lo, hi)). Input ranges are
# the full prompt size; if the task uses prompt caching, ~65% of it is cached.
WORKFLOWS = [
    {
        "name": "blog drafts",
        "per_weekday": (6, 10),
        "cache_rate": 0.7,
        "fail": 0.05,
        "steps": [
            ("research-agent", "claude-sonnet-5-5", (5000, 12000), (800, 2000)),
            ("draft-agent", "claude-opus-5-5", (8000, 16000), (2500, 5000)),
            ("edit-agent", "claude-sonnet-5-5", (4000, 9000), (600, 1500)),
        ],
    },
    {
        "name": "meta descriptions",
        "per_weekday": (25, 45),
        "cache_rate": 0.1,
        "fail": 0.03,
        "steps": [
            ("meta-agent", "claude-sonnet-5-5", (1500, 3200), (150, 400)),
        ],
    },
    {
        "name": "client reports",
        "per_weekday": (3, 6),
        "cache_rate": 0.4,
        "fail": 0.06,
        "steps": [
            ("data-agent", "claude-sonnet-5-5", (18000, 45000), (1200, 3000)),
            ("report-agent", "claude-opus-5-5", (12000, 30000), (2500, 6000)),
        ],
    },
    {
        "name": "ad copy",
        "per_weekday": (15, 28),
        "cache_rate": 0.3,
        "fail": 0.08,
        "steps": [
            ("copy-agent", "claude-sonnet-4-6", (2000, 4500), (500, 1400)),
            ("compliance-agent", "claude-haiku-4-5", (1000, 2500), (100, 300)),
        ],
    },
    {
        "name": "QA review",
        "per_weekday": (10, 20),
        "cache_rate": 0.2,
        "fail": 0.03,
        "steps": [
            ("qa-agent", "claude-opus-5-5", (8000, 22000), (400, 1200)),
        ],
    },
]

WEEKEND_FACTOR = 0.15
MAX_ATTEMPTS = 3
PREFIX_SHARE = 0.65
COLD_WRITE_RATE = 0.15
RUNAWAY_RATE = 0.015
HARD_TASK_RATE = 0.06  # tasks that keep failing (bad brief, tool errors)
HARD_TASK_FAIL = 0.65
DEFAULT_START = "2026-11-01"


def _tri(rng, lo, hi):
    return int(round(rng.triangular(lo, hi, lo + (hi - lo) * 0.35)))


def generate_rows(days=30, seed=1, start=DEFAULT_START):
    """Return a list of usage rows (dicts), sorted by timestamp."""
    if days < 1:
        raise ValueError("days must be >= 1")
    rng = random.Random(seed)
    first_day = datetime.datetime.strptime(start, "%Y-%m-%d")
    rows = []
    task_no = 0
    for d in range(days):
        day = first_day + datetime.timedelta(days=d)
        factor = WEEKEND_FACTOR if day.weekday() >= 5 else 1.0
        for wf in WORKFLOWS:
            lo, hi = wf["per_weekday"]
            n_tasks = max(0, int(round(rng.randint(lo, hi) * factor)))
            for _ in range(n_tasks):
                task_no += 1
                task_id = "task-%06d" % task_no
                _make_task(rng, rows, wf, task_id, day)
    rows.sort(key=lambda r: (r["timestamp"], r["task_id"]))
    return rows


def _make_task(rng, rows, wf, task_id, day):
    start_s = rng.randint(5 * 3600, 19 * 3600)
    clock_ms = start_s * 1000 + rng.randint(0, 999)
    cached_task = rng.random() < wf["cache_rate"]
    runaway = rng.random() < RUNAWAY_RATE
    mult = rng.uniform(3.0, 5.0) if runaway else 1.0
    fail_p = HARD_TASK_FAIL if rng.random() < HARD_TASK_RATE else wf["fail"]
    for agent, model, in_rng, out_rng in wf["steps"]:
        total_in = int(_tri(rng, *in_rng) * mult)
        nominal_out = int(_tri(rng, *out_rng) * mult)
        step_ok = False
        for _attempt in range(MAX_ATTEMPTS):
            ok = rng.random() >= fail_p
            out = nominal_out if ok else int(nominal_out * rng.uniform(0.0, 0.2))
            cr = cw = 0
            inp = total_in
            if cached_task:
                prefix = int(total_in * PREFIX_SHARE)
                if rng.random() < COLD_WRITE_RATE:
                    cw = prefix
                else:
                    cr = prefix
                inp = total_in - prefix
            latency = int(400 + out * rng.uniform(8.0, 18.0))
            ts = day + datetime.timedelta(milliseconds=clock_ms)
            rows.append(
                {
                    "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "workflow": wf["name"],
                    "agent": agent,
                    "model": model,
                    "input_tokens": inp,
                    "output_tokens": out,
                    "cache_read_tokens": cr,
                    "cache_write_tokens": cw,
                    "success": ok,
                    "task_id": task_id,
                    "latency_ms": latency,
                }
            )
            clock_ms += latency + rng.randint(200, 3000)
            if ok:
                step_ok = True
                break
        if not step_ok:
            return  # task failed; later steps never run


def write_jsonl(rows, path):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps({k: r[k] for k in FIELDS}, separators=(",", ":")))
            fh.write("\n")
