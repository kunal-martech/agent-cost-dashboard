# Decision log: agent-cost-dashboard

Six product decisions behind this tool. Each one lists the problem, the options, the choice and the cost. Metrics are proposed. None has been measured, because no one outside the author has used the tool yet.

## 1. Use synthetic data only

- **Context:** A cost tool tempts people to point it at real logs full of client content. A public repo and a hosted demo must never hold that.
- **Options considered:** (a) ship an anonymised real log; (b) ship generated data only; (c) ship no sample.
- **Chosen:** Generated data only. `python3 -m agentcost generate` makes a made-up marketing-agency month. The tool needs only counts and labels, never prompt or response text.
- **Why:** Nothing sensitive can end up in the repo or the demo. A visitor can still try the tool in one click.
- **Trade-off accepted:** The sample numbers describe made-up data. They are not benchmarks of any real team, and the README says so.
- **How we'd measure it (proposed):** Share of visitors who load the sample month, and share who then load their own file.
- **Evidence:** `docs/product-notes.md` ("Why synthetic data only", "Out of scope"). README: "All data in this repo is synthetic." Tests `test_sample_matches_generator` and `test_no_user_paths` in `tests/test_parity_and_docs.py`.

## 2. One small JSONL log format

- **Context:** Provider usage pages add up cost by model or key. They do not know about workflows, agents or tasks. Those labels are the whole point of the tool.
- **Options considered:** (a) read provider dashboards or Console exports; (b) define our own log format; (c) read raw transcripts.
- **Chosen:** Our own format. One JSON line per API call, 11 fields. The README maps the API `usage` fields to the log fields and gives a short logging snippet.
- **Why:** The team adds the labels where the call is made. Adding 11 fields to existing code should take minutes.
- **Trade-off accepted:** A developer must write the log once. The tool does not read Console export files, which are aggregated and carry no labels.
- **How we'd measure it (proposed):** Time from reading the README to a first report on a real log. Share of rows skipped as invalid.
- **Evidence:** README "The usage log format" and "Exporting your own usage into this format". `docs/product-notes.md` ("Why a log format instead of reading provider dashboards"). Rules for bad rows are tested in `tests/test_analyze.py`.

## 3. Keep the JavaScript and Python cost maths identical

- **Context:** The command line tool writes the report. The browser dashboard works on the same logs. If their totals differ, no one can trust either.
- **Options considered:** (a) the dashboard reads only a summary made by Python; (b) a second implementation in JavaScript; (c) a backend that serves both.
- **Chosen:** Both implementations exist, with no dependencies, and tests force them to agree. The dashboard can also load a Python `summary.json`.
- **Why:** The dashboard runs entirely in the browser with no server. Pasting a log gives an instant answer with no upload.
- **Trade-off accepted:** Every maths change must be made twice and tested twice.
- **How we'd measure it (proposed):** Number of differences between the JavaScript and Python totals on the same input (target: zero).
- **Evidence:** README "Tests" says JS and Python totals match on the sample. Tests `PARITY: JS totals equal Python totals on the sample`, `PARITY: per-workflow, agent, model and day costs match` and `PARITY: what-ifs and top runs match` in `tests/js_cost.test.js`. Test `test_js_matches_python_totals` in `tests/test_parity_and_docs.py`.

## 4. Show the what-ifs as separate estimates, not a total

- **Context:** A user wants to know what could be saved. Caching and batching both cut the same bill. Adding them would count some savings twice.
- **Options considered:** (a) one "total possible saving" number; (b) each what-if on its own, with a warning.
- **Chosen:** Each what-if is computed separately and labelled "not additive". The batch what-if is a ceiling if every workflow qualified. In the dashboard the user ticks which workflows qualify.
- **Why:** A smaller honest number is better than a big one that cannot be reached. The README states the assumptions of the caching estimate and lets the user change them.
- **Trade-off accepted:** The user cannot see a single headline saving. The estimates do not test output quality.
- **How we'd measure it (proposed):** Share of users who act on a what-if, and the gap between the estimate and the saving they actually see after the change.
- **Evidence:** README "How the what-ifs are calculated" and "Limitations". Note in `docs/index.html`: "They are not additive. Quality is not tested." `docs/product-notes.md` ("Out of scope": combining the what-ifs into one total).

## 5. Warn about unpriced models next to the total

- **Context:** A model missing from the price file costs $0 in the maths. The total then looks lower than the truth, and a reader may not notice.
- **Options considered:** (a) skip those calls silently; (b) fail the run; (c) count them at $0 and flag them where the total is shown.
- **Chosen:** Count at $0. Show the model names and call count next to the total cost in the dashboard, the CLI output and the report. A trailing `-YYYYMMDD` date is stripped first, so dated snapshot IDs still match.
- **Why:** The run still finishes, and the reader cannot miss the gap. This came out of a QA pass.
- **Trade-off accepted:** The total can be too low until the user adds the model to `prices.json`.
- **How we'd measure it (proposed):** Share of reports that carry an unpriced warning. Time for a user to clear it by adding the price.
- **Evidence:** Git commit `93d7dcb` ("warn on unpriced calls, fix QA findings"). Tests `test_unpriced_warning_next_to_total_in_cli_output_and_report` and `test_no_warning_when_all_priced` in `tests/test_cli_report.py`. Test `test_unpriced_warning_in_total_cost_kpi` in `tests/test_parity_and_docs.py`. Tests `test_dated_model_id_is_priced_like_the_base_id` and `test_dated_id_of_unknown_model_stays_unpriced_with_raw_name` in `tests/test_analyze.py`.

## 6. Keep prices in one dated file and say "check current pricing"

- **Context:** Prices and model names change. A cost tool that hides its price source will give wrong answers with no way to check.
- **Options considered:** (a) fetch prices from the network; (b) hard-code prices in the code; (c) one editable file with a source and a date.
- **Chosen:** `prices.json`, with `source` and `as_of` fields. The README gives the date read (2026-12-25) and tells the user to check current pricing. The dashboard reads a copy in `docs/`, rebuilt by `scripts/build_sample.py`.
- **Why:** No network calls and no sign-in. A user can edit a price or add another provider in one place. The README lists what is not modelled: 1-hour cache writes, long-context surcharges and the US-only inference multiplier.
- **Trade-off accepted:** Prices go stale until someone updates the file. Costs are list-price estimates, not invoices.
- **How we'd measure it (proposed):** Age of `as_of` when a report is run. Number of user reports of a price that is out of date.
- **Evidence:** README "Prices" and "Limitations". `docs/product-notes.md` ("Out of scope": fetching prices over the network). Tests `test_has_source_and_as_of` and `test_docs_prices_copy_identical` in `tests/test_pricing.py` and `tests/test_parity_and_docs.py`. Git commit `93d7dcb`.
