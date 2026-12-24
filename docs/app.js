/* Dashboard UI. Uses textContent and setAttribute only; no network except
 * same-origin fetches of the sample files. Charts are inline SVG. */
(function () {
  "use strict";
  var AC = window.AgentCost;
  var NS = "http://www.w3.org/2000/svg";
  var MAX_BYTES = 30 * 1024 * 1024;
  var pricesCache = null;
  var summary = null;

  function $(id) { return document.getElementById(id); }
  function clear(node) { while (node.firstChild) { node.removeChild(node.firstChild); } }

  function el(tag, attrs, text) {
    var n = document.createElement(tag);
    if (attrs) { Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); }); }
    if (text !== undefined && text !== null) { n.textContent = text; }
    return n;
  }
  function sv(tag, attrs, text) {
    var n = document.createElementNS(NS, tag);
    if (attrs) { Object.keys(attrs).forEach(function (k) { n.setAttribute(k, String(attrs[k])); }); }
    if (text !== undefined && text !== null) { n.textContent = text; }
    return n;
  }

  function usd(x) {
    if (x === null || x === undefined) { return "n/a"; }
    var d = (Math.abs(x) >= 0.01 || x === 0) ? 2 : 4;
    return "$" + x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  /* Cost-per-task figures are small: use 4 decimals when under $1. */
  function usdTask(x) {
    if (x === null || x === undefined) { return "n/a"; }
    return Math.abs(x) < 1 ? "$" + x.toLocaleString("en-US", { minimumFractionDigits: 4, maximumFractionDigits: 4 }) : usd(x);
  }
  function plural(n, word) { return num(n) + " " + word + (n === 1 ? "" : "s"); }
  var MAX_LABEL = 26;
  function shorten(text) {
    var t = String(text);
    return t.length > MAX_LABEL ? t.slice(0, MAX_LABEL - 1) + "\u2026" : t;
  }
  function pct(x) { return (x * 100).toFixed(1) + "%"; }
  function num(n) { return n.toLocaleString("en-US"); }
  /* A failed load must not leave the previous results on screen. */
  function failLoad(msg) {
    var hadResults = summary !== null;
    summary = null;
    $("dash").hidden = true;
    setStatus(msg + (hadResults ? " The previous results were cleared." : ""), true);
  }
  function setStatus(msg, isError) {
    var s = $("status");
    s.textContent = msg;
    s.className = isError ? "status error" : "status";
  }

  /* ---------- tables ---------- */
  function table(headers, rows, numericCols) {
    var t = el("table");
    var thead = el("thead"), hr = el("tr");
    headers.forEach(function (h, i) {
      hr.appendChild(el("th", { scope: "col", "class": numericCols.indexOf(i) >= 0 ? "n" : "" }, h));
    });
    thead.appendChild(hr); t.appendChild(thead);
    var tb = el("tbody");
    rows.forEach(function (r) {
      var tr = el("tr");
      r.forEach(function (c, i) {
        tr.appendChild(el("td", { "class": numericCols.indexOf(i) >= 0 ? "n" : "" }, c));
      });
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    return t;
  }
  function tableView(host, headers, rows, numericCols) {
    var d = el("details");
    d.appendChild(el("summary", null, "Table view"));
    var w = el("div", { "class": "tablewrap" });
    w.appendChild(table(headers, rows, numericCols));
    d.appendChild(w);
    host.appendChild(d);
  }

  /* ---------- charts ---------- */
  function svgRoot(w, h, label, desc) {
    var s = sv("svg", { "class": "chart", viewBox: "0 0 " + w + " " + h, role: "img",
      "aria-label": label });
    s.appendChild(sv("title", null, label));
    s.appendChild(sv("desc", null, desc));
    return s;
  }
  function niceMax(v) {
    if (v <= 0) { return 1; }
    var p = Math.pow(10, Math.floor(Math.log(v) / Math.LN10));
    var f = v / p;
    var n = f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10;
    return n * p;
  }

  function columnChart(host, days) {
    var W = 720, H = 260, L = 56, R = 8, T = 12, B = 32;
    var pw = W - L - R, ph = H - T - B;
    var max = niceMax(Math.max.apply(null, days.map(function (d) { return d.cost; }).concat([0])));
    var svg = svgRoot(W, H, "Cost per day",
      "Column chart of cost in US dollars for each of " + days.length + " days. Values are in the table view.");
    [0, 0.5, 1].forEach(function (f) {
      var y = T + ph - f * ph;
      svg.appendChild(sv("line", { x1: L, x2: W - R, y1: y, y2: y, "class": f === 0 ? "axis" : "grid" }));
      svg.appendChild(sv("text", { x: L - 6, y: y + 4, "text-anchor": "end", "class": "t" }, usd(max * f)));
    });
    var slot = pw / Math.max(days.length, 1);
    var bw = Math.max(2, slot * 0.7);
    var every = Math.max(1, Math.ceil(days.length / 8));
    days.forEach(function (d, i) {
      var h = (d.cost / max) * ph;
      var x = L + i * slot + (slot - bw) / 2;
      var r = sv("rect", { x: x, y: T + ph - h, width: bw, height: Math.max(h, 0), rx: 2, "class": "s1" });
      r.appendChild(sv("title", null, d.date + ": " + usd(d.cost) + ", " + num(d.calls) + " calls"));
      svg.appendChild(r);
      if (i % every === 0) {
        svg.appendChild(sv("text", { x: x + bw / 2, y: H - 10, "text-anchor": "middle", "class": "t" },
          d.date.slice(5)));
      }
    });
    host.appendChild(svg);
    tableView(host, ["Date", "Cost", "Calls"],
      days.map(function (d) { return [d.date, usd(d.cost), num(d.calls)]; }), [1, 2]);
  }

  function barChart(host, items, key, label, extraCols, extraFn) {
    var W = 720, rowH = 30, T = 6, LBL = 200, VAL = 150;
    var H = T + items.length * rowH + 6;
    var barMax = W - LBL - VAL;
    var max = Math.max.apply(null, items.map(function (d) { return d.cost; }).concat([0])) || 1;
    var total = items.reduce(function (a, d) { return a + d.cost; }, 0);
    var svg = svgRoot(W, H, label, "Horizontal bar chart, one bar per item, value written at the end of each bar.");
    svg.appendChild(sv("line", { x1: LBL, x2: LBL, y1: T, y2: H - 6, "class": "axis" }));
    items.forEach(function (d, i) {
      var y = T + i * rowH;
      var w = (d.cost / max) * barMax;
      var lbl = sv("text", { x: LBL - 8, y: y + 19, "text-anchor": "end", "class": "tv" }, shorten(d[key]));
      lbl.appendChild(sv("title", null, d[key]));
      svg.appendChild(lbl);
      var r = sv("rect", { x: LBL, y: y + 4, width: Math.max(w, 1), height: rowH - 10, rx: 3, "class": "s1" });
      r.appendChild(sv("title", null, d[key] + ": " + usd(d.cost)));
      svg.appendChild(r);
      var share = total ? " (" + pct(d.cost / total) + ")" : "";
      svg.appendChild(sv("text", { x: LBL + w + 8, y: y + 19, "class": "tv" }, usd(d.cost) + share));
    });
    host.appendChild(svg);
    tableView(host, [key.charAt(0).toUpperCase() + key.slice(1), "Cost", "Share", "Calls"].concat(extraCols),
      items.map(function (d) {
        return [d[key], usd(d.cost), total ? pct(d.cost / total) : "0.0%", num(d.calls)].concat(extraFn(d));
      }), [1, 2, 3].concat(extraCols.map(function (_, i) { return 4 + i; })));
  }

  function tokenChart(host, tk) {
    var parts = [
      { name: "Input (uncached)", v: tk.input, cls: "s1", sw: "sw1" },
      { name: "Output", v: tk.output, cls: "s2", sw: "sw2" },
      { name: "Cache read", v: tk.cache_read, cls: "s3", sw: "sw3" },
      { name: "Cache write", v: tk.cache_write, cls: "s4", sw: "sw4" }
    ];
    var total = parts.reduce(function (a, p) { return a + p.v; }, 0);
    var W = 720, H = 56, gap = 2, avail = W - gap * 3;
    var svg = svgRoot(W, H, "Token split",
      "One segmented bar showing the share of input, output, cache read and cache write tokens. Exact counts are listed below the bar.");
    var x = 0;
    parts.forEach(function (p) {
      var w = total ? (p.v / total) * avail : 0;
      if (w > 0) {
        var r = sv("rect", { x: x, y: 8, width: w, height: 40, rx: 3, "class": p.cls });
        r.appendChild(sv("title", null, p.name + ": " + num(p.v) + " tokens (" + pct(p.v / total) + ")"));
        svg.appendChild(r);
      }
      x += w + gap;
    });
    host.appendChild(svg);
    var ul = el("ul", { "class": "legend" });
    parts.forEach(function (p) {
      var li = el("li");
      li.appendChild(el("span", { "class": "swatch " + p.sw, "aria-hidden": "true" }));
      li.appendChild(el("span", null, p.name + ": " + num(p.v) + (total ? " (" + pct(p.v / total) + ")" : "")));
      ul.appendChild(li);
    });
    host.appendChild(ul);
  }

  /* ---------- KPI tiles ---------- */
  function kpi(label, value, caption, warning) {
    var d = el("div", { "class": "kpi" });
    d.appendChild(el("div", { "class": "label" }, label));
    d.appendChild(el("div", { "class": "value", title: value }, value));
    d.appendChild(el("div", { "class": "caption" }, caption));
    if (warning) { d.appendChild(el("div", { "class": "kpi-warning", role: "alert" }, warning)); }
    return d;
  }

  function renderKpis(s) {
    var t = s.totals, host = $("kpis");
    clear(host);
    var top = s.by_workflow[0];
    var names = s.meta.unpriced_models || [];
    var warning = names.length
      ? "Warning: " + plural(AC.unpricedCalls(s), "call") + " on " + plural(names.length, "unpriced model") +
        " counted at $0, so this total is too low (" + names.join(", ") + ")."
      : "";
    host.appendChild(kpi("Total cost", usd(t.cost), plural(t.calls, "API call") + ", " + plural(t.tasks, "task"), warning));
    host.appendChild(kpi("Cost per successful task", usdTask(t.cost_per_successful_task),
      num(t.successful_tasks) + " of " + num(t.tasks) + " tasks succeeded"));
    host.appendChild(kpi("Cache hit rate", pct(t.cache_hit_rate), "cache read tokens / all input tokens"));
    host.appendChild(kpi("Spent on failed calls", usd(t.wasted_cost_failed_calls),
      pct(t.cost ? t.wasted_cost_failed_calls / t.cost : 0) + " of total; includes retries"));
    host.appendChild(kpi("Top workflow", top ? top.workflow : "none",
      top ? usd(top.cost) + ", " + pct(t.cost ? top.cost / t.cost : 0) + " of total" : ""));
    host.appendChild(kpi("Caching what-if", usd(s.what_if.prompt_caching.total_savings),
      "possible saving, estimate (see assumptions below)"));
  }

  /* ---------- what-if ---------- */
  function renderWhatIf(s) {
    var wi = s.what_if;
    var wfSel = $("wi-wf"), mSel = $("wi-model");
    clear(wfSel); clear(mSel);
    wi.model_switch.forEach(function (m) { wfSel.appendChild(el("option", { value: m.workflow }, m.workflow)); });
    AC.pricedModels(s.prices).forEach(function (m) { mSel.appendChild(el("option", { value: m }, m)); });
    function update() {
      var ms = wi.model_switch.filter(function (m) { return m.workflow === wfSel.value; })[0];
      var alt = ms ? ms.alternatives.filter(function (a) { return a.model === mSel.value; })[0] : null;
      if (!ms || !alt) { $("wi-model-out").textContent = "No estimate for this choice."; return; }
      var p = ms.current_cost ? alt.savings / ms.current_cost : 0;
      var word = alt.savings >= 0 ? "saves" : "costs more by";
      $("wi-model-out").textContent = ms.workflow + " costs " + usd(ms.current_cost) + " now. On " + alt.model +
        " the same tokens would cost " + usd(alt.cost) + ", which " + word + " " + usd(Math.abs(alt.savings)) +
        " (" + pct(Math.abs(p)) + ").";
    }
    wfSel.onchange = update; mSel.onchange = update;
    update();

    var pc = wi.prompt_caching, a = pc.assumptions;
    $("wi-cache-out").textContent = "About " + usd(pc.total_savings) + " saved, assuming " + pct(a.prefix_share) +
      " of input on uncached calls is a repeated prefix, " + pct(a.cache_hit_rate) +
      " of it is read from cache, and the prefix is at least " + num(a.min_prefix_tokens) + " tokens.";
    var ct = $("wi-cache-table"); clear(ct);
    ct.appendChild(table(["Workflow", "Eligible calls", "Saving"],
      pc.by_workflow.map(function (c) { return [c.workflow, num(c.eligible_calls), usd(c.savings)]; }), [1, 2]));

    var set = $("wi-batch-set");
    while (set.children.length > 1) { set.removeChild(set.lastChild); }
    var out = $("wi-batch-out");
    function recalc() {
      var chosen = [];
      Array.prototype.forEach.call(set.querySelectorAll("input"), function (i) { if (i.checked) { chosen.push(i.value); } });
      out.textContent = chosen.length
        ? "Batching " + chosen.length + " workflow" + (chosen.length > 1 ? "s" : "") + " at " + pct(wi.batch.discount) +
          " off saves about " + usd(AC.batchSavings(s, chosen)) + "."
        : "Tick the workflows that could wait for results to see the saving. Ticking all gives the upper bound of " +
          usd(wi.batch.total_savings_if_all) + ".";
    }
    wi.batch.by_workflow.forEach(function (w, i) {
      var lab = el("label", { "for": "batch-" + i });
      var cb = el("input", { type: "checkbox", id: "batch-" + i, value: w.workflow });
      cb.addEventListener("change", recalc);
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(" " + w.workflow + " (" + usd(w.savings) + ")"));
      set.appendChild(lab);
    });
    recalc();
  }

  /* ---------- main render ---------- */
  function render(s) {
    summary = s;
    $("dash").hidden = false;
    renderKpis(s);
    var h;
    ["chart-day", "chart-workflow", "chart-agent", "chart-model", "chart-tokens", "top-runs"].forEach(function (id) { clear($(id)); });
    columnChart($("chart-day"), s.by_day);
    barChart($("chart-workflow"), s.by_workflow, "workflow", "Cost per workflow",
      ["Cost per successful task", "Cache hit rate"],
      function (d) { return [usdTask(d.cost_per_successful_task), pct(d.cache_hit_rate)]; });
    barChart($("chart-agent"), s.by_agent, "agent", "Cost per agent", [], function () { return []; });
    barChart($("chart-model"), s.by_model, "model", "Cost per model", ["Cache hit rate"],
      function (d) { return [pct(d.cache_hit_rate)]; });
    tokenChart($("chart-tokens"), s.totals.tokens);
    h = $("top-runs");
    h.appendChild(table(["Task", "Workflow", "Cost", "Calls", "Succeeded"],
      s.top_runs.map(function (r) { return [r.task_id, r.workflow, usd(r.cost), num(r.calls), r.success ? "yes" : "no"]; }), [2, 3]));
    renderWhatIf(s);
    var notes = $("notes"); clear(notes);
    var m = s.meta;
    notes.appendChild(el("li", null, "Rows read: " + num(m.rows) + ". Rows skipped as invalid: " + num(m.skipped_rows) + "."));
    (m.skipped_examples || []).forEach(function (e) { notes.appendChild(el("li", null, "Skipped: " + e)); });
    if (m.unpriced_models && m.unpriced_models.length) {
      notes.appendChild(el("li", null, "Models missing from prices.json, counted at $0 (" +
        plural(AC.unpricedCalls(s), "call") + "): " + m.unpriced_models.join(", ")));
    }
    if (m.large_token_rows) {
      notes.appendChild(el("li", null, plural(m.large_token_rows, "row") + " over 100,000,000 tokens in one field. Check the units."));
    }
    notes.appendChild(el("li", null, "Period: " + String(m.first_timestamp).slice(0, 10) + " to " +
      String(m.last_timestamp).slice(0, 10) + "."));
    $("price-note").textContent = "Prices: " + (s.prices.currency || "USD") + " per million tokens, as of " +
      s.prices.as_of + ". Check current pricing. Source: " + s.prices.source;
  }

  /* ---------- loading ---------- */
  function getPrices() {
    if (pricesCache) { return Promise.resolve(pricesCache); }
    return fetch("prices.json", { credentials: "omit" }).then(function (r) {
      if (!r.ok) { throw new Error("could not load prices.json"); }
      return r.json();
    }).then(function (p) { pricesCache = p; return p; });
  }

  function handleText(text) {
    var t = String(text).trim();
    if (!t) { failLoad("Nothing to analyze: the text is empty."); return; }
    var looksSummary = t.charAt(0) === "{" && t.indexOf("\"schema_version\"") >= 0 && t.indexOf("\"totals\"") >= 0;
    var p = looksSummary ? Promise.resolve(null) : getPrices();
    p.then(function (prices) {
      var s = AC.summaryFromText(text, prices);
      render(s);
      setStatus("Loaded " + plural(s.meta.rows, "row") + ". Total cost " + usd(s.totals.cost) + ".", false);
    }).catch(function (e) {
      failLoad(e && e.message ? e.message : "Could not read this data.");
    });
  }

  $("btn-analyze").addEventListener("click", function () { handleText($("paste").value); });
  $("file").addEventListener("change", function (ev) {
    var f = ev.target.files && ev.target.files[0];
    if (!f) { return; }
    if (f.size > MAX_BYTES) { failLoad("File is larger than 30 MB. Split it first."); return; }
    f.text().then(handleText, function () { failLoad("Could not read the file."); });
  });
  $("btn-sample").addEventListener("click", function () {
    setStatus("Loading sample...", false);
    fetch("sample/usage.jsonl", { credentials: "omit" }).then(function (r) {
      if (!r.ok) { throw new Error("could not load the sample (serve this folder over http, not file://)"); }
      return r.text();
    }).then(handleText).catch(function (e) { failLoad(e.message); });
  });
})();
