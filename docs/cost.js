/* Cost math for agentcost. Pure functions, no DOM, no network.
 * Mirrors agentcost/analyze.py: totals must match to 1e-6 (see tests).
 * Loaded by the dashboard as window.AgentCost and by node --test via require(). */
(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) { module.exports = api; }
  else { root.AgentCost = api; }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var SCHEMA_VERSION = 1;
  var REQUIRED = ["timestamp", "workflow", "agent", "model", "input_tokens",
    "output_tokens", "success", "task_id"];
  var STR_FIELDS = ["workflow", "agent", "model", "task_id"];
  var INT_FIELDS = ["input_tokens", "output_tokens", "cache_read_tokens",
    "cache_write_tokens", "latency_ms"];
  var OPTIONAL_INT = ["cache_read_tokens", "cache_write_tokens", "latency_ms"];
  var TS_RE = /^([0-9]{4})-([0-9]{2})-([0-9]{2})/;
  var DATED_ID_RE = /-[0-9]{8}$/;
  var TOKEN_FIELDS = ["input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"];
  var LARGE_TOKENS = 100000000;
  var TOP_RUNS = 10;
  var MAX_SKIP_EXAMPLES = 5;
  var DEFAULTS = { prefixShare: 0.6, cacheHit: 0.9, minPrefix: 1024 };

  function isNum(v) { return typeof v === "number" && isFinite(v); }
  function isWhole(v) { return isNum(v) && v >= 0 && Math.floor(v) === v; }

  /* True if the first 10 characters are a real calendar date. */
  function validDatePrefix(ts) {
    var m = TS_RE.exec(ts);
    if (!m) { return false; }
    if (m[1] === "0000") { return false; }
    var y = parseInt(m[1], 10), mo = parseInt(m[2], 10), d = parseInt(m[3], 10);
    var dt = new Date(Date.UTC(2000, mo - 1, d));
    dt.setUTCFullYear(y);
    return dt.getUTCFullYear() === y && dt.getUTCMonth() === mo - 1 && dt.getUTCDate() === d;
  }

  /* Strip a trailing -YYYYMMDD (response.model may be a dated snapshot ID). */
  function normalizeModel(name) { return String(name).replace(DATED_ID_RE, ""); }

  function findModel(models, name) {
    var has = Object.prototype.hasOwnProperty;
    if (has.call(models, name)) { return models[name]; }
    var n = normalizeModel(name);
    return has.call(models, n) ? models[n] : null;
  }

  function parseRow(obj) {
    if (obj === null || typeof obj !== "object" || Array.isArray(obj)) {
      return { row: null, error: "not a JSON object" };
    }
    var i, f;
    for (i = 0; i < REQUIRED.length; i++) {
      if (!Object.prototype.hasOwnProperty.call(obj, REQUIRED[i])) {
        return { row: null, error: "missing field " + REQUIRED[i] };
      }
    }
    if (typeof obj.timestamp !== "string" || !validDatePrefix(obj.timestamp)) {
      return { row: null, error: "bad timestamp" };
    }
    for (i = 0; i < STR_FIELDS.length; i++) {
      f = STR_FIELDS[i];
      if (typeof obj[f] !== "string" || obj[f] === "") { return { row: null, error: "bad " + f }; }
    }
    if (typeof obj.success !== "boolean") {
      return { row: null, error: "success must be true or false" };
    }
    var row = { timestamp: obj.timestamp, workflow: obj.workflow, agent: obj.agent,
      model: obj.model, task_id: obj.task_id, success: obj.success };
    for (i = 0; i < INT_FIELDS.length; i++) {
      f = INT_FIELDS[i];
      if (Object.prototype.hasOwnProperty.call(obj, f)) {
        if (!isWhole(obj[f])) { return { row: null, error: "bad " + f }; }
        row[f] = obj[f];
      } else if (OPTIONAL_INT.indexOf(f) >= 0) {
        row[f] = 0;
      } else {
        return { row: null, error: "missing field " + f };
      }
    }
    return { row: row, error: null };
  }

  function parseJsonl(text) {
    var lines = String(text).split("\n");
    var rows = [], skipped = 0, examples = [];
    for (var n = 0; n < lines.length; n++) {
      var line = lines[n].trim();
      if (line === "") { continue; }
      var res;
      try { res = parseRow(JSON.parse(line)); }
      catch (e) { res = { row: null, error: "invalid JSON" }; }
      if (res.row === null) {
        skipped++;
        if (examples.length < MAX_SKIP_EXAMPLES) { examples.push("line " + (n + 1) + ": " + res.error); }
      } else { rows.push(res.row); }
    }
    return { rows: rows, skipped: skipped, examples: examples };
  }

  function callCost(m, inputTokens, outputTokens, cacheRead, cacheWrite) {
    var inp = m.input;
    return (inputTokens * inp +
      outputTokens * m.output +
      cacheWrite * inp * m.cache_write_multiplier +
      cacheRead * inp * m.cache_read_multiplier) / 1e6;
  }

  function batchDiscount(prices) {
    return typeof prices.batch_discount === "number" ? prices.batch_discount : 0.5;
  }

  function pricedModels(prices) {
    return Object.keys(prices.models).filter(function (k) {
      return !prices.models[k].placeholder;
    }).sort();
  }

  function validatePrices(doc) {
    if (!doc || typeof doc !== "object" || !doc.models || typeof doc.models !== "object") {
      throw new Error("prices must have a models object");
    }
    var names = Object.keys(doc.models);
    if (!names.length) { throw new Error("prices.models is empty"); }
    names.forEach(function (n) {
      ["input", "output", "cache_write_multiplier", "cache_read_multiplier"].forEach(function (f) {
        var v = doc.models[n][f];
        if (!isNum(v) || v < 0) { throw new Error("model " + n + " field " + f + " must be a number >= 0"); }
      });
    });
    return doc;
  }

  function zeroTokens() { return { input: 0, output: 0, cache_read: 0, cache_write: 0 }; }
  function bucket() { return { cost: 0, calls: 0, tokens: zeroTokens() }; }
  function addTo(b, row, cost) {
    b.cost += cost; b.calls += 1;
    b.tokens.input += row.input_tokens;
    b.tokens.output += row.output_tokens;
    b.tokens.cache_read += row.cache_read_tokens;
    b.tokens.cache_write += row.cache_write_tokens;
  }
  function hitRate(t) {
    var total = t.input + t.cache_read + t.cache_write;
    return total ? t.cache_read / total : 0;
  }
  function perSuccess(cost, n) { return n ? cost / n : null; }
  function cmpStr(a, b) { return a < b ? -1 : (a > b ? 1 : 0); }

  function sortedBuckets(map, key) {
    var items = [];
    map.forEach(function (b, name) {
      var e = {}; e[key] = name;
      e.cost = b.cost; e.calls = b.calls; e.tokens = b.tokens;
      e.cache_hit_rate = hitRate(b.tokens);
      items.push(e);
    });
    items.sort(function (x, y) { return (y.cost - x.cost) || cmpStr(x[key], y[key]); });
    return items;
  }

  function getBucket(map, k) {
    var b = map.get(k);
    if (!b) { b = bucket(); map.set(k, b); }
    return b;
  }

  function analyze(rows, prices, opts) {
    opts = opts || {};
    var prefixShare = opts.prefixShare !== undefined ? opts.prefixShare : DEFAULTS.prefixShare;
    var cacheHit = opts.cacheHit !== undefined ? opts.cacheHit : DEFAULTS.cacheHit;
    var minPrefix = opts.minPrefix !== undefined ? opts.minPrefix : DEFAULTS.minPrefix;
    var models = prices.models;
    var disc = batchDiscount(prices);
    var days = new Map(), wfs = new Map(), agents = new Map(), mods = new Map();
    var total = bucket(), tasks = new Map(), unpriced = Object.create(null), wasted = 0;
    var unpricedCalls = 0, largeRows = 0;
    var cacheSave = new Map(), firstTs = null, lastTs = null;

    rows.forEach(function (row) {
      var m = findModel(models, row.model);
      var cost = 0;
      if (TOKEN_FIELDS.some(function (f) { return row[f] > LARGE_TOKENS; })) { largeRows += 1; }
      if (m === null) { unpriced[row.model] = true; unpricedCalls += 1; }
      else { cost = callCost(m, row.input_tokens, row.output_tokens, row.cache_read_tokens, row.cache_write_tokens); }
      addTo(getBucket(days, row.timestamp.slice(0, 10)), row, cost);
      addTo(getBucket(wfs, row.workflow), row, cost);
      addTo(getBucket(agents, row.agent), row, cost);
      addTo(getBucket(mods, row.model), row, cost);
      addTo(total, row, cost);
      if (!row.success) { wasted += cost; }
      var ts = row.timestamp;
      if (firstTs === null || ts < firstTs) { firstTs = ts; }
      if (lastTs === null || ts > lastTs) { lastTs = ts; }
      var t = tasks.get(row.task_id);
      if (!t) {
        t = { task_id: row.task_id, workflow: row.workflow, cost: 0, calls: 0,
          success: false, first_timestamp: ts };
        tasks.set(row.task_id, t);
      }
      t.cost += cost; t.calls += 1;
      if (row.success) { t.success = true; }
      if (ts < t.first_timestamp) { t.first_timestamp = ts; }
      if (m !== null && row.cache_read_tokens === 0 && row.cache_write_tokens === 0) {
        var prefix = row.input_tokens * prefixShare;
        if (prefix >= minPrefix) {
          var keep = cacheHit * m.cache_read_multiplier + (1 - cacheHit) * m.cache_write_multiplier;
          var saved = prefix * m.input * (1 - keep) / 1e6;
          var s = cacheSave.get(row.workflow);
          if (!s) { s = { savings: 0, calls: 0 }; cacheSave.set(row.workflow, s); }
          s.savings += saved; s.calls += 1;
        }
      }
    });

    var wfTasks = new Map(), okTasks = 0, failedTaskCost = 0;
    tasks.forEach(function (t) {
      var e = wfTasks.get(t.workflow);
      if (!e) { e = { tasks: 0, ok: 0 }; wfTasks.set(t.workflow, e); }
      e.tasks += 1;
      if (t.success) { e.ok += 1; okTasks += 1; } else { failedTaskCost += t.cost; }
    });

    var byWorkflow = sortedBuckets(wfs, "workflow");
    byWorkflow.forEach(function (e) {
      var wt = wfTasks.get(e.workflow) || { tasks: 0, ok: 0 };
      e.tasks = wt.tasks; e.successful_tasks = wt.ok;
      e.cost_per_successful_task = perSuccess(e.cost, wt.ok);
    });

    var byDay = [];
    Array.from(days.keys()).sort().forEach(function (k) {
      var b = days.get(k);
      byDay.push({ date: k, cost: b.cost, calls: b.calls, tokens: b.tokens });
    });

    var top = Array.from(tasks.values()).sort(function (a, b) {
      return (b.cost - a.cost) || cmpStr(a.task_id, b.task_id);
    }).slice(0, TOP_RUNS);

    var targets = pricedModels(prices);
    var modelSwitch = byWorkflow.map(function (e) {
      var tk = e.tokens;
      var alts = targets.map(function (name) {
        var c = callCost(models[name], tk.input, tk.output, tk.cache_read, tk.cache_write);
        return { model: name, cost: c, savings: e.cost - c };
      });
      alts.sort(function (a, b) { return (b.savings - a.savings) || cmpStr(a.model, b.model); });
      return { workflow: e.workflow, current_cost: e.cost, alternatives: alts };
    });

    var cachingTotal = 0;
    var caching = byWorkflow.map(function (e) {
      var s = cacheSave.get(e.workflow) || { savings: 0, calls: 0 };
      cachingTotal += s.savings;
      return { workflow: e.workflow, eligible_calls: s.calls, savings: s.savings };
    });
    var batchTotal = 0;
    var batch = byWorkflow.map(function (e) {
      var sv = e.cost * disc;
      batchTotal += sv;
      return { workflow: e.workflow, cost: e.cost, savings: sv };
    });

    return {
      schema_version: SCHEMA_VERSION,
      totals: {
        cost: total.cost, calls: total.calls, tokens: total.tokens,
        cache_hit_rate: hitRate(total.tokens),
        tasks: tasks.size, successful_tasks: okTasks,
        failed_tasks: tasks.size - okTasks,
        cost_per_successful_task: perSuccess(total.cost, okTasks),
        wasted_cost_failed_calls: wasted,
        cost_of_failed_tasks: failedTaskCost
      },
      by_day: byDay,
      by_workflow: byWorkflow,
      by_agent: sortedBuckets(agents, "agent"),
      by_model: sortedBuckets(mods, "model"),
      top_runs: top,
      what_if: {
        model_switch: modelSwitch,
        prompt_caching: {
          assumptions: { prefix_share: prefixShare, cache_hit_rate: cacheHit, min_prefix_tokens: minPrefix },
          by_workflow: caching, total_savings: cachingTotal
        },
        batch: { discount: disc, by_workflow: batch, total_savings_if_all: batchTotal }
      },
      prices: prices,
      meta: {
        rows: rows.length, skipped_rows: 0, skipped_examples: [],
        unpriced_models: Object.keys(unpriced).sort(),
        unpriced_calls: unpricedCalls, large_token_rows: largeRows,
        first_timestamp: firstTs, last_timestamp: lastTs, days_with_usage: days.size
      }
    };
  }

  function analyzeText(text, prices, opts) {
    var parsed = parseJsonl(text);
    var s = analyze(parsed.rows, prices, opts);
    s.meta.skipped_rows = parsed.skipped;
    s.meta.skipped_examples = parsed.examples;
    return s;
  }

  /* Check a loaded summary.json has the parts the dashboard draws. */
  function validateSummary(s) {
    if (!s || typeof s !== "object") { throw new Error("summary is not an object"); }
    if (s.schema_version !== SCHEMA_VERSION) { throw new Error("unsupported summary schema_version"); }
    ["totals", "by_day", "by_workflow", "by_agent", "by_model", "top_runs", "what_if", "prices", "meta"]
      .forEach(function (k) { if (!(k in s)) { throw new Error("summary is missing " + k); } });
    ["by_day", "by_workflow", "by_agent", "by_model", "top_runs"].forEach(function (k) {
      if (!Array.isArray(s[k])) { throw new Error("summary." + k + " must be a list"); }
    });
    var need = [
      ["totals", ["cost", "calls", "tasks", "successful_tasks", "tokens", "cache_hit_rate",
        "cost_per_successful_task", "wasted_cost_failed_calls"]],
      ["meta", ["rows", "skipped_rows", "unpriced_models", "first_timestamp", "last_timestamp"]],
      ["what_if", ["model_switch", "prompt_caching", "batch"]],
      ["prices", ["as_of", "source", "models"]]
    ];
    need.forEach(function (pair) {
      var obj = s[pair[0]];
      if (obj === null || typeof obj !== "object") { throw new Error("summary." + pair[0] + " must be an object"); }
      pair[1].forEach(function (f) {
        if (!(f in obj)) { throw new Error("summary is missing " + pair[0] + "." + f); }
      });
    });
    ["tokens"].forEach(function (k) {
      ["input", "output", "cache_read", "cache_write"].forEach(function (f) {
        if (!isNum(s.totals[k][f])) { throw new Error("summary is missing totals.tokens." + f); }
      });
    });
    if (!Array.isArray(s.meta.unpriced_models)) { throw new Error("summary.meta.unpriced_models must be a list"); }
    return s;
  }

  /* Number of calls priced at $0 because the model is not in prices. */
  function unpricedCalls(summary) {
    var meta = summary.meta;
    if (isNum(meta.unpriced_calls)) { return meta.unpriced_calls; }
    var names = meta.unpriced_models || [];
    return summary.by_model.reduce(function (a, m) { return a + (names.indexOf(m.model) >= 0 ? m.calls : 0); }, 0);
  }

  /* Batch what-if for a chosen set of workflow names. */
  function batchSavings(summary, selected) {
    var sum = 0;
    summary.what_if.batch.by_workflow.forEach(function (w) {
      if (selected.indexOf(w.workflow) >= 0) { sum += w.savings; }
    });
    return sum;
  }

  /* Detect input: summary.json object or JSONL text. Returns a summary. */
  function summaryFromText(text, prices) {
    var t = String(text).trim();
    if (t.charAt(0) === "{") {
      var obj = null;
      try { obj = JSON.parse(t); } catch (e) { obj = null; }
      if (obj && obj.schema_version !== undefined && obj.totals) { return validateSummary(obj); }
    }
    var s = analyzeText(text, validatePrices(prices));
    if (s.meta.rows === 0) { throw new Error("no valid usage rows found"); }
    return s;
  }

  return {
    SCHEMA_VERSION: SCHEMA_VERSION, DEFAULTS: DEFAULTS,
    parseRow: parseRow, parseJsonl: parseJsonl, callCost: callCost,
    validatePrices: validatePrices, pricedModels: pricedModels,
    analyze: analyze, analyzeText: analyzeText, validateSummary: validateSummary,
    batchSavings: batchSavings, unpricedCalls: unpricedCalls,
    normalizeModel: normalizeModel, validDatePrefix: validDatePrefix, summaryFromText: summaryFromText, hitRate: hitRate
  };
});
