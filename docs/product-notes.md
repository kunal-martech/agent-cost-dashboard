# Product notes

## The problem

Marketing teams now run AI agents for repeatable work: blog drafts, meta descriptions, ad copy, client reports, QA passes. The bill arrives as one number per model. Nobody can say which workflow drives it, whether retries and failures are burning money, whether prompt caching is working, or what a cheaper model or the Batch API would save. Decisions about "which jobs get the expensive model" are made by feel.

## The user

A marketing operations lead (or agency account/ops manager) who owns the AI tooling budget but is not an engineer. They can paste a file into a web page and read a table. They need to explain the bill to a finance partner or a client, and to decide where to spend engineering time. A developer on their team will produce the usage log once; the ops person looks at the dashboard weekly.

## Proposed metrics

| Metric | Why it matters | How it is defined here |
|---|---|---|
| Total cost, per day | Spot spikes and trend. | Sum of per-call cost by date. |
| Cost per workflow / agent / model | Where the money goes. | Per-call cost grouped by field. |
| Cost per successful task | The number that should fall when quality and efficiency improve. Cost per call hides retries. | All calls of a task (including failures) divided by tasks with at least one successful call. |
| Cache hit rate | Shows whether caching is actually in use. | cache read tokens / (input + cache read + cache write tokens). |
| Spend on failed calls | The size of the retry problem. | Cost of calls with `success: false`. |
| Most expensive runs | Finds runaway loops. | Top tasks by total cost. |
| Savings what-ifs | Turns the report into decisions. | Model switch, prompt caching, Batch API; see README. |

Metrics considered but left for later: cost per approved deliverable (needs a human-approval signal), cost per client (needs a client field), latency percentiles (the field is logged but not analysed), budget alerts.

## Why a log format instead of reading provider dashboards

Provider usage pages aggregate by model or key and do not know about workflows, agents or tasks. Those labels are the whole point, so the team has to add them where the call is made. The format is deliberately small (11 fields, one line per call) so that adding it to existing code takes minutes.

## Why synthetic data only

A cost tool tempts people to point it at real logs full of client content. This project never needs prompt or response text, only counts and labels, and ships only generated data so nothing sensitive can end up in the repo or the hosted demo.

## Out of scope

- Reading prompts, responses, transcripts or any file the user did not explicitly provide.
- Live API connections, authentication or fetching prices over the network. Prices are an editable file with a date.
- Billing reconciliation, invoices, taxes, committed-use or contract pricing.
- Judging output quality, or recommending a model on quality grounds.
- Forecasting, budgets and alerts.
- Multi-user accounts, storage or sharing. The dashboard keeps nothing between visits.
- Combining the what-ifs into one total.
