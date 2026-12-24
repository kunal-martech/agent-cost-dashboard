"use strict";
// Run: node --test tests/js_cost.test.js
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const A = require("../docs/cost.js");

const root = path.join(__dirname, "..");
const prices = JSON.parse(fs.readFileSync(path.join(root, "prices.json"), "utf8"));
const sampleText = fs.readFileSync(path.join(root, "docs", "sample", "usage.jsonl"), "utf8");
const pySummary = JSON.parse(fs.readFileSync(path.join(root, "docs", "sample", "summary.json"), "utf8"));

function row(o) {
  return Object.assign({ timestamp: "2026-11-01T10:00:00Z", workflow: "wf", agent: "ag",
    model: "claude-sonnet-5-5", input_tokens: 1000, output_tokens: 100, cache_read_tokens: 0,
    cache_write_tokens: 0, success: true, task_id: "t1", latency_ms: 5 }, o || {});
}
const near = (a, b, eps) => assert.ok(Math.abs(a - b) <= (eps || 1e-6), a + " vs " + b);

test("callCost input and output", () => {
  const m = prices.models["claude-sonnet-5-5"];
  near(A.callCost(m, 1e6, 1e6, 0, 0), 12);
});
test("callCost cache read and write", () => {
  const m = prices.models["claude-sonnet-5-5"];
  near(A.callCost(m, 0, 0, 1e6, 0), 0.1);
  near(A.callCost(m, 0, 0, 0, 1e6), 2.5);
});
test("parseRow accepts a valid row", () => {
  assert.strictEqual(A.parseRow(row()).error, null);
});
test("parseRow defaults optional fields", () => {
  const r = row(); delete r.cache_read_tokens; delete r.latency_ms;
  const res = A.parseRow(r);
  assert.strictEqual(res.row.cache_read_tokens, 0);
  assert.strictEqual(res.row.latency_ms, 0);
});
test("parseRow rejects bad values", () => {
  assert.ok(A.parseRow(row({ input_tokens: -1 })).error);
  assert.ok(A.parseRow(row({ input_tokens: 1.5 })).error);
  assert.ok(A.parseRow(row({ input_tokens: "1" })).error);
  assert.ok(A.parseRow(row({ success: 1 })).error);
  assert.ok(A.parseRow(row({ timestamp: "x" })).error);
  assert.ok(A.parseRow(row({ workflow: "" })).error);
  assert.ok(A.parseRow([]).error);
  assert.ok(A.parseRow(null).error);
});
test("parseJsonl counts skipped lines", () => {
  const p = A.parseJsonl(JSON.stringify(row()) + "\nnope\n\n{}\n");
  assert.strictEqual(p.rows.length, 1);
  assert.strictEqual(p.skipped, 2);
  assert.strictEqual(p.examples[0], "line 2: invalid JSON");
});
test("single row total cost", () => {
  const s = A.analyze([row()], prices);
  near(s.totals.cost, (1000 * 2 + 100 * 10) / 1e6);
});
test("unpriced model costs zero and is reported", () => {
  const s = A.analyze([row({ model: "mystery" })], prices);
  assert.strictEqual(s.totals.cost, 0);
  assert.deepStrictEqual(s.meta.unpriced_models, ["mystery"]);
});
test("model named like an object property is handled", () => {
  const s = A.analyze([row({ model: "constructor", workflow: "__proto__" })], prices);
  assert.strictEqual(s.totals.cost, 0);
  assert.strictEqual(s.by_workflow[0].workflow, "__proto__");
});
test("task success if any call succeeds", () => {
  const s = A.analyze([row({ success: false }), row({ timestamp: "2026-11-01T10:01:00Z" })], prices);
  assert.strictEqual(s.totals.successful_tasks, 1);
  assert.strictEqual(s.totals.tasks, 1);
});
test("cost per successful task includes failed spend", () => {
  const s = A.analyze([row({ task_id: "a" }), row({ task_id: "b", success: false })], prices);
  near(s.totals.cost_per_successful_task, s.totals.cost);
});
test("cost per successful task is null with no successes", () => {
  const s = A.analyze([row({ success: false })], prices);
  assert.strictEqual(s.totals.cost_per_successful_task, null);
});
test("cache hit rate", () => {
  const s = A.analyze([row({ input_tokens: 100, cache_read_tokens: 300, cache_write_tokens: 100 })], prices);
  near(s.totals.cache_hit_rate, 0.6);
});
test("model switch what-if", () => {
  const s = A.analyze([row({ model: "claude-opus-5-5", input_tokens: 1e6, output_tokens: 0 })], prices);
  const alt = s.what_if.model_switch[0].alternatives.find((a) => a.model === "claude-sonnet-5-5");
  near(alt.savings, 2);
});
test("placeholder model never suggested", () => {
  const s = A.analyze([row()], prices);
  assert.ok(!s.what_if.model_switch[0].alternatives.some((a) => a.model.startsWith("other-provider")));
});
test("caching what-if formula", () => {
  const s = A.analyze([row({ input_tokens: 1e6, output_tokens: 0 })], prices);
  near(s.what_if.prompt_caching.total_savings, 0.6 * 2 * 0.83);
});
test("caching what-if skips cached calls and small prefixes", () => {
  const s = A.analyze([row({ input_tokens: 1e6, cache_read_tokens: 1 }), row({ input_tokens: 1000, task_id: "b" })], prices);
  assert.strictEqual(s.what_if.prompt_caching.total_savings, 0);
});
test("batch savings for chosen workflows", () => {
  const s = A.analyze([row({ workflow: "a" }), row({ workflow: "b", task_id: "t2" })], prices);
  near(A.batchSavings(s, ["a"]), s.by_workflow.find((w) => w.workflow === "a").cost * 0.5);
  assert.strictEqual(A.batchSavings(s, []), 0);
  near(A.batchSavings(s, ["a", "b"]), s.what_if.batch.total_savings_if_all);
});
test("validateSummary rejects other shapes", () => {
  assert.throws(() => A.validateSummary({}));
  assert.throws(() => A.validateSummary(null));
  assert.throws(() => A.validateSummary({ schema_version: 9 }));
});
test("summaryFromText accepts a summary.json", () => {
  const s = A.summaryFromText(JSON.stringify(pySummary), null);
  assert.strictEqual(s.totals.calls, pySummary.totals.calls);
});
test("summaryFromText accepts JSONL", () => {
  const s = A.summaryFromText(JSON.stringify(row()) + "\n", prices);
  assert.strictEqual(s.meta.rows, 1);
});
test("summaryFromText rejects garbage", () => {
  assert.throws(() => A.summaryFromText("hello", prices));
});
test("validatePrices rejects bad prices", () => {
  assert.throws(() => A.validatePrices({}));
  assert.throws(() => A.validatePrices({ models: { x: { input: -1, output: 1, cache_write_multiplier: 1, cache_read_multiplier: 1 } } }));
});

test("dated model id is priced like the base id", () => {
  const a = A.analyze([row({ model: "claude-sonnet-5-5-20261201" })], prices);
  const b = A.analyze([row()], prices);
  assert.strictEqual(a.totals.cost, b.totals.cost);
  assert.ok(a.totals.cost > 0);
  assert.deepStrictEqual(a.meta.unpriced_models, []);
});
test("dated id of unknown model stays unpriced under its raw name", () => {
  const s = A.analyze([row({ model: "zzz-20261201" })], prices);
  assert.deepStrictEqual(s.meta.unpriced_models, ["zzz-20261201"]);
});
test("normalizeModel strips only an 8 digit suffix", () => {
  assert.strictEqual(A.normalizeModel("claude-haiku-4-5-20251001"), "claude-haiku-4-5");
  assert.strictEqual(A.normalizeModel("claude-opus-5-6"), "claude-opus-5-6");
  assert.strictEqual(A.normalizeModel("m-2026"), "m-2026");
});
test("unpriced calls are counted", () => {
  const s = A.analyze([row({ model: "a" }), row({ model: "a", task_id: "2" }), row({ model: "b", task_id: "3" }), row({ task_id: "4" })], prices);
  assert.strictEqual(s.meta.unpriced_calls, 3);
  assert.deepStrictEqual(s.meta.unpriced_models, ["a", "b"]);
  assert.strictEqual(A.unpricedCalls(s), 3);
});
test("unpricedCalls falls back to by_model for older summaries", () => {
  const s = A.analyze([row({ model: "a" }), row({ model: "a", task_id: "2" })], prices);
  delete s.meta.unpriced_calls;
  assert.strictEqual(A.unpricedCalls(s), 2);
});
test("unpriced model named __proto__ or constructor is counted and listed", () => {
  const s = A.analyze([row({ model: "__proto__" }), row({ model: "constructor", task_id: "2" })], prices);
  assert.deepStrictEqual(s.meta.unpriced_models, ["__proto__", "constructor"]);
  assert.strictEqual(s.meta.unpriced_calls, 2);
});
test("newer models are priced", () => {
  ["claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2", "claude-opus-4-6"].forEach((m) => {
    const s = A.analyze([row({ model: m })], prices);
    assert.deepStrictEqual(s.meta.unpriced_models, [], m);
    assert.ok(s.totals.cost > 0, m);
  });
});
test("rows over 100M tokens are flagged, not skipped", () => {
  const s = A.analyze([row({ input_tokens: 100000001 }), row({ task_id: "2", output_tokens: 100000000 })], prices);
  assert.strictEqual(s.meta.large_token_rows, 1);
  assert.strictEqual(s.meta.rows, 2);
});
test("impossible calendar dates are rejected", () => {
  ["2026-02-30T10:00:00Z", "2026-13-01T00:00:00Z", "2026-00-10", "2025-02-29", "2026-04-31", "0000-01-01"].forEach((ts) => {
    assert.strictEqual(A.parseRow(row({ timestamp: ts })).error, "bad timestamp", ts);
  });
});
test("real calendar dates are accepted", () => {
  ["2024-02-29T00:00:00Z", "2026-12-31", "2026-11-01T10:00:00Z"].forEach((ts) => {
    assert.strictEqual(A.parseRow(row({ timestamp: ts })).error, null, ts);
  });
});
test("BOM at the start of the text is tolerated", () => {
  const s = A.analyzeText("\uFEFF" + JSON.stringify(row()) + "\n", prices);
  assert.strictEqual(s.meta.rows, 1);
  assert.strictEqual(s.meta.skipped_rows, 0);
});
test("validateSummary names the missing field", () => {
  const good = JSON.parse(JSON.stringify(pySummary));
  delete good.totals.cost;
  assert.throws(() => A.validateSummary(good), /missing totals\.cost/);
  const g2 = JSON.parse(JSON.stringify(pySummary));
  delete g2.meta.unpriced_models;
  assert.throws(() => A.validateSummary(g2), /missing meta\.unpriced_models/);
  const g3 = JSON.parse(JSON.stringify(pySummary));
  delete g3.totals.tokens.cache_read;
  assert.throws(() => A.validateSummary(g3), /totals\.tokens\.cache_read/);
  const g4 = JSON.parse(JSON.stringify(pySummary));
  g4.meta = null;
  assert.throws(() => A.validateSummary(g4), /summary\.meta must be an object/);
});
test("validateSummary accepts the committed sample", () => {
  assert.doesNotThrow(() => A.validateSummary(pySummary));
});

test("PARITY: JS totals equal Python totals on the sample", () => {
  const s = A.analyzeText(sampleText, prices);
  near(s.totals.cost, pySummary.totals.cost, 1e-5);
  assert.strictEqual(s.totals.calls, pySummary.totals.calls);
  assert.strictEqual(s.totals.tasks, pySummary.totals.tasks);
  assert.strictEqual(s.totals.successful_tasks, pySummary.totals.successful_tasks);
  assert.deepStrictEqual(s.totals.tokens, pySummary.totals.tokens);
  near(s.totals.cache_hit_rate, pySummary.totals.cache_hit_rate);
  near(s.totals.cost_per_successful_task, pySummary.totals.cost_per_successful_task);
});
test("PARITY: per-workflow, agent, model and day costs match", () => {
  const s = A.analyzeText(sampleText, prices);
  for (const [k, key] of [["by_workflow", "workflow"], ["by_agent", "agent"], ["by_model", "model"], ["by_day", "date"]]) {
    assert.strictEqual(s[k].length, pySummary[k].length);
    s[k].forEach((e, i) => {
      assert.strictEqual(e[key], pySummary[k][i][key]);
      near(e.cost, pySummary[k][i].cost, 1e-5);
    });
  }
});
test("PARITY: what-ifs and top runs match", () => {
  const s = A.analyzeText(sampleText, prices);
  near(s.what_if.prompt_caching.total_savings, pySummary.what_if.prompt_caching.total_savings, 1e-5);
  near(s.what_if.batch.total_savings_if_all, pySummary.what_if.batch.total_savings_if_all, 1e-5);
  s.what_if.model_switch.forEach((m, i) => {
    assert.strictEqual(m.workflow, pySummary.what_if.model_switch[i].workflow);
    m.alternatives.forEach((a, j) => {
      assert.strictEqual(a.model, pySummary.what_if.model_switch[i].alternatives[j].model);
      near(a.savings, pySummary.what_if.model_switch[i].alternatives[j].savings, 1e-5);
    });
  });
  assert.deepStrictEqual(s.top_runs.map((r) => r.task_id), pySummary.top_runs.map((r) => r.task_id));
});
