"""Render the summary as a Markdown report."""


def usd(x):
    if x is None:
        return "n/a"
    return "${:,.2f}".format(x) if abs(x) >= 0.01 or x == 0 else "${:,.4f}".format(x)


def usd_task(x):
    """Cost-per-task figures: 4 decimals when under $1, so small values are visible."""
    if x is None:
        return "n/a"
    return "${:,.4f}".format(x) if abs(x) < 1 else usd(x)


def plural(n, word):
    return "%s %s%s" % (num(n), word, "" if n == 1 else "s")


def unpriced_calls(summary):
    meta = summary["meta"]
    models = meta.get("unpriced_models") or []
    if meta.get("unpriced_calls") is not None:
        return meta["unpriced_calls"]
    return sum(m["calls"] for m in summary["by_model"] if m["model"] in models)


def unpriced_warning(summary, short=False):
    """Text to show next to the total cost when some calls had no price. '' if none."""
    models = summary["meta"].get("unpriced_models") or []
    if not models:
        return ""
    calls = unpriced_calls(summary)
    if short:
        return " (WARNING: %s on unpriced models counted at $0)" % plural(calls, "call")
    return ("WARNING: %s on %s not in prices.json %s counted at $0, so this total is too low (%s)."
            % (plural(calls, "call"), plural(len(models), "model"),
               "is" if calls == 1 else "are", ", ".join(models)))


def pct(x):
    return "{:.1f}%".format(x * 100)


def num(n):
    return "{:,}".format(n)


def _table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return out


def headline(summary):
    """The three headline facts: total, top workflow, caching what-if."""
    t = summary["totals"]
    top = summary["by_workflow"][0] if summary["by_workflow"] else None
    return {
        "total_cost": t["cost"],
        "top_workflow": top["workflow"] if top else None,
        "top_workflow_cost": top["cost"] if top else 0.0,
        "top_workflow_share": (top["cost"] / t["cost"]) if top and t["cost"] else 0.0,
        "caching_savings": summary["what_if"]["prompt_caching"]["total_savings"],
    }


def render_markdown(summary):
    t = summary["totals"]
    p = summary["prices"]
    meta = summary["meta"]
    wi = summary["what_if"]
    h = headline(summary)
    L = []
    L.append("# Agent cost report")
    L.append("")
    L.append("Period: %s to %s (%d days with usage). Prices: %s, as of %s. "
             "**Check current pricing** before acting on these figures."
             % ((meta["first_timestamp"] or "")[:10], (meta["last_timestamp"] or "")[:10],
                meta["days_with_usage"], p.get("currency", "USD"), p["as_of"]))
    L.append("")
    L.append("## Headline")
    L.append("")
    L.append("- Total cost: **%s** across %s and %s."
             % (usd(t["cost"]), plural(t["calls"], "API call"), plural(t["tasks"], "task")))
    warn = unpriced_warning(summary)
    if warn:
        L.append("  - **%s**" % warn)
    if h["top_workflow"]:
        L.append("- Most expensive workflow: **%s**, %s (%s of total)."
                 % (h["top_workflow"], usd(h["top_workflow_cost"]),
                    pct(h["top_workflow_share"])))
    L.append("- Cost per successful task: **%s**. Cache hit rate: **%s**."
             % (usd_task(t["cost_per_successful_task"]), pct(t["cache_hit_rate"])))
    L.append("- What-if, prompt caching on calls that do not use it: save about **%s**."
             % usd(h["caching_savings"]))
    L.append("")
    L.append("## Key numbers")
    L.append("")
    L += _table(["Metric", "Value"], [
        ["Total cost", usd(t["cost"]) + (" (WARNING: %s unpriced)" % plural(
            unpriced_calls(summary), "call") if warn else "")],
        ["API calls", num(t["calls"])],
        ["Tasks (successful / total)", "%s / %s" % (num(t["successful_tasks"]), num(t["tasks"]))],
        ["Cost per successful task", usd_task(t["cost_per_successful_task"])],
        ["Cache hit rate (cache read / all input tokens)", pct(t["cache_hit_rate"])],
        ["Spent on failed calls", usd(t["wasted_cost_failed_calls"])],
        ["Spent on tasks that never succeeded", usd(t["cost_of_failed_tasks"])],
    ])
    L.append("")
    L.append("## Cost per day")
    L.append("")
    L += _table(["Date", "Cost", "Calls"],
                [[d["date"], usd(d["cost"]), num(d["calls"])] for d in summary["by_day"]])
    L.append("")
    L.append("## Cost per workflow")
    L.append("")
    L += _table(["Workflow", "Cost", "Share", "Calls", "Tasks ok / total",
                 "Cost per successful task", "Cache hit rate"],
                [[w["workflow"], usd(w["cost"]),
                  pct(w["cost"] / t["cost"] if t["cost"] else 0),
                  num(w["calls"]),
                  "%s / %s" % (num(w["successful_tasks"]), num(w["tasks"])),
                  usd(w["cost_per_successful_task"]), pct(w["cache_hit_rate"])]
                 for w in summary["by_workflow"]])
    L.append("")
    L.append("## Cost per agent")
    L.append("")
    L += _table(["Agent", "Cost", "Calls"],
                [[a["agent"], usd(a["cost"]), num(a["calls"])] for a in summary["by_agent"]])
    L.append("")
    L.append("## Cost per model")
    L.append("")
    L += _table(["Model", "Cost", "Calls", "Cache hit rate"],
                [[m["model"], usd(m["cost"]), num(m["calls"]), pct(m["cache_hit_rate"])]
                 for m in summary["by_model"]])
    L.append("")
    L.append("## Tokens")
    L.append("")
    tk = t["tokens"]
    L += _table(["Type", "Tokens"], [
        ["Input (uncached)", num(tk["input"])],
        ["Output", num(tk["output"])],
        ["Cache read", num(tk["cache_read"])],
        ["Cache write", num(tk["cache_write"])],
    ])
    L.append("")
    L.append("## Most expensive runs")
    L.append("")
    L.append("A run is one task_id: all its calls, including retries.")
    L.append("")
    L += _table(["Task", "Workflow", "Cost", "Calls", "Succeeded"],
                [[r["task_id"], r["workflow"], usd(r["cost"]), num(r["calls"]),
                  "yes" if r["success"] else "no"] for r in summary["top_runs"]])
    L.append("")
    L.append("## What if")
    L.append("")
    L.append("Each what-if is computed on its own and they are not additive. "
             "See the README for the method.")
    L.append("")
    L.append("### A different model for a workflow")
    L.append("")
    L.append("Reprices the workflow's tokens on each model in prices.json. "
             "Quality is not tested: try on a sample first. Top two cheaper options per workflow.")
    L.append("")
    rows = []
    for ms in wi["model_switch"]:
        for a in [a for a in ms["alternatives"] if a["savings"] > 0][:2]:
            rows.append([ms["workflow"], usd(ms["current_cost"]), a["model"],
                         usd(a["cost"]), usd(a["savings"])])
    L += _table(["Workflow", "Current cost", "Switch to", "New cost", "Saving"], rows)
    L.append("")
    pc = wi["prompt_caching"]
    a = pc["assumptions"]
    L.append("### Turn on prompt caching")
    L.append("")
    L.append("Assumes %s of the input on uncached calls is a repeated prefix, %s of "
             "those tokens are cache reads (the rest cache writes), and the prefix is at "
             "least %s tokens." % (pct(a["prefix_share"]), pct(a["cache_hit_rate"]),
                                   num(a["min_prefix_tokens"])))
    L.append("")
    L += _table(["Workflow", "Eligible calls", "Saving"],
                [[c["workflow"], num(c["eligible_calls"]), usd(c["savings"])]
                 for c in pc["by_workflow"]])
    L.append("")
    L.append("Total: %s." % usd(pc["total_savings"]))
    L.append("")
    b = wi["batch"]
    L.append("### Batch API at %s off" % pct(b["discount"]))
    L.append("")
    L.append("Only for work that can wait. Upper bound if every row below qualified.")
    L.append("")
    L += _table(["Workflow", "Cost", "Saving if batched"],
                [[x["workflow"], usd(x["cost"]), usd(x["savings"])] for x in b["by_workflow"]])
    L.append("")
    L.append("Total if all batched: %s." % usd(b["total_savings_if_all"]))
    L.append("")
    L.append("## Data notes")
    L.append("")
    L.append("- Rows read: %s. Rows skipped as invalid: %s." % (num(meta["rows"]), num(meta["skipped_rows"])))
    for ex in meta["skipped_examples"]:
        L.append("  - " + ex)
    if meta["unpriced_models"]:
        L.append("- Models missing from prices.json (counted at $0, add them): "
                 + ", ".join(meta["unpriced_models"]))
    if meta.get("large_token_rows"):
        L.append("- %s over 100,000,000 tokens in one field. Check the units."
                 % plural(meta["large_token_rows"], "row"))
    L.append("- Price source: " + p["source"])
    L.append("")
    return "\n".join(L)
