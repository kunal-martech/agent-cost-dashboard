import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRICES = os.path.join(ROOT, "prices.json")
SAMPLE = os.path.join(ROOT, "docs", "sample", "usage.jsonl")
SAMPLE_SUMMARY = os.path.join(ROOT, "docs", "sample", "summary.json")


def row(**kw):
    base = {
        "timestamp": "2026-11-01T10:00:00Z", "workflow": "wf", "agent": "ag",
        "model": "claude-sonnet-5-5", "input_tokens": 1000, "output_tokens": 100,
        "cache_read_tokens": 0, "cache_write_tokens": 0, "success": True,
        "task_id": "t1", "latency_ms": 500,
    }
    base.update(kw)
    return base
