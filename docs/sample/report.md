# Agent cost report

Period: 2026-11-01 to 2026-11-30 (30 days with usage). Prices: USD, as of 2026-12-25. **Check current pricing** before acting on these figures.

## Headline

- Total cost: **$97.93** across 3,150 API calls and 1,908 tasks.
- Most expensive workflow: **blog drafts**, $27.91 (28.5% of total).
- Cost per successful task: **$0.0522**. Cache hit rate: **20.7%**.
- What-if, prompt caching on calls that do not use it: save about **$20.19**.

## Key numbers

| Metric | Value |
|---|---|
| Total cost | $97.93 |
| API calls | 3,150 |
| Tasks (successful / total) | 1,875 / 1,908 |
| Cost per successful task | $0.0522 |
| Cache hit rate (cache read / all input tokens) | 20.7% |
| Spent on failed calls | $7.23 |
| Spent on tasks that never succeeded | $1.81 |

## Cost per day

| Date | Cost | Calls |
|---|---|---|
| 2026-11-01 | $0.70 | 20 |
| 2026-11-02 | $3.83 | 134 |
| 2026-11-03 | $3.77 | 144 |
| 2026-11-04 | $5.12 | 150 |
| 2026-11-05 | $5.61 | 142 |
| 2026-11-06 | $3.78 | 135 |
| 2026-11-07 | $0.63 | 23 |
| 2026-11-08 | $0.71 | 23 |
| 2026-11-09 | $3.85 | 140 |
| 2026-11-10 | $4.07 | 127 |
| 2026-11-11 | $3.76 | 146 |
| 2026-11-12 | $5.54 | 139 |
| 2026-11-13 | $4.87 | 163 |
| 2026-11-14 | $0.72 | 22 |
| 2026-11-15 | $0.71 | 21 |
| 2026-11-16 | $4.52 | 153 |
| 2026-11-17 | $4.61 | 154 |
| 2026-11-18 | $4.15 | 149 |
| 2026-11-19 | $3.49 | 139 |
| 2026-11-20 | $5.05 | 135 |
| 2026-11-21 | $0.60 | 22 |
| 2026-11-22 | $0.66 | 20 |
| 2026-11-23 | $3.65 | 131 |
| 2026-11-24 | $5.22 | 127 |
| 2026-11-25 | $2.98 | 105 |
| 2026-11-26 | $4.32 | 140 |
| 2026-11-27 | $5.19 | 159 |
| 2026-11-28 | $0.75 | 25 |
| 2026-11-29 | $1.58 | 21 |
| 2026-11-30 | $3.50 | 141 |

## Cost per workflow

| Workflow | Cost | Share | Calls | Tasks ok / total | Cost per successful task | Cache hit rate |
|---|---|---|---|---|---|---|
| blog drafts | $27.91 | 28.5% | 588 | 178 / 181 | $0.16 | 39.6% |
| QA review | $26.07 | 26.6% | 383 | 348 / 352 | $0.07 | 13.5% |
| client reports | $25.16 | 25.7% | 247 | 105 / 108 | $0.24 | 19.2% |
| ad copy | $12.89 | 13.2% | 1,091 | 476 / 488 | $0.03 | 13.9% |
| meta descriptions | $5.90 | 6.0% | 841 | 768 / 779 | $0.0077 | 5.0% |

## Cost per agent

| Agent | Cost | Calls |
|---|---|---|
| qa-agent | $26.07 | 383 |
| draft-agent | $19.64 | 196 |
| report-agent | $16.76 | 119 |
| copy-agent | $11.59 | 559 |
| data-agent | $8.40 | 128 |
| meta-agent | $5.90 | 841 |
| research-agent | $4.76 | 200 |
| edit-agent | $3.51 | 192 |
| compliance-agent | $1.30 | 532 |

## Cost per model

| Model | Cost | Calls | Cache hit rate |
|---|---|---|---|
| claude-opus-5-5 | $62.47 | 698 | 20.4% |
| claude-sonnet-5-5 | $22.57 | 1,361 | 23.2% |
| claude-sonnet-4-6 | $11.59 | 559 | 13.7% |
| claude-haiku-4-5 | $1.30 | 532 | 14.2% |

## Tokens

| Type | Tokens |
|---|---|
| Input (uncached) | 16,642,909 |
| Output | 2,805,613 |
| Cache read | 4,587,369 |
| Cache write | 916,938 |

## Most expensive runs

A run is one task_id: all its calls, including retries.

| Task | Workflow | Cost | Calls | Succeeded |
|---|---|---|---|---|
| task-001824 | QA review | $0.95 | 3 | yes |
| task-000719 | blog drafts | $0.75 | 3 | yes |
| task-000291 | blog drafts | $0.73 | 3 | yes |
| task-001485 | blog drafts | $0.52 | 3 | yes |
| task-001754 | client reports | $0.48 | 5 | yes |
| task-000238 | client reports | $0.41 | 3 | yes |
| task-001325 | client reports | $0.39 | 3 | yes |
| task-001671 | client reports | $0.39 | 4 | yes |
| task-000323 | client reports | $0.38 | 5 | yes |
| task-001524 | client reports | $0.36 | 3 | yes |

## What if

Each what-if is computed on its own and they are not additive. See the README for the method.

### A different model for a workflow

Reprices the workflow's tokens on each model in prices.json. Quality is not tested: try on a sample first. Top two cheaper options per workflow.

| Workflow | Current cost | Switch to | New cost | Saving |
|---|---|---|---|---|
| blog drafts | $27.91 | claude-haiku-5-5 | $0.91 | $26.99 |
| blog drafts | $27.91 | claude-haiku-4-5 | $9.15 | $18.76 |
| QA review | $26.07 | claude-haiku-5-5 | $0.66 | $25.42 |
| QA review | $26.07 | claude-haiku-4-5 | $6.56 | $19.51 |
| client reports | $25.16 | claude-haiku-5-5 | $0.84 | $24.31 |
| client reports | $25.16 | claude-haiku-4-5 | $8.45 | $16.71 |
| ad copy | $12.89 | claude-haiku-5-5 | $0.52 | $12.38 |
| ad copy | $12.89 | claude-haiku-4-5 | $5.17 | $7.73 |
| meta descriptions | $5.90 | claude-haiku-5-5 | $0.30 | $5.60 |
| meta descriptions | $5.90 | claude-haiku-4-5 | $2.95 | $2.94 |

### Turn on prompt caching

Assumes 60.0% of the input on uncached calls is a repeated prefix, 90.0% of those tokens are cache reads (the rest cache writes), and the prefix is at least 1,024 tokens.

| Workflow | Eligible calls | Saving |
|---|---|---|
| blog drafts | 158 | $2.12 |
| QA review | 286 | $8.63 |
| client reports | 159 | $5.59 |
| ad copy | 601 | $2.10 |
| meta descriptions | 735 | $1.74 |

Total: $20.19.

### Batch API at 50.0% off

Only for work that can wait. Upper bound if every row below qualified.

| Workflow | Cost | Saving if batched |
|---|---|---|
| blog drafts | $27.91 | $13.95 |
| QA review | $26.07 | $13.04 |
| client reports | $25.16 | $12.58 |
| ad copy | $12.89 | $6.45 |
| meta descriptions | $5.90 | $2.95 |

Total if all batched: $48.96.

## Data notes

- Rows read: 3,150. Rows skipped as invalid: 0.
- Price source: Claude API pricing page https://platform.claude.com/docs/en/about-claude/pricing and models overview https://platform.claude.com/docs/en/models/overview, read 2026-12-25. Model IDs for claude-fable-5-2, claude-opus-5-6, claude-sonnet-5-6 and claude-haiku-5-5 are listed on the overview page; the other IDs follow the same name pattern (dated IDs are matched by dropping the -YYYYMMDD suffix). Check current pricing at https://claude.com/pricing before relying on any figure.
